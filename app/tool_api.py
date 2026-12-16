from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, StringConstraints
from sqlalchemy import Engine

from app.db import get_database_engine
from app.ollama import (
    OllamaEvidenceSelector,
    OllamaResponseError,
    OllamaTimedOut,
    OllamaUnavailable,
    get_evidence_selector,
)
from app.tool_workflow import InvalidToolPlan, ToolAnswer, answer_with_tool

router = APIRouter(tags=["tools"])


class ToolQuestion(BaseModel):
    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
    ]


@router.post("/tools/answer", operation_id="answer_with_indexed_tools")
def tool_answer(
    request: ToolQuestion,
    engine: Annotated[Engine, Depends(get_database_engine)],
    model: Annotated[OllamaEvidenceSelector, Depends(get_evidence_selector)],
) -> ToolAnswer:
    """Select one read-only indexed-document tool and answer with its cited passages."""
    try:
        return answer_with_tool(engine, model, request.question)
    except InvalidToolPlan as error:
        raise HTTPException(
            502,
            "Ollama proposed an unsupported tool call. Try asking about indexed documents.",
        ) from error
    except OllamaUnavailable as error:
        raise HTTPException(
            503, "Start Ollama and pull the configured answer model."
        ) from error
    except OllamaTimedOut as error:
        raise HTTPException(504, "The local answer model timed out.") from error
    except OllamaResponseError as error:
        raise HTTPException(
            502, "The local model returned an invalid response."
        ) from error
