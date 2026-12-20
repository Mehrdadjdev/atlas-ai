import json
import os
import sys
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from sqlalchemy import text

from app import answer_api, ingestion_api, retrieval, tool_workflow
from app.answers import Answer, AnswerCitation, EvidenceDraft, EvidenceSelection
from app.db import DatabaseSettings, create_database_engine, get_database_engine
from app.document_store import (
    HYBRID_CANDIDATE_LIMIT,
    StoredDocument,
    find_keyword_chunks,
    load_document,
    save_document,
)
from app.embeddings import MODEL_DIMENSIONS, MODEL_ID, MODEL_REVISION
from app.ingestion import PdfChunk, TextChunk
from app.main import app
from app.ollama import get_evidence_selector
from evaluation import answers as answer_benchmark

pytestmark = pytest.mark.skipif(
    os.getenv("ATLAS_TEST_POSTGRES") != "1",
    reason="Set ATLAS_TEST_POSTGRES=1 to test against local PostgreSQL.",
)

QUERY_VECTOR = [1.0, 0.0] + [0.0] * (MODEL_DIMENSIONS - 2)
OTHER_VECTOR = [0.0, 1.0] + [0.0] * (MODEL_DIMENSIONS - 2)
SEMANTIC_ONLY = PdfChunk("worker.pdf", 1, "Start the import worker.")
SHARED = PdfChunk("worker.pdf", 1, "Restart the worker after ATLAS402.")
KEYWORD_ONLY = TextChunk("errors.txt", 7, 8, "ATLAS402 ATLAS402")


@pytest.fixture
def migrated_corpus(monkeypatch):
    settings = DatabaseSettings()
    database_name = f"atlas_search_test_{uuid4().hex}"
    admin = create_database_engine(settings).execution_options(
        isolation_level="AUTOCOMMIT"
    )
    engine = create_database_engine(settings.model_copy(update={"db": database_name}))
    try:
        with admin.connect() as connection:
            connection.exec_driver_sql(f"CREATE DATABASE {database_name}")
        monkeypatch.setenv("POSTGRES_DB", database_name)
        config = Config(
            toml_file=Path(__file__).resolve().parents[1] / "pyproject.toml"
        )

        # Insert a document before full-text search and sections exist to exercise
        # both backfills. The current model no longer fits that schema, so use SQL.
        command.upgrade(config, "00230cb919cd")
        with engine.begin() as connection:
            connection.execute(
                text("INSERT INTO documents VALUES ('worker.pdf', :model, :revision)"),
                {"model": MODEL_ID, "revision": MODEL_REVISION},
            )
            connection.execute(
                text(
                    "INSERT INTO document_chunks "
                    "(source_id, position, text, page_number, embedding) "
                    "VALUES ('worker.pdf', :position, :text, 1, :embedding)"
                ),
                [
                    {
                        "position": 0,
                        "text": SEMANTIC_ONLY.text,
                        "embedding": str(QUERY_VECTOR),
                    },
                    {
                        "position": 1,
                        "text": SHARED.text,
                        "embedding": str(OTHER_VECTOR),
                    },
                ],
            )
        command.upgrade(config, "head")
        save_document(
            engine,
            StoredDocument(
                "errors.txt", [KEYWORD_ONLY], MODEL_ID, "old", [QUERY_VECTOR]
            ),
        )
        yield engine
    finally:
        engine.dispose()
        try:
            with admin.connect() as connection:
                connection.exec_driver_sql(f"DROP DATABASE IF EXISTS {database_name}")
        finally:
            admin.dispose()


def test_keyword_search_indexes_old_and_new_passages(migrated_corpus):
    hits = find_keyword_chunks(migrated_corpus, query="ATLAS402", limit=10)

    assert [hit.chunk for hit in hits] == [KEYWORD_ONLY, SHARED]
    assert (
        find_keyword_chunks(migrated_corpus, query='"restart the worker"', limit=1)[
            0
        ].chunk
        == SHARED
    )
    assert find_keyword_chunks(migrated_corpus, query="missing-term", limit=10) == []


