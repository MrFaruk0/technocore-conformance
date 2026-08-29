from __future__ import annotations

import pytest

from technocore_conformance.models import CheckResult, CheckStatus, Profile, Target


def test_check_result_retains_machine_readable_evidence() -> None:
    target = Target(Profile.LOCAL, "http://127.0.0.1:8080")
    result = CheckResult(
        "C001",
        "Discovery",
        CheckStatus.PASS,
        target,
        12,
        "metadata available",
        {"status_code": 200},
    )

    assert result.status is CheckStatus.PASS
    assert result.evidence == {"status_code": 200}


def test_check_result_rejects_invalid_invariants() -> None:
    target = Target(Profile.LOCAL, "http://127.0.0.1:8080")
    with pytest.raises(ValueError, match="check ID"):
        CheckResult("001", "Discovery", CheckStatus.PASS, target, 0, "ok")
    with pytest.raises(ValueError, match="negative"):
        CheckResult("C001", "Discovery", CheckStatus.PASS, target, -1, "ok")


def test_profile_parse_rejects_unknown_value() -> None:
    assert Profile.parse("live-readonly") is Profile.LIVE_READONLY
    with pytest.raises(ValueError, match="unknown profile"):
        Profile.parse("production")


def test_target_safety_invariants_reject_unexpected_network_boundaries() -> None:
    with pytest.raises(ValueError, match="loopback"):
        Target(Profile.LOCAL, "https://example.test")
    with pytest.raises(ValueError, match="HTTPS"):
        Target(Profile.LIVE_READONLY, "http://example.test")
    with pytest.raises(ValueError, match="credentials"):
        Target(Profile.LIVE_READONLY, "https://user:secret@example.test")
