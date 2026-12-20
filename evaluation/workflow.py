"""Run a source-aware experimental planner through Atlas's document and citation nodes."""

import argparse
import json
from contextlib import closing
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from time import perf_counter

from app.answers import ANSWER_PASSAGE_LIMIT
from app.ollama import OllamaSettings, get_evidence_selector
from app.reference_planner import CATEGORY_PROMPT, SUPPORT_PROMPT
from app.support import build_workflow
from app.tool_workflow import (
    PLANNING_OPTIONS,
    ToolContext,
)
from evaluation.answers import ollama_metadata, score_answer
from evaluation.benchmark import ROOT, seeded_benchmark
from evaluation.drafts import RecordingSelector, summarize_drafts
from evaluation.masking import summarize
from evaluation.retrieval import score_ranking

DATASET = Path(__file__).with_name("v5.json")


DATASETS = {
    "v5": DATASET,
    "v6": DATASET.with_name("v6.json"),
    "v7": DATASET.with_name("v7.json"),
    # Holdout for Phase 7. It has been run, so it is a development set now.
    "v8": DATASET.with_name("v8.json"),
    # Holdout for Phase 8, written by a separate author. It ran once at the commit that
    # sealed it and once at the final commit, so it is a development set now.
    "v9": DATASET.with_name("v9.json"),
}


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
        "drafts": context.model.take(),
        "latency_ms": round(latency, 3),
    }


def run_benchmark(
    output: Path,
    version: str = "v5",
    *,
    compare_reads: bool = False,
    extended: bool = False,
    hide_sections: bool = False,
) -> None:
    output.mkdir(parents=True, exist_ok=True)
    dataset = DATASETS[version]
    data = json.loads(dataset.read_bytes())
    metadata = {
        "ollama": ollama_metadata(OllamaSettings()),
        "planner_prompt_sha256": sha256(
            (SUPPORT_PROMPT if extended else CATEGORY_PROMPT).encode()
        ).hexdigest(),
        "planner_options": PLANNING_OPTIONS,
        "answer_passage_limit": ANSWER_PASSAGE_LIMIT,
        "hide_sections": hide_sections,
        "corpus_sha256": {
            d["source_id"]: sha256((ROOT / d["path"]).read_bytes()).hexdigest()
            for d in data["documents"]
        },
    }
    with (
        seeded_benchmark(dataset) as benchmark,
        closing(get_evidence_selector()) as selectors,
    ):
        model = RecordingSelector(next(selectors), hide_sections=hide_sections)
        variants = ("typed", "ranked") if compare_reads else ("masked", "typed")
        if extended:
            variants = ("extended",)
        for variant in variants:
            context = ToolContext(
                benchmark.engine, model, rank_reads=variant in {"ranked", "extended"}
            )
            graph = build_workflow(keep_type=variant != "masked", extended=extended)
            graph.invoke(
                {
                    "question": "How long are unsuccessful jobs retained?"
                    if version == "v5"
                    else "Which zone hosts the Amber relay?"
                },
                context=context,
            )
            model.take()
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
                | {
                    "variant": variant,
                    "summary": summary,
                    "drafts": summarize_drafts(rows),
                    "cases": rows,
                }
            )
            (output / f"answers-{version}-{variant}.json").write_text(
                json.dumps(report, indent=2) + "\n"
            )
            print(variant, summary, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--version", choices=DATASETS, default="v5")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--extended", action="store_true", help="evaluate the expanded support workflow"
    )
    modes.add_argument(
        "--compare-reads",
        action="store_true",
        help="compare document order with ranking inside the named source",
    )
    parser.add_argument(
        "--hide-sections",
        action="store_true",
        help="never show section headings to the evidence model",
    )
    args = parser.parse_args()
    run_benchmark(
        args.output,
        args.version,
        compare_reads=args.compare_reads,
        extended=args.extended,
        hide_sections=args.hide_sections,
    )
