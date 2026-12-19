from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import ingestion_api
from app.db import get_database_engine
from app.document_store import DocumentAlreadyExists, StoredDocument
from app.embeddings import (
    MODEL_DIMENSIONS,
    MODEL_ID,
    MODEL_REVISION,
    EmbeddingModelUnavailable,
)
from app.ingestion_api import MAX_STORED_PASSAGES
from app.main import app
from app.token_budget import TOKEN_LIMIT, count_tokens

client = TestClient(app)


@pytest.fixture
def database_engine(monkeypatch):
    engine = object()
    monkeypatch.setitem(app.dependency_overrides, get_database_engine, lambda: engine)
    return engine


@pytest.mark.parametrize(
    ("filename", "first_line"), [("guide.txt", "Recovery"), ("guide.MD", "# Recovery")]
)
def test_preview_preserves_line_citations(filename, first_line):
    content = f"{first_line}\n\nRestart the service.\n".encode()

    response = client.post("/ingestion/preview", files={"file": (filename, content)})

    assert response.status_code == 200
    assert response.json() == {
        "source_id": filename,
        "chunks": [
            {"source_id": filename, "start_line": 1, "end_line": 1, "text": first_line},
            {
                "source_id": filename,
                "start_line": 3,
                "end_line": 3,
                "text": "Restart the service.",
            },
        ],
    }


def test_preview_preserves_pdf_page_citations():
    path = Path(__file__).with_name("fixtures") / "pdf-pagination.pdf"
    source_id = "runbooks/maintenance.pdf"

    response = client.post(
        "/ingestion/preview",
        files={"file": (path.name, path.read_bytes())},
        data={"source_id": source_id},
    )

    assert response.status_code == 200
    assert response.json() == {
        "source_id": source_id,
        "chunks": [
            {"source_id": source_id, "page_number": 1, "text": "Restart the service."},
            {"source_id": source_id, "page_number": 3, "text": "Verify the status."},
        ],
    }


@pytest.mark.parametrize(
    ("filename", "content", "status", "detail"),
    [
        ("guide.docx", b"document", 415, "Choose a .txt, .md, or .pdf file."),
        ("guide.txt", b"\xff", 422, "Text files must use UTF-8."),
        ("guide.pdf", b"broken", 422, "Could not read the PDF."),
    ],
)
def test_preview_reports_invalid_documents(filename, content, status, detail):
    response = client.post("/ingestion/preview", files={"file": (filename, content)})

    assert response.status_code == status
    assert response.json() == {"detail": detail}


def test_preview_rejects_oversized_request():
    content = b"x" * (5 * 1024 * 1024)

    response = client.post("/ingestion/preview", files={"file": ("guide.txt", content)})

    assert response.status_code == 413


def test_preview_rejects_blank_document_id():
    response = client.post(
        "/ingestion/preview",
        files={"file": ("guide.txt", b"Recovery")},
        data={"source_id": "  "},
    )

    assert response.status_code == 422
    assert response.json() == {"detail": "Enter a nonblank document ID."}


def test_preview_embeddings_align_with_cited_passages(monkeypatch):
    vectors = [[1.0] * MODEL_DIMENSIONS, [2.0] * MODEL_DIMENSIONS]

    def embed(texts):
        assert texts == ["Restart the service.", "Verify the status."]
        return vectors

    monkeypatch.setattr(ingestion_api, "embed_passages", embed)
    path = Path(__file__).with_name("fixtures") / "pdf-pagination.pdf"

    response = client.post(
        "/ingestion/preview?embed=true", files={"file": (path.name, path.read_bytes())}
    )

    assert response.status_code == 200
    result = response.json()
    assert [chunk["page_number"] for chunk in result["chunks"]] == [1, 3]
    assert result["embeddings"] == {
        "model": MODEL_ID,
        "revision": MODEL_REVISION,
        "dimensions": MODEL_DIMENSIONS,
        "vectors": vectors,
    }


def test_preview_rejects_too_many_passages_for_embeddings():
    response = client.post(
        "/ingestion/preview?embed=true", files={"file": ("guide.txt", b"Step\n\n" * 33)}
    )

    assert response.status_code == 422
    assert response.json() == {"detail": "Embed up to 32 passages at a time."}


def test_preview_divides_passages_to_fit_the_embedding_model(monkeypatch):
    sentence = "The relay keeps every accepted message until the consumer confirms it. "

    def embed(texts):
        assert len(texts) == 2
        assert all(count_tokens(text) <= TOKEN_LIMIT for text in texts)
        return [[1.0] * MODEL_DIMENSIONS] * len(texts)

    monkeypatch.setattr(ingestion_api, "embed_passages", embed)

    response = client.post(
        "/ingestion/preview?embed=true",
        files={"file": ("guide.txt", (sentence * 25).encode())},
    )

    assert response.status_code == 200
    assert [
        (chunk["start_line"], chunk["end_line"]) for chunk in response.json()["chunks"]
    ] == [(1, 1), (1, 1)]


