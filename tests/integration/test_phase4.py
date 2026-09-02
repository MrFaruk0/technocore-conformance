from __future__ import annotations

from technocore_conformance.live import run_live_readonly_checks
from technocore_conformance.mcp import run_mcp_parity_checks
from technocore_conformance.models import CheckStatus, Profile, Target


def test_live_readonly_checks_are_get_only_and_pass_locally(local_server) -> None:
    results = run_live_readonly_checks(Target(Profile.LIVE_READONLY, local_server.base_url))

    assert [result.check_id for result in results] == ["C401", "C402", "C403"]
    assert all(result.status is CheckStatus.PASS for result in results)


def test_mcp_tool_parity_passes_without_an_http_target(upstream_checkout) -> None:
    results = run_mcp_parity_checks(upstream_checkout / "mcp")

    assert len(results) == 1
    assert results[0].check_id == "C404"
    assert results[0].status is CheckStatus.PASS
    assert results[0].evidence["tool_count"] == 13
