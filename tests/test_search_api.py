import pytest
from fastapi.testclient import TestClient

from app import retrieval, search_api
from app.db import get_database_engine
from app.document_store import HybridHit, KeywordHit, SearchHit
from app.embeddings import MODEL_DIMENSIONS, MODEL_ID, MODEL_REVISION
from app.ingestion import PdfChunk, TextChunk
from app.main import app
from app.reranker import RerankerUnavailable

client = TestClient(app)


@pytest.fixture
def database_engine(monkeypatch):
    engine = object()
    monkeypatch.setitem(app.dependency_overrides, get_database_engine, lambda: engine)
    return engine


def test_search_uses_local_embedding_and_returns_ranked_citations(
    database_engine, monkeypatch
):
    query_vector = [1.0] + [0.0] * (MODEL_DIMENSIONS - 1)

    def embed(texts):
        assert texts == ["How do I restart?"]
        return [query_vector]

    def find(engine, *, vector, model, revision, limit):
        assert engine is database_engine
        assert vector == query_vector
        assert (model, revision, limit) == (MODEL_ID, MODEL_REVISION, 2)
        return [
            SearchHit(PdfChunk("guide.pdf", 3, "Restart the service."), 0.9),
            SearchHit(TextChunk("guide.txt", 4, 5, "Check its status."), 0.4),
        ]

    monkeypatch.setattr(search_api, "embed_passages", embed)
    monkeypatch.setattr(search_api, "find_similar_chunks", find)

    response = client.post("/search", json={"query": " How do I restart? ", "limit": 2})

    assert response.status_code == 200
    assert response.json() == [
        {
            "chunk": {
                "source_id": "guide.pdf",
                "page_number": 3,
                "text": "Restart the service.",
            },
            "similarity": 0.9,
            "section": None,
        },
        {
            "chunk": {
                "source_id": "guide.txt",
                "start_line": 4,
                "end_line": 5,
                "text": "Check its status.",
            },
            "similarity": 0.4,
            "section": None,
        },
    ]


@pytest.mark.parametrize(
    "payload",
    [
        {"query": "  "},
        {"query": "Restart", "limit": 0},
        {"query": "Restart", "limit": 21},
    ],
)
def test_search_rejects_invalid_input(database_engine, payload):
    response = client.post("/search", json=payload)

    assert response.status_code == 422


def test_search_returns_empty_list_when_no_passages_match(database_engine, monkeypatch):
    monkeypatch.setattr(search_api, "embed_passages", lambda texts: [[1.0]])
    monkeypatch.setattr(search_api, "find_similar_chunks", lambda engine, **kwargs: [])

    response = client.post("/search", json={"query": "Restart"})

    assert response.status_code == 200
    assert response.json() == []


def test_keyword_search_returns_cited_match_without_an_embedding(
    database_engine, monkeypatch
):
    def find(engine, *, query, limit):
        assert engine is database_engine
        assert (query, limit) == ('"verify the status"', 5)
        return [KeywordHit(PdfChunk("guide.pdf", 3, "Verify the status."), 0.1)]

    def unexpected_embedding(_texts):
        pytest.fail("Keyword search must run without an embedding model")

    monkeypatch.setattr(search_api, "find_keyword_chunks", find)
    monkeypatch.setattr(search_api, "embed_passages", unexpected_embedding)

    response = client.post("/search/keyword", json={"query": ' "verify the status" '})

    assert response.status_code == 200
    assert response.json() == [
        {
            "chunk": {
                "source_id": "guide.pdf",
                "page_number": 3,
                "text": "Verify the status.",
            },
            "keyword_score": 0.1,
            "section": None,
        }
    ]


def test_hybrid_search_passes_both_query_forms_and_returns_their_ranks(
    database_engine, monkeypatch
):
    def find(engine, *, query, vector, model, revision, limit, source_id):
        assert source_id is None
        assert engine is database_engine
        assert (query, vector, model, revision, limit) == (
            "Restart",
            [1.0],
            MODEL_ID,
            MODEL_REVISION,
            1,
        )
        return [HybridHit(TextChunk("guide.txt", 2, 4, "Restart."), 0.03, 1, 2)]

    monkeypatch.setattr(retrieval, "embed_passages", lambda texts: [[1.0]])
    monkeypatch.setattr(retrieval, "find_hybrid_chunks", find)

    response = client.post("/search/hybrid", json={"query": " Restart ", "limit": 1})

    assert response.status_code == 200
    assert response.json() == [
        {
            "chunk": {
                "source_id": "guide.txt",
                "start_line": 2,
                "end_line": 4,
                "text": "Restart.",
            },
            "rrf_score": 0.03,
            "semantic_rank": 1,
            "keyword_rank": 2,
            "section": None,
        }
    ]


def test_rerank_search_reorders_shortlist_and_preserves_citations(
    database_engine, monkeypatch
):
    def hybrid(engine, *, query, limit, source_id):
        assert source_id is None
        assert engine is database_engine
        assert (query, limit) == ("Restart", 20)
        return [
            HybridHit(TextChunk("guide.txt", 2, 4, "Inspect state."), 0.03, 1, 1),
            HybridHit(PdfChunk("guide.pdf", 3, "Restart the service."), 0.02, 2, None),
        ]

    def score(query, passages):
        assert query == "Restart"
        assert passages == ["Inspect state.", "Restart the service."]
        return [-4.5, 6.0]

    monkeypatch.setattr(retrieval, "retrieve_hybrid", hybrid)
    monkeypatch.setattr(retrieval, "score_passages", score)

    response = client.post("/search/rerank", json={"query": "Restart", "limit": 1})

    assert response.status_code == 200
    assert response.json() == [
        {
            "chunk": {
                "source_id": "guide.pdf",
                "page_number": 3,
                "text": "Restart the service.",
            },
            "rrf_score": 0.02,
            "semantic_rank": 2,
            "keyword_rank": None,
            "section": None,
            "rerank_score": 6.0,
        }
    ]


def test_rerank_search_reports_missing_model(database_engine, monkeypatch):
    def unavailable(*_args, **_kwargs):
        raise RerankerUnavailable

    monkeypatch.setattr(search_api, "retrieve_reranked", unavailable)

    response = client.post("/search/rerank", json={"query": "Restart"})

    assert response.status_code == 503
    assert "app.reranker" in response.json()["detail"]
