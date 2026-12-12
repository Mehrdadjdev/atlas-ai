from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, StringConstraints
from sqlalchemy import Engine

from app.answers import Answer, EvidenceSelector, answer_question
from app.db import get_database_engine
from app.ollama import (
    OllamaResponseError,
    OllamaTimedOut,
    OllamaUnavailable,
    get_evidence_selector,
)

router = APIRouter(tags=["answers"])


class AnswerRequest(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


@router.post("/answer", operation_id="answer_question")
def answer(
    request: AnswerRequest,
    engine: Annotated[Engine, Depends(get_database_engine)],
    selector: Annotated[EvidenceSelector, Depends(get_evidence_selector)],
) -> Answer:
    """Answer with excerpts linked to their original source passages."""
    try:
        return answer_question(engine, selector, question=request.question)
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