def test_catalog_pages_saved_documents_and_reopens_passages(
    migrated_corpus, monkeypatch
):
    source_id = "runbooks/queue +#.md"
    chunk = TextChunk(source_id, 4, 5, "Check the queue.\nRestart the worker.")
    save_document(
        migrated_corpus,
        StoredDocument(source_id, [chunk], MODEL_ID, MODEL_REVISION, [QUERY_VECTOR]),
    )
    monkeypatch.setitem(
        app.dependency_overrides, get_database_engine, lambda: migrated_corpus
    )
    with TestClient(app) as client:
        catalog = "/ingestion/documents/catalog"
        first = client.get(catalog, params={"limit": 1})
        assert first.status_code == 200
        assert first.json() == {
            "source_ids": ["errors.txt"],
            "next_after": "errors.txt",
        }
        second = client.get(
            catalog, params={"after": first.json()["next_after"], "limit": 2}
        )
        assert second.json() == {
            "source_ids": [source_id, "worker.pdf"],
            "next_after": None,
        }
        assert client.get(catalog, params={"after": "worker.pdf"}).json() == {
            "source_ids": [],
            "next_after": None,
        }

        passages = client.get(
            "/ingestion/documents",
            params={"source_id": source_id, "include_embeddings": False},
        )
        assert passages.status_code == 200
        assert passages.json() == {
            "source_id": source_id,
            "chunks": [
                {
                    "source_id": source_id,
                    "start_line": 4,
                    "end_line": 5,
                    "text": chunk.text,
                }
            ],
        }
        pdf = client.get(
            "/ingestion/documents",
            params={"source_id": "worker.pdf", "include_embeddings": False},
        )
        assert pdf.status_code == 200
        assert [
            (item["page_number"], item["text"]) for item in pdf.json()["chunks"]
        ] == [
            (1, SEMANTIC_ONLY.text),
            (1, SHARED.text),
        ]


def test_hybrid_search_fuses_real_database_rankings(migrated_corpus, monkeypatch):
    monkeypatch.setitem(
        app.dependency_overrides, get_database_engine, lambda: migrated_corpus
    )
    monkeypatch.setattr(retrieval, "embed_passages", lambda _texts: [QUERY_VECTOR])

    with TestClient(app) as client:
        response = client.post("/search/hybrid", json={"query": "ATLAS402", "limit": 3})

    assert response.status_code == 200
    hits = response.json()
    assert [hit["chunk"]["text"] for hit in hits] == [
        SHARED.text,
        KEYWORD_ONLY.text,
        SEMANTIC_ONLY.text,
    ]
    assert [(hit["semantic_rank"], hit["keyword_rank"]) for hit in hits] == [
        (2, 2),
        (None, 1),
        (1, None),
    ]
    assert hits[0]["chunk"]["page_number"] == hits[2]["chunk"]["page_number"] == 1
    assert (hits[1]["chunk"]["start_line"], hits[1]["chunk"]["end_line"]) == (7, 8)


@pytest.mark.asyncio
async def test_stdio_client_reads_only_stored_passages(migrated_corpus):
    settings = DatabaseSettings()
    assert settings.db == migrated_corpus.url.database
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "app.mcp_server"],
        env={
            "POSTGRES_DB": settings.db,
            "POSTGRES_USER": settings.user,
            "POSTGRES_HOST": settings.host,
            "POSTGRES_PORT": str(settings.port),
            "POSTGRES_PASSWORD": settings.password.get_secret_value(),
        },
    )
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()
        result = await client.call_tool(
            "read_indexed_document", {"source_id": "worker.pdf"}
        )
        assert not result.isError
        assert result.structuredContent == {
            "passages": [
                {"source_id": "worker.pdf", "page_number": 1, "text": chunk.text}
                for chunk in (SEMANTIC_ONLY, SHARED)
            ]
        }
        missing = await client.call_tool(
            "read_indexed_document", {"source_id": "README.md"}
        )
        assert missing.structuredContent == {"passages": []}


