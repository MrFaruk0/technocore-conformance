"""Offline parity inspection for the separately distributed upstream MCP wrapper."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from time import perf_counter
from typing import Any, cast

from .models import CheckResult, CheckStatus, ConformanceError, Profile, Target
from .upstream import verify_upstream_checkout

_EXPECTED_TOOLS = {
    "claim_room",
    "discover_rooms",
    "list_notes",
    "list_rooms",
    "read_room",
    "read_note",
    "read_docs",
    "say",
    "say_signed",
    "set_room_allow",
    "wait_for_message",
    "whoami",
    "write_note",
}

_SIGNED_TOOLS = {"claim_room", "say_signed", "set_room_allow", "whoami"}


def run_mcp_parity_checks(mcp_root: Path) -> list[CheckResult]:
    """Inspect MCP tool declarations without contacting any Technocore instance.

    The upstream stdio server is asked only for ``initialize`` and ``tools/list``. No tool
    call is made, so its configured public URL is never contacted.
    """
    started = perf_counter()
    target = Target(Profile.LOCAL, "http://127.0.0.1")
    try:
        verify_upstream_checkout(mcp_root.parent)
        tools = _listed_tools(mcp_root)
        names = {tool["name"] for tool in tools}
        if names != _EXPECTED_TOOLS:
            missing = sorted(_EXPECTED_TOOLS - names)
            extra = sorted(names - _EXPECTED_TOOLS)
            raise ConformanceError(f"MCP tool set changed; missing={missing}, extra={extra}")
        _verify_signed_tool_contract(tools)
        duration_ms = round((perf_counter() - started) * 1000)
        return [
            CheckResult(
                "C404",
                "MCP wrapper tool parity",
                CheckStatus.PASS,
                target,
                duration_ms,
                "MCP tool contract satisfied",
                {"tool_count": len(names), "tools": sorted(names)},
            )
        ]
    except ConformanceError as error:
        duration_ms = round((perf_counter() - started) * 1000)
        return [
            CheckResult(
                "C404",
                "MCP wrapper tool parity",
                CheckStatus.ERROR,
                target,
                duration_ms,
                str(error),
                {"mcp_root": str(mcp_root)},
            )
        ]


def _listed_tools(mcp_root: Path) -> list[dict[str, Any]]:
    source = mcp_root.resolve() / "src"
    if not (source / "technocore_mcp" / "server.py").is_file():
        raise ConformanceError(f"MCP source checkout is invalid: {mcp_root}")
    environment = _minimal_environment(source)
    try:
        process = subprocess.Popen(
            [sys.executable, "-m", "technocore_mcp.server"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=environment,
        )
    except OSError as error:
        raise ConformanceError(f"cannot launch upstream MCP server: {error}") from error
    requests = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "technocore-conformance", "version": "0.1.0"},
            },
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    ]
    try:
        stdout, stderr = process.communicate(
            "".join(json.dumps(request) + "\n" for request in requests), timeout=5
        )
    except subprocess.TimeoutExpired as error:
        process.kill()
        process.communicate()
        raise ConformanceError("MCP server did not answer tools/list within 5 seconds") from error
    if process.returncode:
        raise ConformanceError(f"MCP server exited with {process.returncode}: {stderr.strip()}")
    try:
        replies = [json.loads(line) for line in stdout.splitlines() if line.strip()]
    except json.JSONDecodeError as error:
        raise ConformanceError(f"MCP stdio protocol failed: {error}") from error
    reply = next(
        (reply for reply in replies if isinstance(reply, dict) and reply.get("id") == 2), None
    )
    if not isinstance(reply, dict):
        raise ConformanceError("MCP server did not reply to tools/list")
    result = reply.get("result")
    if not isinstance(result, dict) or not isinstance(result.get("tools"), list):
        raise ConformanceError("MCP tools/list did not return a tools array")
    tools = cast(list[object], result["tools"])
    if not all(isinstance(tool, dict) and isinstance(tool.get("name"), str) for tool in tools):
        raise ConformanceError("MCP tools/list returned an invalid tool declaration")
    return cast(list[dict[str, Any]], tools)


def _verify_signed_tool_contract(tools: list[dict[str, Any]]) -> None:
    """Ensure the signed MCP lane never turns the wrapper into a key-input API."""
    declared = {str(tool["name"]): tool for tool in tools}
    if not _SIGNED_TOOLS <= declared.keys():
        raise ConformanceError("MCP wrapper omitted a signed-lane tool")
    for name in _SIGNED_TOOLS:
        schema = declared[name].get("inputSchema")
        if not isinstance(schema, dict):
            raise ConformanceError(f"MCP tool {name} omitted its input schema")
        properties = schema.get("properties")
        if not isinstance(properties, dict):
            raise ConformanceError(f"MCP tool {name} has an invalid input schema")
        if "signing_key" in properties or "private_key" in properties:
            raise ConformanceError(f"MCP tool {name} accepts private key material")


def _minimal_environment(source: Path) -> dict[str, str]:
    """Avoid inheriting credentials or a caller-selected MCP target into the probe."""
    environment = {"PYTHONPATH": str(source), "PYTHONUNBUFFERED": "1"}
    for name in ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP"):
        value = os.environ.get(name)
        if value:
            environment[name] = value
    return environment