def test_preview_explains_how_to_prepare_missing_model(monkeypatch):
    def unavailable(texts):
        raise EmbeddingModelUnavailable

    monkeypatch.setattr(ingestion_api, "embed_passages", unavailable)

    response = client.post(
        "/ingestion/preview?embed=true", files={"file": ("guide.txt", b"Recovery")}
    )

    assert response.status_code == 503
    assert (
        "uv run --extra embeddings python -m app.embeddings"
        in response.json()["detail"]
    )


def test_store_and_read_document_preserve_passages_and_vectors(
    database_engine, monkeypatch
):
    records: dict[str, StoredDocument] = {}
    vectors = [[0.5] * MODEL_DIMENSIONS, [0.25] * MODEL_DIMENSIONS]

    def save(engine, document):
        assert engine is database_engine
        records[document.source_id] = document

    def load(engine, source_id):
        assert engine is database_engine
        return records.get(source_id)

    monkeypatch.setattr(ingestion_api, "save_document", save)
    monkeypatch.setattr(ingestion_api, "load_document", load)
    monkeypatch.setattr(ingestion_api, "embed_passages", lambda texts: vectors)
    filename = "guide.txt"
    source_id = "runbooks/guide.txt"

    stored = client.post(
        "/ingestion/documents",
        files={"file": (filename, b"First\n\nSecond\n")},
        data={"source_id": source_id},
    )
    loaded = client.get("/ingestion/documents", params={"source_id": source_id})

    assert stored.status_code == 201
    assert loaded.status_code == 200
    assert loaded.json() == stored.json()
    assert loaded.json()["embeddings"]["vectors"] == vectors
    assert [chunk["start_line"] for chunk in loaded.json()["chunks"]] == [1, 3]


def test_store_embeds_and_saves_each_passage_under_its_section(
    database_engine, monkeypatch
):
    saved = []
    embedded = []

    def embed(texts):
        embedded.extend(texts)
        return [[1.0] * MODEL_DIMENSIONS] * len(texts)

    monkeypatch.setattr(
        ingestion_api, "save_document", lambda engine, document: saved.append(document)
    )
    monkeypatch.setattr(ingestion_api, "embed_passages", embed)

    response = client.post(
        "/ingestion/documents",
        files={"file": ("gateway.md", b"# Gateway\n\n## Sandbox tier\n\nLimit 40.\n")},
    )

    assert response.status_code == 201
    assert embedded == [
        "# Gateway",
        "Gateway\n## Sandbox tier",
        "Gateway > Sandbox tier\nLimit 40.",
    ]
    assert list(saved[0].sections) == [None, "Gateway", "Gateway > Sandbox tier"]
    # A section is search context. The cited passage text stays as written.
    assert [chunk["text"] for chunk in response.json()["chunks"]] == [
        "# Gateway",
        "## Sandbox tier",
        "Limit 40.",
    ]
    assert "sections" not in response.json()


def test_store_accepts_more_passages_than_the_interactive_preview(
    database_engine, monkeypatch
):
    saved = []
    monkeypatch.setattr(
        ingestion_api, "save_document", lambda engine, document: saved.append(document)
    )
    monkeypatch.setattr(
        ingestion_api,
        "embed_passages",
        lambda texts: [[1.0] * MODEL_DIMENSIONS] * len(texts),
    )

    response = client.post(
        "/ingestion/documents",
        files={"file": ("guide.txt", b"Step\n\n" * MAX_STORED_PASSAGES)},
    )

    assert response.status_code == 201
    assert len(saved[0].chunks) == len(saved[0].vectors) == MAX_STORED_PASSAGES


def test_store_rejects_a_document_with_too_many_passages(database_engine, monkeypatch):
    def embed(texts):
        raise AssertionError("An oversized document must not reach the model.")

    monkeypatch.setattr(ingestion_api, "embed_passages", embed)

    response = client.post(
        "/ingestion/documents",
        files={"file": ("guide.txt", b"Step\n\n" * (MAX_STORED_PASSAGES + 1))},
    )

    assert response.status_code == 422
    assert response.json() == {
        "detail": "The document has 513 passages. Store up to 512 per document."
    }


def test_store_reports_duplicate_document_id(database_engine, monkeypatch):
    def duplicate(engine, document):
        raise DocumentAlreadyExists(document.source_id)

    monkeypatch.setattr(ingestion_api, "save_document", duplicate)
    monkeypatch.setattr(
        ingestion_api, "embed_passages", lambda texts: [[1.0] * MODEL_DIMENSIONS]
    )

    response = client.post(
        "/ingestion/documents", files={"file": ("guide.txt", b"Recovery")}
    )

    assert response.status_code == 409


def test_store_rejects_empty_document(database_engine):
    response = client.post("/ingestion/documents", files={"file": ("blank.txt", b"\n")})

    assert response.status_code == 422


def test_read_returns_not_found_for_unknown_id(database_engine, monkeypatch):
    monkeypatch.setattr(ingestion_api, "load_document", lambda engine, source_id: None)

    response = client.get("/ingestion/documents", params={"source_id": "missing"})

    assert response.status_code == 404


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 101}, {"after": ""}])
def test_catalog_rejects_invalid_paging(database_engine, params):
    response = client.get("/ingestion/documents/catalog", params=params)
    assert response.status_code == 422
