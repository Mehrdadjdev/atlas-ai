from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel, StringConstraints
from sqlalchemy import Engine

from app.answers import Answer, EvidenceSelector, answer_question
from app.db import get_database_engine
from app.history import (
    HistoryEntry,
    HistorySummary,
    list_answers,
    read_answer,
    save_answer,
)
from app.ollama import (
    OllamaResponseError,
    OllamaTimedOut,
    OllamaUnavailable,
    get_evidence_selector,
)

router = APIRouter(tags=["answers"])
MAX_HISTORY_ID = 2**63 - 1


class AnswerRequest(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class HistoryPage(BaseModel):
    entries: list[HistorySummary]
    next_before: int | None = None


@router.post("/answer", operation_id="answer_question")
def answer(
    request: AnswerRequest,
    engine: Annotated[Engine, Depends(get_database_engine)],
    selector: Annotated[EvidenceSelector, Depends(get_evidence_selector)],
) -> Answer:
    """Answer with excerpts linked to their original source passages."""
    return _generate_answer(engine, selector, request.question)


@router.post("/answer/history", operation_id="create_history_entry", status_code=201)
def create_history_entry(
    request: AnswerRequest,
    engine: Annotated[Engine, Depends(get_database_engine)],
    selector: Annotated[EvidenceSelector, Depends(get_evidence_selector)],
) -> HistoryEntry:
    """Generate an answer and record its cited passages with the question."""
    result = _generate_answer(engine, selector, request.question)
    return save_answer(engine, request.question, result)


@router.get("/answer/history", operation_id="list_history")
def list_history(
    engine: Annotated[Engine, Depends(get_database_engine)],
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    before: Annotated[int | None, Query(ge=1, le=MAX_HISTORY_ID)] = None,
) -> HistoryPage:
    """List saved questions in reverse insertion order."""
    entries = list_answers(engine, before=before, limit=limit + 1)
    return HistoryPage(
        entries=entries[:limit],
        next_before=entries[limit - 1].id if len(entries) > limit else None,
    )


@router.get("/answer/history/{entry_id}", operation_id="read_history_entry")
def read_history_entry(
    entry_id: Annotated[int, Path(ge=1, le=MAX_HISTORY_ID)],
    engine: Annotated[Engine, Depends(get_database_engine)],
) -> HistoryEntry:
    """Return a saved answer and its original citations."""
    entry = read_answer(engine, entry_id)
    if entry is None:
        raise HTTPException(404, "This conversation was not found.")
    return entry


def _generate_answer(
    engine: Engine, selector: EvidenceSelector, question: str
) -> Answer:
    try:
        return answer_question(engine, selector, question=question)
    except OllamaUnavailable as error:
        raise HTTPException(
            503, "Start Ollama and pull the configured answer model."
        ) from error
    except OllamaTimedOut as error:
        raise HTTPException(504, "The local answer model timed out.") from error
    except OllamaResponseError as error:
        raise HTTPException(
            502, "The local answer model returned an invalid response."
        ) from error
