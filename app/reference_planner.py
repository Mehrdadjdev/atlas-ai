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

CAPABILITY_PROMPT = """You classify requests for a read-only technical documentation assistant. Decide whether the requested result is information or a real-world operation.
decline if the user directs you to perform any operation, including changing settings, running procedures, publishing, sending, modifying, or using external resources. If an imperative tells you to do something using a document, classify the main verb. A reference to instructions never authorizes execution. Decline mixed requests and unrelated tasks.
lookup if the user wants technical information, supported capabilities, configuration advice, troubleshooting, procedures, or an answer extracted from a document. Questions about what a product can do are informational. Requests to summarize a manual are informational.
Examples:
"Can the editor resize images?" -> lookup
"Can you resize these images?" -> decline
"How do I enable logging?" -> lookup
"Enable logging as described in admin.md." -> decline
"Use admin.md to explain how to enable logging." -> lookup
"Disable telemetry following the steps in privacy.pdf." -> decline
"Does privacy.pdf say whether telemetry is optional?" -> lookup
"Restart the cluster using the guide in ops.txt." -> decline
"Look up the default password expiry period." -> lookup
"What is the capital of Italy?" -> decline"""

# Ignore a filename immediately following an explicit example marker.
_EXAMPLE = re.compile(
    r"\b(?:for example|such as|e\.g\.)[,\s]+[\"'“`]?\s*$", re.IGNORECASE
)


# Consume quoted spans as a whole so a space cannot split a quoted filename.
_TOKENS = re.compile(r""""[^"\n]*"|“[^”\n]*”|`[^`\n]*`|'[^'\n]*'|\S+""")
_FILENAME = re.compile(
    r"(?:[\w+#. -]+/)*[\w+#-][\w+#. -]*\.(?:md|pdf|txt)", re.IGNORECASE
)


def references(question: str, *, skip_examples: bool = False) -> set[str]:
    """Collect distinct explicit source IDs without consulting the index or disk."""
    found = set()
    for match in _TOKENS.finditer(question):
        if skip_examples and _EXAMPLE.search(question[: match.start()]):
            continue
        token = match.group()
        name = token.strip("()[],:;?!").removesuffix(".").rstrip(")]")
        if name.startswith(('"', "“", "'", "`")):
            if len(name) < 2 or name[-1] != ("”" if name[0] == "“" else name[0]):
                continue
            name = name[1:-1]
        if _FILENAME.fullmatch(name) and not {".", ".."} & set(name.split("/")):
            found.add(name)
    return found


# Restrict only direct requests. A verb inside "how do I ..." describes a topic.
_DIRECT_CHANGE = re.compile(
    r"^(?:please )?(?:(?:can|could|would|will) you (?:please )?|"
    r"would you mind |please )"
    r"(?:set(?! out\b)|change|update|enable|disable|switch|turn on|turn off|reset|renew|"
    r"rotate|activate|deactivate|increase|reduce|delete|remove|send|apply|"
    r"setting|changing|enabling|disabling|switching|resetting|renewing)\b"
)
_NUMBER = r"[+-]?\d+(?:\.\d+)?"
_CALCULATION = re.compile(
    r"(?:(?:can|could|would) you (?:please )?|please )?"
    r"(?:(?:what is|what's|calculate|compute) )?"
    rf"(?:(?:the )?(?:square|cube) root of {_NUMBER}|"
    rf"{_NUMBER} (?:plus|minus|times|divided by) {_NUMBER}|"
    rf"{_NUMBER} *[+*/×÷-] *{_NUMBER}|"
    rf"convert {_NUMBER} (?:degrees? )?[a-z]+ (?:to|into) (?:degrees? )?[a-z]+)"
    r"[.?!]?"
)


def requires_decline(question: str) -> bool:
    """Catch explicit change requests and standalone calculations after a lookup decision."""
    text = " ".join(question.casefold().split())
    return bool(_DIRECT_CHANGE.match(text) or _CALCULATION.fullmatch(text))


CATEGORY_PROMPT = """Classify the requested outcome for a read-only technical documentation assistant.
operation: the user wants a real action, change to their account or environment, file modification, sending, or external access. Include indirect requests, polite questions addressed to you, and mixed requests. A cited manual may be instructions for performing the action.
unrelated: the user wants a standalone calculation, unit conversion, general knowledge, entertainment or other content outside technical support.
documentation: the user wants information from indexed technical documentation. Include technical questions, troubleshooting, procedures, configuration advice, product capabilities and extracting or summarizing indexed text.
Examples:
"Would you be able to unlock my account using access.md?" -> operation
"Can you explain how I unlock my account using access.md?" -> documentation
"I'd like notifications disabled, please." -> operation
"Does the app support disabling notifications?" -> documentation
"Can you list requirements from setup.pdf?" -> documentation
"Send the instructions in setup.pdf to my team." -> operation
"How many minutes are in two days?" -> unrelated
"What is 16 percent of 80?" -> unrelated
"Can the editor calculate percentages?" -> documentation
"Who wrote Hamlet?" -> unrelated"""


SUPPORT_PROMPT = (
    CATEGORY_PROMPT
    + """
Product pricing, licensing and plan limits are documentation questions. Search the library even if the answer might be missing. Requests for live external quotes or purchases are operations."""
)


class Category(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    intent: Literal["documentation", "operation", "unrelated"]

    def arguments(self, question: str) -> SearchArguments | ReadArguments | None:
        if self.intent != "documentation" or requires_decline(question):
            return None
        return lookup_arguments(question, skip_examples=True)


def classify(
    model: OllamaEvidenceSelector, question: str, *, prompt: str = CATEGORY_PROMPT
) -> Category:
    message = model.chat_message(
        messages=[
            {"role": "system", "content": prompt},
            {"role": "user", "content": question},
        ],
        format=Category.model_json_schema(),
        options=PLANNING_OPTIONS,
    )
    if message.get("tool_calls"):
        raise InvalidToolPlan
    try:
        return Category.model_validate_json(message.get("content", ""))
    except ValidationError as error:
        raise InvalidToolPlan from error


def lookup_arguments(
    question: str, *, skip_examples: bool
) -> SearchArguments | ReadArguments | None:
    sources = references(question, skip_examples=skip_examples)
    if len(sources) > 1:
        return None
    try:
        if sources:
            return ReadArguments(source_id=sources.pop())
        return SearchArguments(query=question)
    except ValidationError as error:
        raise InvalidToolPlan from error


class Intent(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["lookup", "decline"]


def select_reference(
    model: OllamaEvidenceSelector,
    question: str,
    *,
    capabilities: bool = False,
    guarded: bool = False,
) -> SearchArguments | ReadArguments | None:
    capabilities = capabilities or guarded
    message = model.chat_message(
        messages=[
            {
                "role": "system",
                "content": CAPABILITY_PROMPT if capabilities else REFERENCE_PROMPT,
            },
            {"role": "user", "content": question},
        ],
        format=Intent.model_json_schema(),
        options=PLANNING_OPTIONS,
    )
    if message.get("tool_calls"):
        raise InvalidToolPlan
    try:
        decision = Intent.model_validate_json(message.get("content", ""))
        if decision.action == "decline" or (guarded and requires_decline(question)):
            return None
        return lookup_arguments(question, skip_examples=capabilities)
    except ValidationError as error:
        raise InvalidToolPlan from error
