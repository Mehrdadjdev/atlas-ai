from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import ingestion_api
from app.embeddings import (
    MODEL_DIMENSIONS,
    MODEL_ID,
    MODEL_REVISION,
    EmbeddingModelUnavailable,
)
from app.main import app

client = TestClient(app)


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
