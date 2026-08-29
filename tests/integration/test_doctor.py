from __future__ import annotations

from technocore_conformance.cli import run_doctor


def test_doctor_launches_disposable_upstream(upstream_checkout) -> None:
    checks = run_doctor(upstream_checkout)

    assert all(check.passed for check in checks)
    assert {check.name for check in checks} >= {
        "Python 3.12",
        "Upstream checkout",
        "Local server launch",
        "Local health endpoint",
    }
