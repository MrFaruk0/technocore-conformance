from __future__ import annotations

import json
from pathlib import Path

from pytest import CaptureFixture

from technocore_conformance.cli import main


def test_mcp_command_emits_and_persists_json_report(
    upstream_checkout: Path, tmp_path: Path, capsys: CaptureFixture[str]
) -> None:
    destination = tmp_path / "mcp-report.json"

    exit_code = main(
        [
            "mcp",
            "--source",
            str(upstream_checkout / "mcp"),
            "--format",
            "json",
            "--report",
            str(destination),
        ]
    )

    stdout = capsys.readouterr().out
    assert exit_code == 0
    assert json.loads(stdout)["passed"] is True
    assert json.loads(destination.read_text(encoding="utf-8"))["kind"] == "mcp"
