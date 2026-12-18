"""Run a source-aware experimental planner through Atlas's document and citation nodes."""

import argparse
import json
from contextlib import closing
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from time import perf_counter
from typing import NotRequired

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from app.answers import ANSWER_PASSAGE_LIMIT, Answer
from app.ollama import OllamaSettings, get_evidence_selector
from app.tool_workflow import (
    PLANNING_OPTIONS,
    ToolAnswer,
    ToolContext,
    ToolState,
    execute,
    route_plan,
    verify,
)
from evaluation.answers import ollama_metadata, score_answer
from evaluation.benchmark import ROOT, seeded_benchmark
from evaluation.masking import summarize
from evaluation.reference_planner import CATEGORY_PROMPT, classify
from evaluation.retrieval import score_ranking
from evaluation.source_scope import mask_location_examples, unsupported_location

DATASET = Path(__file__).with_name("v5.json")


DATASETS = {"v5": DATASET, "v6": DATASET.with_name("v6.json")}


class WorkflowState(ToolState):
    intent: NotRequired[str]
    blocked_location: NotRequired[str]


def build_workflow(*, keep_type: bool):
    def plan(state: WorkflowState, runtime: Runtime[ToolContext]) -> dict:
        question = mask_location_examples(
            state["question"], keep_type=keep_type, contextual_verbs=True
        )
        decline = ToolAnswer(answer=Answer("abstained", None, []))
        if location := unsupported_location(question):
            return {"blocked_location": location, "result": decline}
        category = classify(runtime.context.model, question)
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


def evaluate(graph, context, case, corpus):
    start = perf_counter()
    state = graph.invoke({"question": case["question"]}, context=context)
    latency = (perf_counter() - start) * 1000
    result = state["result"]
    tool = result.tool
    actual = tool.name if tool else None
    route_ok = actual == case["expected_tool"]
    if tool:
        route_ok &= tool.input == case.get("source_id", state["question"])
    chunks = [asdict(chunk) for chunk in state.get("passages", [])]
    refs = case["expected_citations"]
    ranking = (
        score_ranking([{"chunk": c} for c in chunks], refs, ANSWER_PASSAGE_LIMIT)
        if refs
        else None
    )
    scores = score_answer(case, asdict(result.answer), corpus)
    return scores | {
        **({"group": case["group"]} if "group" in case else {}),
        "question": state["question"],
        "expected_tool": case["expected_tool"],
        "actual_tool": actual,
        "tool_input": tool.input if tool else None,
        "intent": state.get("intent"),
        "blocked_location": state.get("blocked_location"),
        "route_correct": route_ok,
        "answer_correct": scores["passed"],
        "passed": route_ok and scores["passed"],
        "retrieved": chunks,
        "ranking": ranking,
        "latency_ms": round(latency, 3),
    }


def run_benchmark(
    output: Path, version: str = "v5", *, compare_reads: bool = False
) -> None:
    output.mkdir(parents=True, exist_ok=True)
    dataset = DATASETS[version]
    data = json.loads(dataset.read_bytes())
    metadata = {
        "ollama": ollama_metadata(OllamaSettings()),
        "planner_prompt_sha256": sha256(CATEGORY_PROMPT.encode()).hexdigest(),
        "planner_options": PLANNING_OPTIONS,
        "answer_passage_limit": ANSWER_PASSAGE_LIMIT,
        "corpus_sha256": {
            d["source_id"]: sha256((ROOT / d["path"]).read_bytes()).hexdigest()
            for d in data["documents"]
        },
    }
    with (
        seeded_benchmark(dataset) as benchmark,
        closing(get_evidence_selector()) as selectors,
    ):
        model = next(selectors)
        variants = ("typed", "ranked") if compare_reads else ("masked", "typed")
        for variant in variants:
            context = ToolContext(
                benchmark.engine, model, rank_reads=variant == "ranked"
            )
            graph = build_workflow(keep_type=variant != "masked")
            graph.invoke(
                {
                    "question": "How long are unsuccessful jobs retained?"
                    if version == "v5"
                    else "Which zone hosts the Amber relay?"
                },
                context=context,
            )
            rows = [
                evaluate(graph, context, case, benchmark.passages)
                for case in benchmark.cases
            ]
            summary = summarize(rows) | {
                "correct_routes": sum(r["route_correct"] for r in rows)
            }
            report = (
                benchmark.metadata
                | metadata
                | {"variant": variant, "summary": summary, "cases": rows}
            )
            (output / f"answers-{version}-{variant}.json").write_text(
                json.dumps(report, indent=2) + "\n"
            )
            print(variant, summary, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--version", choices=DATASETS, default="v5")
    parser.add_argument(
        "--compare-reads",
        action="store_true",
        help="compare document order with ranking inside the named source",
    )
    args = parser.parse_args()
    run_benchmark(args.output, args.version, compare_reads=args.compare_reads)
