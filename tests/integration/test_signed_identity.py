from __future__ import annotations

import pytest

from technocore_conformance.checks import run_signed_identity_checks
from technocore_conformance.models import CheckStatus, ConformanceError, Profile, Target


def test_signed_identity_checks_pass_against_disposable_upstream(local_server) -> None:
    results = run_signed_identity_checks(Target(Profile.LOCAL, local_server.base_url))

    assert [result.check_id for result in results] == [f"C30{number}" for number in range(1, 7)]
    failures = [result for result in results if result.status is not CheckStatus.PASS]
    assert not failures, failures


def test_signed_identity_checks_refuse_nonlocal_profiles() -> None:
    target = Target(Profile.LIVE_WRITE, "https://example.test")

    with pytest.raises(ConformanceError, match="local target profile"):
        run_signed_identity_checks(target)
