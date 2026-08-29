"""Stable, machine-readable reports for conformance command runs."""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from . import __version__
from .models import CheckResult, CheckStatus, JSONValue, Target


@dataclass(frozen=True, slots=True)
class RunReport:
    """The complete result of one safe, explicitly selected check run."""

    kind: str
    target: Target | None
    results: tuple[CheckResult, ...]

    @property
    def passed(self) -> bool:
        return all(result.status is CheckStatus.PASS for result in self.results)

    def as_dict(self) -> dict[str, JSONValue]:
        counts = Counter(result.status.value for result in self.results)
        return {
            "schema_version": 1,
            "tool": "technocore-conformance",
            "tool_version": __version__,
            "kind": self.kind,
            "target": _target_data(self.target),
            "passed": self.passed,
            "summary": {status.value: counts[status.value] for status in CheckStatus},
            "checks": [_result_data(result) for result in self.results],
        }

    def to_json(self) -> str:
        return json.dumps(self.as_dict(), ensure_ascii=False, indent=2, sort_keys=True) + "\n"

    def to_text(self) -> str:
        lines = [f"Technocore Conformance {self.kind}"]
        if self.target is not None:
            lines.append(f"Target: {self.target.profile.value} {self.target.base_url}")
        for result in self.results:
            lines.append(
                f"{result.check_id:<5} {result.status.value:<5} {result.duration_ms:>5} ms  "
                f"{result.name} — {result.summary}"
            )
        counts = Counter(result.status.value for result in self.results)
        summary = " ".join(f"{status.value}={counts[status.value]}" for status in CheckStatus)
        lines.append(f"Result: {'PASS' if self.passed else 'FAIL'} ({summary})")
        return "\n".join(lines) + "\n"

    def write_json(self, path: Path) -> None:
        """Write a report atomically so CI never consumes a partial JSON document."""
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".{path.name}.tmp")
        temporary.write_text(self.to_json(), encoding="utf-8")
        temporary.replace(path)


def _target_data(target: Target | None) -> JSONValue:
    if target is None:
        return None
    return {"profile": target.profile.value, "base_url": target.base_url}


def _result_data(result: CheckResult) -> dict[str, JSONValue]:
    return {
        "id": result.check_id,
        "name": result.name,
        "status": result.status.value,
        "duration_ms": result.duration_ms,
        "summary": result.summary,
        "evidence": result.evidence,
    }
