import pytest
from fastapi.testclient import TestClient

from app import answers
from app.answers import EvidenceDraft, EvidenceSelection
from app.db import get_database_engine
from app.ingestion import PdfChunk, TextChunk
from app.main import app
from app.ollama import (
    OllamaResponseError,
    OllamaTimedOut,
    OllamaUnavailable,
    get_evidence_selector,
)
from app.retrieval import RerankedHit

client = TestClient(app)
PDF = PdfChunk("guide.pdf", 3, "Restart the service.")
TEXT = TextChunk(
    "guide.txt", 7, 9, "Checklist\nVerify the worker status.\nEnd of checklist."
)


@pytest.fixture
def answer_context(monkeypatch):
    class Selector:
        def select_evidence(self, question, passages):
            pytest.fail("A test must explicitly set the expected model behavior")

    selector = Selector()
    engine = object()
    monkeypatch.setitem(app.dependency_overrides, get_database_engine, lambda: engine)
    monkeypatch.setitem(
        app.dependency_overrides, get_evidence_selector, lambda: selector
    )

    def retrieve(current_engine, *, query, limit):
        assert current_engine is engine
        assert query == "How do I recover?"
        assert limit == 4
        return [
            RerankedHit(PDF, 0.03, 1, 1, 5.0),
            RerankedHit(TEXT, 0.02, 2, None, 4.0, section="Guide > Checklist"),
        ]

    monkeypatch.setattr(answers, "retrieve_reranked", retrieve)
    return selector


def test_answer_uses_verbatim_quotes_and_server_owned_citations(
    answer_context, monkeypatch
):
    def select(question, passages, sections):
        assert question == "How do I recover?"
        assert passages == [PDF.text, TEXT.text]
        assert sections == [None, "Guide > Checklist"]
        verify = EvidenceSelection(passage=2, quote="Verify the worker status.")
        return EvidenceDraft(
            evidence=[EvidenceSelection(passage=1, quote=PDF.text), verify, verify]
        )

    monkeypatch.setattr(answer_context, "select_evidence", select)

    response = client.post("/answer", json={"question": " How do I recover? "})

    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "answered"
    assert (
        result["answer"] == "Restart the service. [1]\n\nVerify the worker status. [2]"
    )
    assert result["citations"] == [
        {
            "number": 1,
            "quote": PDF.text,
            "chunk": {"source_id": "guide.pdf", "page_number": 3, "text": PDF.text},
        },
        {
            "number": 2,
            "quote": "Verify the worker status.",
            "chunk": {
                "source_id": "guide.txt",
                "start_line": 7,
                "end_line": 9,
                "text": TEXT.text,
            },
        },
    ]


def test_answer_cites_the_passage_wording_when_only_whitespace_differs(
    answer_context, monkeypatch
):
    joined = EvidenceSelection(
        passage=2, quote="Verify the worker status.  End of checklist."
    )
    monkeypatch.setattr(
        answer_context,
        "select_evidence",
        lambda *_args: EvidenceDraft(evidence=[joined, joined]),
    )

    response = client.post("/answer", json={"question": "How do I recover?"})

    wording = "Verify the worker status.\nEnd of checklist."
    result = response.json()
    assert wording in TEXT.text
    assert result["status"] == "answered"
    assert result["answer"] == f"{wording} [1]"
    assert [citation["quote"] for citation in result["citations"]] == [wording]


@pytest.mark.parametrize(
    "evidence",
    [
        [],
        [EvidenceSelection(passage=3, quote=PDF.text)],
        [EvidenceSelection(passage=2, quote=PDF.text)],
        [EvidenceSelection(passage=2, quote="verify the worker status.")],
        [EvidenceSelection(passage=2, quote="Verify worker status.")],
        [EvidenceSelection(passage=2, quote="Checklist End of checklist.")],
        [EvidenceSelection(passage=2, quote="Verify the workerstatus.")],
    ],
)
def test_answer_abstains_when_evidence_is_missing_or_invalid(
    answer_context, monkeypatch, evidence
):
    monkeypatch.setattr(
        answer_context,
        "select_evidence",
        lambda *_args: EvidenceDraft(evidence=evidence),
    )

    response = client.post("/answer", json={"question": "How do I recover?"})

    assert response.status_code == 200
    assert response.json() == {"status": "abstained", "answer": None, "citations": []}


def test_answer_skips_the_model_when_there_are_no_passages(answer_context, monkeypatch):
    monkeypatch.setattr(answers, "retrieve_reranked", lambda *_args, **_kwargs: [])

    response = client.post("/answer", json={"question": "How do I recover?"})

    assert response.status_code == 200
    assert response.json() == {"status": "abstained", "answer": None, "citations": []}


@pytest.mark.parametrize(
    ("error", "status"),
    [(OllamaUnavailable, 503), (OllamaTimedOut, 504), (OllamaResponseError, 502)],
)
def test_answer_reports_provider_failures(answer_context, monkeypatch, error, status):
    def fail(*_args):
        raise error("private provider details")

    monkeypatch.setattr(answer_context, "select_evidence", fail)

    response = client.post("/answer", json={"question": "How do I recover?"})

    assert response.status_code == status
    assert "private provider details" not in response.text


def test_answer_rejects_a_blank_question(answer_context):
    assert client.post("/answer", json={"question": " "}).status_code == 422