def test_document_tool_reads_limited_passages_in_read_only_postgres(
    migrated_corpus, monkeypatch
):
    source_id = "guide.pdf"
    chunks = [PdfChunk(source_id, page, f"On page {page}.") for page in range(1, 7)]
    save_document(
        migrated_corpus,
        StoredDocument(source_id, chunks, MODEL_ID, MODEL_REVISION, [QUERY_VECTOR] * 6),
    )

    def checked_read(engine, source_id, *, limit):
        with engine.connect() as connection:
            assert connection.exec_driver_sql(
                "SHOW transaction_read_only"
            ).scalar() == ("on")
        return real_read(engine, source_id, limit=limit)

    class Model:
        def chat_message(self, **_payload):
            return {
                "tool_calls": [
                    {
                        "function": {
                            "name": "read_indexed_document",
                            "arguments": {"source_id": source_id},
                        }
                    }
                ]
            }

        def select_evidence(self, question, passages, sections):
            assert question == "What does guide.pdf say?"
            assert passages == [chunk.text for chunk in chunks[:4]]
            return EvidenceDraft(
                evidence=[EvidenceSelection(passage=4, quote=passages[3])]
            )

    real_read = tool_workflow.load_document_passages
    monkeypatch.setattr(tool_workflow, "load_document_passages", checked_read)
    monkeypatch.setitem(
        app.dependency_overrides, get_database_engine, lambda: migrated_corpus
    )
    monkeypatch.setitem(app.dependency_overrides, get_evidence_selector, Model)

    with TestClient(app) as client:
        response = client.post(
            "/tools/answer", json={"question": "What does guide.pdf say?"}
        )

    assert response.status_code == 200
    assert response.json()["tool"] == {
        "name": "read_indexed_document",
        "input": source_id,
        "passages": 4,
    }
    assert response.json()["answer"]["citations"][0]["chunk"] == {
        "source_id": source_id,
        "page_number": 4,
        "text": "On page 4.",
    }
    with migrated_corpus.connect() as connection:
        assert (
            connection.exec_driver_sql("SHOW transaction_read_only").scalar() == "off"
        )


def test_answer_history_persists_snapshots_and_lists_newest_first(
    migrated_corpus, monkeypatch
):
    monkeypatch.setitem(
        app.dependency_overrides, get_database_engine, lambda: migrated_corpus
    )
    snapshots = {
        "How do I recover?": Answer(
            "answered",
            f"{SHARED.text} [1]\n\n{KEYWORD_ONLY.text} [2]",
            [
                AnswerCitation(1, SHARED.text, SHARED),
                AnswerCitation(2, KEYWORD_ONLY.text, KEYWORD_ONLY),
            ],
        ),
        "Where is the phone number?": Answer("abstained", None, []),
    }
    calls = []

    def generate(_engine, _selector, *, question):
        calls.append(question)
        return snapshots[question]

    monkeypatch.setattr(answer_api, "answer_question", generate)
    with TestClient(app) as client:
        path = "/answer/history"
        assert client.get(path).json() == {"entries": [], "next_before": None}
        assert (
            client.post("/answer", json={"question": "How do I recover?"}).status_code
            == 200
        )
        assert client.get(path).json()["entries"] == []
        first = client.post(path, json={"question": "  How do I recover?  "})
        second = client.post(path, json={"question": "Where is the phone number?"})
        assert first.status_code == second.status_code == 201
        saved = first.json()
        newer = second.json()
        summary = client.get(path, params={"limit": 1}).json()
        assert summary == {
            "entries": [
                {key: value for key, value in newer.items() if key != "result"}
            ],
            "next_before": newer["id"],
        }
        older = client.get(path, params={"before": summary["next_before"]}).json()
        assert [row["id"] for row in older["entries"]] == [saved["id"]]
        assert older["next_before"] is None
        assert client.get(f"{path}/{saved['id']}").json() == saved
        assert (
            client.get(f"{path}/{newer['id']}").json()["result"]["status"]
            == "abstained"
        )
        assert client.get(f"{path}/{newer['id'] + 1}").status_code == 404
    assert calls == [
        "How do I recover?",
        "How do I recover?",
        "Where is the phone number?",
    ]


