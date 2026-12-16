from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError
from sqlalchemy import Engine

from app.answers import ANSWER_PASSAGE_LIMIT, Answer, answer_from_passages
from app.document_store import load_document_passages
from app.ollama import OllamaEvidenceSelector
from app.retrieval import retrieve_reranked

PLANNING_PROMPT = (
    "Choose at most one read-only tool for the user's request about indexed support documents. "
    "Call read_indexed_document when the user explicitly gives the full source ID, including "
    "the extension and any prefix. Copy that ID verbatim. Otherwise call search_index for "
    "a question about the documents. Preserve product names and error codes in the search query. "
    "For unrelated requests or requests to execute commands, modify data, access unindexed files, "
    "or use an external service, return no tool calls. Do not write a final answer."
)


class SearchArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    query: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)
    ]


class ReadArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    source_id: Annotated[str, StringConstraints(min_length=1, max_length=512)]


class ToolFunction(BaseModel):
    name: Literal["search_index", "read_indexed_document"]
    arguments: dict


class ToolCall(BaseModel):
    function: ToolFunction


class ToolTrace(BaseModel):
    name: Literal["search_index", "read_indexed_document"]
    input: str
    passages: int


class ToolAnswer(BaseModel):
    answer: Answer
    tool: ToolTrace | None = None


class InvalidToolPlan(RuntimeError):
    """The model proposed an unsupported action or invalid arguments."""


TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "search_index",
            "description": "Search indexed support passages with a short topic or question.",
            "parameters": SearchArguments.model_json_schema(),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_indexed_document",
            "description": "Read passages from one indexed document by its exact source ID.",
            "parameters": ReadArguments.model_json_schema(),
        },
    },
]


def answer_with_tool(
    engine: Engine, model: OllamaEvidenceSelector, question: str
) -> ToolAnswer:
    proposal = model.chat_message(
        messages=[
            {"role": "system", "content": PLANNING_PROMPT},
            {"role": "user", "content": question},
        ],
        tools=TOOLS,
    )
    calls = proposal.get("tool_calls", [])
    if not isinstance(calls, list) or len(calls) > 1:
        raise InvalidToolPlan
    if not calls:
        return ToolAnswer(answer=Answer("abstained", None, []))

    try:
        call = ToolCall.model_validate(calls[0]).function
        arguments = (
            SearchArguments.model_validate(call.arguments)
            if call.name == "search_index"
            else ReadArguments.model_validate(call.arguments)
        )
    except ValidationError as error:
        raise InvalidToolPlan from error

    read_only = engine.execution_options(postgresql_readonly=True)
    if isinstance(arguments, SearchArguments):
        tool_input = arguments.query
        passages = [
            hit.chunk
            for hit in retrieve_reranked(
                read_only, query=tool_input, limit=ANSWER_PASSAGE_LIMIT
            )
        ]
    else:
        tool_input = arguments.source_id
        passages = load_document_passages(
            read_only, tool_input, limit=ANSWER_PASSAGE_LIMIT
        )

    return ToolAnswer(
        answer=answer_from_passages(model, question=question, passages=passages),
        tool=ToolTrace(name=call.name, input=tool_input, passages=len(passages)),
    )
