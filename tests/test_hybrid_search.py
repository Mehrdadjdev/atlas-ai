from types import SimpleNamespace

import pytest

from app.document_store import _fuse_rankings


def _passage(position, text):
    return SimpleNamespace(
        source_id="guide.pdf",
        position=position,
        page_number=1,
        text=text,
        section=None,
    )


def test_fusion_combines_ranks_and_keeps_multiple_passages_from_the_same_page():
    semantic_only = _passage(0, "Restart the service.")
    shared = _passage(1, "Verify the status.")
    keyword_only = _passage(2, "Error 402.")

    hits = _fuse_rankings([semantic_only, shared], [keyword_only, shared])

    assert [hit.chunk.text for hit in hits] == [
        shared.text,
        semantic_only.text,
        keyword_only.text,
    ]
    assert [(hit.semantic_rank, hit.keyword_rank) for hit in hits] == [
        (2, 2),
        (1, None),
        (None, 1),
    ]
    assert hits[0].rrf_score == pytest.approx(2 / 62)
    assert hits[1].rrf_score == hits[2].rrf_score == pytest.approx(1 / 61)


def test_fusion_handles_empty_rankings():
    assert _fuse_rankings([], []) == []
