"""Execution primitives shared by the CLI and future conformance checks."""

from __future__ import annotations

import time
from collections.abc import Callable

from .models import CheckResult, CheckStatus, JSONValue, Target

Evidence = dict[str, JSONValue]


def timed_result(
    *,
    check_id: str,
    name: str,
    target: Target,
    operation: Callable[[], tuple[CheckStatus, str, Evidence]],
) -> CheckResult:
    started = time.perf_counter()
    try:
        status, summary, evidence = operation()
    except Exception as error:
        duration_ms = round((time.perf_counter() - started) * 1000)
        return CheckResult(
            check_id,
            name,
            CheckStatus.ERROR,
            target,
            duration_ms,
            str(error),
            {"exception": type(error).__name__},
        )
    duration_ms = round((time.perf_counter() - started) * 1000)
    return CheckResult(check_id, name, status, target, duration_ms, summary, evidence)