def test_answer_benchmark_uses_real_ingestion_and_retrieval(tmp_path, monkeypatch):
    source_id = "fixture.pdf"
    quote = "Restart the service."
    dataset = tmp_path / "answer-cases.json"
    dataset.write_text(
        json.dumps(
            {
                "version": 1,
                "documents": [
                    {
                        "source_id": source_id,
                        "path": "tests/fixtures/pdf-pagination.pdf",
                    }
                ],
                "cases": [
                    {
                        "id": "restart",
                        "question": "What action should I take?",
                        "expected_status": "answered",
                        "expected_citations": [
                            {"source_id": source_id, "page_number": 1, "quote": quote}
                        ],
                    },
                    {
                        "id": "missing-command",
                        "question": "Which shell command should I use?",
                        "expected_status": "abstained",
                        "expected_citations": [],
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    class Selector:
        def select_evidence(self, question, passages, sections):
            assert passages[0] == quote
            return EvidenceDraft(
                evidence=[EvidenceSelection(passage=1, quote=quote)]
                if question == "What action should I take?"
                else []
            )

    monkeypatch.setattr(
        ingestion_api, "embed_passages", lambda texts: [QUERY_VECTOR] * len(texts)
    )
    monkeypatch.setattr(retrieval, "embed_passages", lambda _texts: [QUERY_VECTOR])
    monkeypatch.setattr(
        retrieval,
        "score_passages",
        lambda _query, passages: [float(quote == text) for text in passages],
    )
    monkeypatch.setattr(
        answer_benchmark, "ollama_metadata", lambda _settings: {"model": "fixture"}
    )
    monkeypatch.setitem(app.dependency_overrides, get_evidence_selector, Selector)
    original_overrides = app.dependency_overrides

    report = answer_benchmark.run_benchmark(dataset, repeats=2)

    assert app.dependency_overrides is original_overrides
    assert report["summary"]["passed"] == 4
    assert report["summary"]["citation_precision"] == 1
    assert report["summary"]["abstention_accuracy"] == 1
    assert report["cases"][0]["response"]["citations"][0]["chunk"]["page_number"] == 1
    assert report["drafts"]["quotes_proposed"] == 2
    assert report["drafts"]["quotes_rejected"] == 0
    assert report["cases"][0]["drafts"][0]["quotes"][0]["match"] == "verbatim"


def test_named_read_filters_both_rankings_before_limits(migrated_corpus, monkeypatch):
    count = HYBRID_CANDIDATE_LIMIT + 1
    distractors = [
        TextChunk("other.txt", i, i, "ATLAS402 ATLAS402 ATLAS402")
        for i in range(1, count + 1)
    ]
    save_document(
        migrated_corpus,
        StoredDocument(
            "other.txt", distractors, MODEL_ID, MODEL_REVISION, [QUERY_VECTOR] * count
        ),
    )
    monkeypatch.setattr(retrieval, "embed_passages", lambda texts: [QUERY_VECTOR])
    candidates = retrieval.retrieve_hybrid(
        migrated_corpus, query="ATLAS402", limit=4, source_id="worker.pdf"
    )
    assert {hit.chunk for hit in candidates} == {SHARED, SEMANTIC_ONLY}
    shared = next(hit for hit in candidates if hit.chunk == SHARED)
    assert (shared.semantic_rank, shared.keyword_rank) == (2, 1)

    def score(query, passages):
        assert query == "ATLAS402"
        assert set(passages) <= {SHARED.text, SEMANTIC_ONLY.text}
        return [float(text == SHARED.text) for text in passages]

    monkeypatch.setattr(retrieval, "score_passages", score)
    passages, sections, trace = tool_workflow.run_document_tool(
        migrated_corpus,
        tool_workflow.ReadArguments(source_id="worker.pdf"),
        read_query="ATLAS402",
    )
    assert passages == [SHARED, SEMANTIC_ONLY]
    assert sections == [None, None]
    assert trace.input == "worker.pdf"
    missing, _, _ = tool_workflow.run_document_tool(
        migrated_corpus,
        tool_workflow.ReadArguments(source_id="Worker.pdf"),
        read_query="ATLAS402",
    )
    assert missing == []


def test_workspace_keys_isolate_document_and_history_databases(monkeypatch, tmp_path):
    import secrets
    from hashlib import sha256

    from app.db import workspace_engine
    from app.history import save_answer
    from evaluation.benchmark import _temporary_database

    keys = [secrets.token_urlsafe(32) for _ in range(2)]
    with _temporary_database() as first, _temporary_database() as second:
        save_document(
            first,
            StoredDocument(
                "worker.pdf", [SHARED], MODEL_ID, MODEL_REVISION, [QUERY_VECTOR]
            ),
        )
        entry = save_answer(first, "Test question", Answer("abstained", None, []))
        names = [first.url.database, second.url.database]
        grants = [
            {
                "digest": sha256(k.encode()).hexdigest(),
                "role": "reader",
                "database": name,
            }
            for k, name in zip(keys, names, strict=True)
        ]
        path = tmp_path / "access.json"
        path.write_text(json.dumps(grants))
        monkeypatch.setenv("ATLAS_ACCESS_FILE", str(path))
        try:
            with TestClient(app) as client:
                for key, expected in zip(keys, [["worker.pdf"], []], strict=True):
                    headers = {"Authorization": f"Bearer {key}"}
                    catalog = client.get(
                        "/ingestion/documents/catalog", headers=headers
                    )
                    assert catalog.json()["source_ids"] == expected
                    history = client.get(f"/answer/history/{entry.id}", headers=headers)
                    assert history.status_code == (200 if expected else 404)
        finally:
            for name in names:
                workspace_engine(name).dispose()
            workspace_engine.cache_clear()


def test_section_is_searchable_and_travels_with_each_hit(migrated_corpus, monkeypatch):
    limit = TextChunk("gateway.md", 5, 5, "The limit is 40 requests per minute.")
    heading = TextChunk("gateway.md", 3, 3, "## Sandbox tier")
    save_document(
        migrated_corpus,
        StoredDocument(
            "gateway.md",
            [heading, limit],
            MODEL_ID,
            MODEL_REVISION,
            [OTHER_VECTOR, QUERY_VECTOR],
            sections=["Gateway", "Gateway > Sandbox tier"],
        ),
    )

    # The passage never names its tier. Only its section does.
    keyword = find_keyword_chunks(migrated_corpus, query="sandbox limit", limit=5)
    assert [(hit.chunk, hit.section) for hit in keyword] == [
        (limit, "Gateway > Sandbox tier")
    ]
    # A document saved before sections existed is still found by its text.
    old = find_keyword_chunks(migrated_corpus, query="ATLAS402", limit=5)
    assert {hit.section for hit in old} == {None}

    loaded = load_document(migrated_corpus, "gateway.md")
    assert list(loaded.sections) == ["Gateway", "Gateway > Sandbox tier"]

    monkeypatch.setattr(retrieval, "embed_passages", lambda texts: [QUERY_VECTOR])
    seen = []

    def score(query, passages):
        seen.extend(passages)
        return [float("Sandbox tier\nThe limit" in text) for text in passages]

    monkeypatch.setattr(retrieval, "score_passages", score)
    top = retrieval.retrieve_reranked(
        migrated_corpus, query="sandbox limit", limit=1, source_id="gateway.md"
    )
    assert "Gateway > Sandbox tier\nThe limit is 40 requests per minute." in seen
    assert [(hit.chunk, hit.section) for hit in top] == [
        (limit, "Gateway > Sandbox tier")
    ]


def test_hybrid_keyword_ranking_needs_only_some_of_the_question_words(
    migrated_corpus, monkeypatch
):
    question = "How do I restart the worker when ATLAS402 appears again?"
    monkeypatch.setattr(retrieval, "embed_passages", lambda texts: [QUERY_VECTOR])

    # Keyword search keeps web search syntax, where every word is required.
    assert find_keyword_chunks(migrated_corpus, query=question, limit=5) == []

    hits = retrieval.retrieve_hybrid(migrated_corpus, query=question, limit=5)
    ranks = {hit.chunk: hit.keyword_rank for hit in hits}
    # Three shared words close together outrank one repeated word.
    assert ranks[SHARED] == 1
    assert ranks[KEYWORD_ONLY] == 2
    assert ranks[SEMANTIC_ONLY] == 3

    # A question made only of stop words has no keyword ranking and still succeeds.
    stop_words = retrieval.retrieve_hybrid(
        migrated_corpus, query="what is the", limit=5
    )
    assert stop_words
    assert {hit.keyword_rank for hit in stop_words} == {None}
