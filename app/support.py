"""Source-aware single-call document workflow shared with the evaluation runner."""

from typing import NotRequired

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from app.answers import Answer
from app.reference_planner import CATEGORY_PROMPT, SUPPORT_PROMPT, classify
from app.source_scope import mask_location_examples, unsupported_location
from app.tool_workflow import (
    ToolAnswer,
    ToolContext,
    ToolState,
    execute,
    route_plan,
    verify,
)


class WorkflowState(ToolState):
    intent: NotRequired[str]
    blocked_location: NotRequired[str]


def build_workflow(*, keep_type: bool, extended: bool = False):
    def plan(state: WorkflowState, runtime: Runtime[ToolContext]) -> dict:
        question = mask_location_examples(
            state["question"],
            keep_type=keep_type,
            contextual_verbs=True,
            extended=extended,
        )
        decline = ToolAnswer(answer=Answer("abstained", None, []))
        if location := unsupported_location(question):
            return {"blocked_location": location, "result": decline}
        category = classify(
            runtime.context.model,
            question,
            prompt=SUPPORT_PROMPT if extended else CATEGORY_PROMPT,
        )
        arguments = category.arguments(question)
        update = {"question": question, "intent": category.intent}
        if arguments is None:
            return update | {"result": decline}
        return update | {"arguments": arguments}

    graph = StateGraph(WorkflowState, context_schema=ToolContext)
    graph.add_node("plan", plan)
    graph.add_node("execute", execute)
    graph.add_node("verify", verify)
    graph.add_edge(START, "plan")
    graph.add_conditional_edges("plan", route_plan)
    graph.add_edge("execute", "verify")
    graph.add_edge("verify", END)
    return graph.compile()


support_graph = build_workflow(keep_type=True, extended=True)
