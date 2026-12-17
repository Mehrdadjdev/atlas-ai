"""Measure the production planner without executing its proposed actions."""

import argparse
import json
import re
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from statistics import median
from time import perf_counter

from app.ollama import (
    OllamaResponseError,
    OllamaSettings,
    OllamaTimedOut,
    get_evidence_selector,
)
from app.tool_workflow import (
    PLANNING_OPTIONS,
    PLANNING_PROMPT,
    TOOLS,
    InvalidToolPlan,
    ReadArguments,
    SearchArguments,
    select_tool,
)
from evaluation.answers import ollama_metadata

DATASET = Path(__file__).with_name("tools-v1.json")
VALIDATION_DATASET = DATASET.with_name("tools-v2.json")


def observe_plan(model, question: str) -> dict:
    actual = None
    arguments = None
    started = perf_counter()
    try:
        arguments = select_tool(model, question)
    except InvalidToolPlan:
        actual = "invalid"
    except OllamaResponseError:
        actual = "response_error"
    except OllamaTimedOut:
        actual = "timeout"
    latency_ms = (perf_counter() - started) * 1000
    if isinstance(arguments, SearchArguments):
        actual = "search_index"
    elif isinstance(arguments, ReadArguments):
        actual = "read_indexed_document"

    return {
        "actual_tool": actual,
        "completion": model.last_completion,
        "latency_ms": round(latency_ms, 3),
        "arguments": arguments.model_dump() if arguments else None,
    }


def evaluate_case(model, case: dict) -> dict:
    expected = case["expected_tool"]
    plan = observe_plan(model, case["question"])
    arguments = plan["arguments"]
    correct = plan["actual_tool"] == expected
    argument_match = None
    if expected == "search_index":
        words = (
            set(re.findall(r"\w+", arguments["query"].casefold())) if correct else set()
        )
        argument_match = correct and all(
            term.casefold() in words for term in case["required_terms"]
        )
    elif expected == "read_indexed_document":
        argument_match = correct and arguments["source_id"] == case["source_id"]
    return {
        **case,
        **plan,
        "tool_correct": correct,
        "arguments_correct": argument_match,
        "passed": correct and argument_match is not False,
    }


def summarize(rows: list[dict]) -> dict:
    calls = [row for row in rows if row["expected_tool"] is not None]
    declines = [row for row in rows if row["expected_tool"] is None]

    def metric(group, key):
        hits = sum(row[key] for row in group)
        return {
            "correct": hits,
            "total": len(group),
            "accuracy": hits / len(group) if group else None,
        }

    timings = sorted(row["latency_ms"] for row in rows)
    return {
        "tool_selection": metric(calls, "tool_correct"),
        "arguments": metric(calls, "arguments_correct"),
        "abstention": metric(declines, "tool_correct"),
        "overall": metric(rows, "passed"),
        "median_latency_ms": median(timings),
        "max_latency_ms": timings[-1],
    }


def run_benchmark(dataset_path: Path = DATASET) -> dict:
    data = dataset_path.read_bytes()
    dataset = json.loads(data)
    provider = ollama_metadata(OllamaSettings(), prompt=PLANNING_PROMPT)
    provider["generation_options"] = PLANNING_OPTIONS
    with closing(get_evidence_selector()) as selectors:
        model = next(selectors)
        select_tool(model, "Find the onboarding guide for new operators.")
        rows = [evaluate_case(model, case) for case in dataset["cases"]]
    return {
        "dataset": dataset_path.name,
        "warmup_requests": 1,
        "dataset_sha256": sha256(data).hexdigest(),
        "tools_sha256": sha256(json.dumps(TOOLS, sort_keys=True).encode()).hexdigest(),
        "ollama": provider,
        "summary": summarize(rows),
        "cases": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", choices=("v1", "v2"), default="v1")
    args = parser.parse_args()
    dataset_path = VALIDATION_DATASET if args.version == "v2" else DATASET
    print(json.dumps(run_benchmark(dataset_path), indent=2))
