from dataclasses import dataclass
from typing import Annotated, Literal, NotRequired, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError
from sqlalchemy import Engine

from app.answers import ANSWER_PASSAGE_LIMIT, Answer, answer_from_passages
from app.document_store import load_document_passages
from app.ingestion import PdfChunk, TextChunk
from app.ollama import GENERATION_OPTIONS, OllamaEvidenceSelector
from app.retrieval import retrieve_reranked

PLANNING_OPTIONS = {**GENERATION_OPTIONS, "num_predict": 1536}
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

    def validated_arguments(self) -> SearchArguments | ReadArguments:
        if self.name == "search_index":
            return SearchArguments.model_validate(self.arguments)
        return ReadArguments.model_validate(self.arguments)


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


@dataclass(frozen=True)
class ToolContext:
    engine: Engine
    model: OllamaEvidenceSelector
    rank_reads: bool = False


class ToolState(TypedDict):
    question: str
    arguments: NotRequired[SearchArguments | ReadArguments]
    passages: NotRequired[list[TextChunk | PdfChunk]]
    sections: NotRequired[list[str | None]]
    trace: NotRequired[ToolTrace]
    result: NotRequired[ToolAnswer]


def select_tool(
    model: OllamaEvidenceSelector, question: str
) -> SearchArguments | ReadArguments | None:
    proposal = model.chat_message(
        messages=[
            {"role": "system", "content": PLANNING_PROMPT},
            {"role": "user", "content": question},
        ],
        tools=TOOLS,
        options=PLANNING_OPTIONS,
    )
    calls = proposal.get("tool_calls", [])
    if not isinstance(calls, list) or len(calls) > 1:
        raise InvalidToolPlan
    if not calls:
        return None

    try:
        call = ToolCall.model_validate(calls[0]).function
        return call.validated_arguments()
    except ValidationError as error:
        raise InvalidToolPlan from error


def plan(state: ToolState, runtime: Runtime[ToolContext]) -> dict:
    arguments = select_tool(runtime.context.model, state["question"])
    if arguments is None:
        return {"result": ToolAnswer(answer=Answer("abstained", None, []))}
    return {"arguments": arguments}


def route_plan(state: ToolState) -> Literal["execute", "__end__"]:
    return "execute" if "arguments" in state else END


def run_document_tool(
    engine: Engine,
    arguments: SearchArguments | ReadArguments,
    *,
    read_query: str | None = None,
) -> tuple[list[TextChunk | PdfChunk], list[str | None], ToolTrace]:
    """Return the passages a tool found, the section of each and a trace of the call."""
    read_only = engine.execution_options(postgresql_readonly=True)
    hits = None
    if isinstance(arguments, SearchArguments):
        name = "search_index"
        tool_input = arguments.query
        hits = retrieve_reranked(
            read_only, query=tool_input, limit=ANSWER_PASSAGE_LIMIT
        )
    else:
        name = "read_indexed_document"
        tool_input = arguments.source_id
        if read_query is not None:
            hits = retrieve_reranked(
                read_only,
                query=read_query,
                source_id=tool_input,
                limit=ANSWER_PASSAGE_LIMIT,
            )

    if hits is None:
        passages = load_document_passages(
            read_only, tool_input, limit=ANSWER_PASSAGE_LIMIT
        )
        sections: list[str | None] = [None] * len(passages)
    else:
        passages = [hit.chunk for hit in hits]
        sections = [hit.section for hit in hits]

    trace = ToolTrace(name=name, input=tool_input, passages=len(passages))
    return passages, sections, trace


def execute(state: ToolState, runtime: Runtime[ToolContext]) -> dict:
    passages, sections, trace = run_document_tool(
        runtime.context.engine,
        state["arguments"],
        read_query=state["question"] if runtime.context.rank_reads else None,
    )
    return {"passages": passages, "sections": sections, "trace": trace}


def verify(state: ToolState, runtime: Runtime[ToolContext]) -> dict:
    answer = answer_from_passages(
        runtime.context.model,
        question=state["question"],
        passages=state["passages"],
        sections=state.get("sections"),
    )
    return {"result": ToolAnswer(answer=answer, tool=state["trace"])}


def build_tool_graph():
    graph = StateGraph(ToolState, context_schema=ToolContext)
    graph.add_node("plan", plan)
    graph.add_node("execute", execute)
    graph.add_node("verify", verify)
    graph.add_edge(START, "plan")
    graph.add_conditional_edges("plan", route_plan)
    graph.add_edge("execute", "verify")
    graph.add_edge("verify", END)
    return graph.compile()


tool_graph = build_tool_graph()


def answer_with_tool(
    engine: Engine, model: OllamaEvidenceSelector, question: str
) -> ToolAnswer:
    state = tool_graph.invoke(
        {"question": question}, context=ToolContext(engine, model)
    )
    return state["result"]
