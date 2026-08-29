from __future__ import annotations

from technocore_conformance.client import TechnocoreClient
from technocore_conformance.models import Profile, Target


def test_disposable_upstream_server_is_healthy(local_server) -> None:
    target = Target(Profile.LOCAL, local_server.base_url)
    with TechnocoreClient(target) as client:
        response = client.get("/healthz")

    assert response.status_code == 200
    assert response.text.strip() == "ok"


def test_http_client_reads_current_metadata(local_server) -> None:
    target = Target(Profile.LOCAL, local_server.base_url)
    with TechnocoreClient(target) as client:
        document = client.get_json("/.well-known/agent.json")

    assert isinstance(document, dict)
    assert document
