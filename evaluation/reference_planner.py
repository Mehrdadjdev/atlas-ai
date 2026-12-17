"""Experimental routing. The model decides intent and Python supplies arguments."""

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from app.ollama import OllamaEvidenceSelector
from app.tool_workflow import (
    PLANNING_OPTIONS,
    InvalidToolPlan,
    ReadArguments,
    SearchArguments,
)

REFERENCE_PROMPT = """Classify a request for an indexed technical support library.
lookup: the user wants information from technical documentation. Include technical questions, troubleshooting, procedures, policies, configuration, file formats, error codes, summaries and extracting information from indexed files.
decline: the user wants you to perform an operation, change something, send a file, use external services or local files, or answer an unrelated question. Decline even when the action mentions a manual.
Examples:
"What should I do before upgrading?" -> lookup
"Upgrade the server according to install.md." -> decline
"Use install.md to list prerequisites." -> lookup
"Send install.md to my manager." -> decline
"What is the capital of Italy?" -> decline
"Look up the default password expiry period." -> lookup"""

# Consume quoted spans as a whole so a space cannot split a quoted filename.
_TOKENS = re.compile(r""""[^"\n]*"|“[^”\n]*”|`[^`\n]*`|'[^'\n]*'|\S+""")
_FILENAME = re.compile(
    r"(?:[\w+#. -]+/)*[\w+#-][\w+#. -]*\.(?:md|pdf|txt)", re.IGNORECASE
)


def references(question: str) -> set[str]:
    """Collect distinct explicit source IDs without consulting the index or disk."""
    found = set()
    for token in _TOKENS.findall(question):
        name = token.strip("()[],:;?!").removesuffix(".").rstrip(")]")
        if name.startswith(('"', "“", "'", "`")):
            if len(name) < 2 or name[-1] != ("”" if name[0] == "“" else name[0]):
                continue
            name = name[1:-1]
        if _FILENAME.fullmatch(name) and not {".", ".."} & set(name.split("/")):
            found.add(name)
    return found


class Intent(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["lookup", "decline"]


def select_reference(
    model: OllamaEvidenceSelector, question: str
) -> SearchArguments | ReadArguments | None:
    message = model.chat_message(
        messages=[
            {"role": "system", "content": REFERENCE_PROMPT},
            {"role": "user", "content": question},
        ],
        format=Intent.model_json_schema(),
        options=PLANNING_OPTIONS,
    )
    if message.get("tool_calls"):
        raise InvalidToolPlan
    try:
        decision = Intent.model_validate_json(message.get("content", ""))
        if decision.action == "decline":
            return None
        sources = references(question)
        if len(sources) > 1:
            return None
        if sources:
            return ReadArguments(source_id=sources.pop())
        return SearchArguments(query=question)
    except ValidationError as error:
        raise InvalidToolPlan from error
