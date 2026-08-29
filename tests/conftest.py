from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest

from technocore_conformance.upstream import LocalUpstreamServer


@pytest.fixture(scope="session")
def upstream_checkout() -> Path:
    return Path(__file__).resolve().parents[2] / "technocore-upstream"


@pytest.fixture(scope="session")
def local_server(upstream_checkout: Path) -> Generator[LocalUpstreamServer]:
    with LocalUpstreamServer(upstream_checkout) as server:
        yield server
