"""Experimental routing with a constrained output schema and a verbatim search query."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from app.ollama import OllamaEvidenceSelector
from app.tool_workflow import (
    PLANNING_OPTIONS,
    InvalidToolPlan,
    ReadArguments,
    SearchArguments,
)

PROMPT = """Route each request for a read-only technical documentation assistant.
First decline anything outside technical document lookup, including general knowledge,
calculations, conversions, creative writing, external lookups, actions, and changes.
Asking what a procedure says is a lookup. Performing the procedure is an action.
For a lookup naming a document with a file extension, always choose read_indexed_document.
Copy the entire ID verbatim including directories, punctuation, spaces and original case.
Extensions such as .pdf, .md and .txt are case insensitive. Exclude surrounding quotes.
For other documentation lookups choose search_index.
For search_index and decline, source_id must be an empty string."""


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["search_index", "read_indexed_document", "decline"]
    source_id: str


def select_structured(
    model: OllamaEvidenceSelector, question: str
) -> SearchArguments | ReadArguments | None:
    message = model.chat_message(
        messages=[
            {"role": "system", "content": PROMPT},
            {"role": "user", "content": question},
        ],
        format=Decision.model_json_schema(),
        options=PLANNING_OPTIONS,
    )
    if message.get("tool_calls"):
        raise InvalidToolPlan
    try:
        decision = Decision.model_validate_json(message.get("content", ""))
        if decision.action == "read_indexed_document":
            if decision.source_id not in question:
                raise InvalidToolPlan
            return ReadArguments(source_id=decision.source_id)
        if decision.source_id:
            raise InvalidToolPlan
        if decision.action == "search_index":
            return SearchArguments(query=question)
        return None
    except ValidationError as error:
        raise InvalidToolPlan from error
