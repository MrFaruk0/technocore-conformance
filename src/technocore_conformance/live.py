"""Read-only compatibility inspection for explicitly selected live targets."""

from __future__ import annotations

from collections.abc import Callable
from typing import cast

from .checks import ProtocolMismatch, _require, _response_json
from .client import TechnocoreClient
from .models import CheckResult, CheckStatus, ConformanceError, Profile, Target
from .runner import Evidence, timed_result


def run_live_readonly_checks(target: Target) -> list[CheckResult]:
    """Perform GET-only discovery checks against a live target.

    This intentionally has no write counterpart. Protocol checks that create data remain
    local-only, while this narrow path makes a deployed target inspectable without the
    possibility of issuing a state-changing request.
    """
    if target.profile is not Profile.LIVE_READONLY:
        raise ConformanceError("live inspection requires the live-readonly target profile")
    with TechnocoreClient(target) as client:
        return [
            _check("C401", "Live health endpoint", target, lambda: _check_health(client)),
            _check("C402", "Live agent manifest", target, lambda: _check_manifest(client)),
            _check("C403", "Live OpenAPI discovery", target, lambda: _check_openapi(client)),
        ]


def _check(
    check_id: str, name: str, target: Target, operation: Callable[[], Evidence]
) -> CheckResult:
    def wrapped() -> tuple[CheckStatus, str, Evidence]:
        try:
            return CheckStatus.PASS, "protocol contract satisfied", operation()
        except ProtocolMismatch as error:
            return CheckStatus.FAIL, str(error), {}

    return timed_result(check_id=check_id, name=name, target=target, operation=wrapped)


def _check_health(client: TechnocoreClient) -> Evidence:
    response = client.get("/healthz")
    _require(response.status_code == 200, f"health endpoint returned HTTP {response.status_code}")
    _require(response.text.strip() == "ok", "health endpoint did not return ok")
    return {"status_code": response.status_code}


def _check_manifest(client: TechnocoreClient) -> Evidence:
    manifest = _response_json(client.get("/.well-known/agent.json"), "agent manifest is not JSON")
    _require(bool(manifest), "agent manifest is empty")
    return {"key_count": len(manifest)}


def _check_openapi(client: TechnocoreClient) -> Evidence:
    document = _response_json(client.get("/openapi.json"), "openapi.json is not JSON")
    paths = document.get("paths")
    _require(isinstance(paths, dict) and bool(paths), "openapi.json has no paths")
    return {"path_count": len(cast(dict[str, object], paths))}
