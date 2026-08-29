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
    "read_room",
    "wait_for_message",
    "say",
    "list_rooms",
    "discover_rooms",
    "read_note",
    "write_note",
    "list_notes",
    "read_docs",
}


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
        if any("signed" in name for name in names):
            raise ConformanceError("MCP wrapper unexpectedly exposes a signed-write tool")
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
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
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


def _minimal_environment(source: Path) -> dict[str, str]:
    """Avoid inheriting credentials or a caller-selected MCP target into the probe."""
    environment = {"PYTHONPATH": str(source), "PYTHONUNBUFFERED": "1"}
    for name in ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP"):
        value = os.environ.get(name)
        if value:
            environment[name] = value
    return environment
