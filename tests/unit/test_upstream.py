from __future__ import annotations

from pathlib import Path

import pytest

from technocore_conformance.models import ConformanceError
from technocore_conformance.upstream import load_upstream_lock


def test_load_upstream_lock() -> None:
    lock = load_upstream_lock(Path("upstream.lock.json"))

    assert lock.repository == "https://github.com/flop-labs/technocore-chat"
    assert len(lock.commit_sha) == 40


def test_invalid_upstream_lock_is_a_clear_error(tmp_path: Path) -> None:
    path = tmp_path / "upstream.lock.json"
    path.write_text("not json", encoding="utf-8")

    with pytest.raises(ConformanceError, match="cannot load upstream lock"):
        load_upstream_lock(path)
