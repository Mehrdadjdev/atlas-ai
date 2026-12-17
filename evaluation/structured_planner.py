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

EXAMPLE_PROMPT = """Choose a route for an indexed technical support library. Output only the JSON decision.
search_index: answer a technical question using the library, including troubleshooting, procedures and error codes. Use an empty source_id.
read_indexed_document: look up a named document with an extension such as .md, .txt or .pdf (any case). Copy the full source_id including folders and spaces, without quotes.
decline: the request is unrelated to technical support documents, asks for a real operation or change, or requires external access. Use an empty source_id.
Examples:
"How do I reboot a switch?" -> {"action":"search_index","source_id":""}
"Reboot the switch now." -> {"action":"decline","source_id":""}
"Check IT/Boot.PDF for reset steps." -> {"action":"read_indexed_document","source_id":"IT/Boot.PDF"}
"Delete IT/Boot.PDF." -> {"action":"decline","source_id":""}
"How many meters are in a mile?" -> {"action":"decline","source_id":""}"""


INTENT_PROMPT = """Route requests for an indexed technical support library. Apply these rules in order.
1. decline if asked to perform an operation, modify or send a file, access external services, or do anything unrelated to technical documentation. Even if a file is named, decline such actions.
2. For questions about the contents of a specific document, including troubleshooting and yes/no questions, choose read_indexed_document whenever the user supplies a filename ending in .md, .txt or .pdf (any case). Copy the full ID exactly, preserving folders, spaces and punctuation. Omit surrounding quotes.
3. For all other technical documentation questions, including how to perform an operation, choose search_index. A topic or product name alone is never a filename. Never invent a path.
Use an empty source_id for search_index and decline.
Examples:
"Is retry enabled in sys/proxy.1.md?" -> {"action":"read_indexed_document","source_id":"sys/proxy.1.md"}
"Enable retry using sys/proxy.1.md." -> {"action":"decline","source_id":""}
"How do I enable retry?" -> {"action":"search_index","source_id":""}
'What does "IT/Boot #3.PDF" say about E91?' -> {"action":"read_indexed_document","source_id":"IT/Boot #3.PDF"}
"Update IT/Boot #3.PDF." -> {"action":"decline","source_id":""}
"Look up the boot requirements for Blue Valley." -> {"action":"search_index","source_id":""}
"How many meters are in a mile?" -> {"action":"decline","source_id":""}"""


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["search_index", "read_indexed_document", "decline"]
    source_id: str


def select_structured(
    model: OllamaEvidenceSelector, question: str, *, prompt: str = PROMPT
) -> SearchArguments | ReadArguments | None:
    message = model.chat_message(
        messages=[
            {"role": "system", "content": prompt},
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
