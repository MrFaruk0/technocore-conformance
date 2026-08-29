from __future__ import annotations

from pathlib import Path

import pytest

from technocore_conformance import upstream
from technocore_conformance.models import ConformanceError
from technocore_conformance.upstream import (
    bundled_upstream_lock,
    load_upstream_lock,
    verify_upstream_checkout,
)


def test_load_upstream_lock() -> None:
    lock = load_upstream_lock(Path("upstream.lock.json"))

    assert lock.repository == "https://github.com/flop-labs/technocore-chat"
    assert len(lock.commit_sha) == 40


def test_bundled_upstream_lock_matches_source_lock() -> None:
    assert bundled_upstream_lock() == load_upstream_lock(Path("upstream.lock.json"))


def test_verify_upstream_checkout_rejects_revision_mismatch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(upstream, "upstream_sha", lambda _: "not-the-pinned-revision")

    with pytest.raises(ConformanceError, match="revision mismatch"):
        verify_upstream_checkout(Path("unused"))


def test_invalid_upstream_lock_is_a_clear_error(tmp_path: Path) -> None:
    path = tmp_path / "upstream.lock.json"
    path.write_text("not json", encoding="utf-8")

    with pytest.raises(ConformanceError, match="cannot load upstream lock"):
        load_upstream_lock(path)
