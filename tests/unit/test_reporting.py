from __future__ import annotations

import json
from pathlib import Path

from technocore_conformance.models import CheckResult, CheckStatus, Profile, Target
from technocore_conformance.reporting import RunReport


def test_run_report_is_stable_json_and_writes_atomically(tmp_path: Path) -> None:
    target = Target(Profile.LOCAL, "http://127.0.0.1:8080")
    report = RunReport(
        "local",
        target,
        (CheckResult("C001", "Probe", CheckStatus.PASS, target, 7, "ok", {"answer": 42}),),
    )
    path = tmp_path / "reports" / "result.json"

    report.write_json(path)
    payload = json.loads(path.read_text(encoding="utf-8"))

    assert payload["schema_version"] == 1
    assert payload["passed"] is True
    assert payload["summary"] == {"ERROR": 0, "FAIL": 0, "PASS": 1, "SKIP": 0}
    assert payload["checks"][0]["evidence"] == {"answer": 42}
    assert "Result: PASS" in report.to_text()
