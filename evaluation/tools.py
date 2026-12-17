"""Measure the production planner without executing its proposed actions."""

import argparse
import json
import re
from contextlib import closing
from functools import partial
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
from evaluation.reference_planner import REFERENCE_PROMPT, Intent, select_reference
from evaluation.structured_planner import (
    EXAMPLE_PROMPT,
    INTENT_PROMPT,
    PROMPT,
    Decision,
    select_structured,
)

DATASET = Path(__file__).with_name("tools-v1.json")
VALIDATION_DATASET = DATASET.with_name("tools-v2.json")
DATASETS = {
    "v1": DATASET,
    "v2": VALIDATION_DATASET,
    "v3": DATASET.with_name("tools-v3.json"),
    "v4": DATASET.with_name("tools-v4.json"),
    "v5": DATASET.with_name("tools-v5.json"),
    "dev": DATASET.with_name("tools-dev.json"),
}


def observe_plan(model, question: str, planner=select_tool) -> dict:
    actual = None
    arguments = None
    started = perf_counter()
    try:
        arguments = planner(model, question)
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


def evaluate_case(model, case: dict, planner=select_tool) -> dict:
    expected = case["expected_tool"]
    plan = observe_plan(model, case["question"], planner)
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


def run_benchmark(
    dataset_path: Path = DATASET,
    *,
    structured: bool = False,
    examples: bool = False,
    intent: bool = False,
    references: bool = False,
) -> dict:
    data = dataset_path.read_bytes()
    dataset = json.loads(data)
    prompt = PLANNING_PROMPT
    planner = select_tool
    if sum((structured, examples, intent, references)) > 1:
        raise ValueError("Choose only one planner variant")
    variant = "intent" if intent else "examples" if examples else "original"
    schema = None
    if references:
        variant = "references"
        schema = Intent.model_json_schema()
        prompt = REFERENCE_PROMPT
        planner = select_reference
    elif structured or examples or intent:
        schema = Decision.model_json_schema()
        prompt = {
            "intent": INTENT_PROMPT,
            "examples": EXAMPLE_PROMPT,
            "original": PROMPT,
        }[variant]
        planner = partial(select_structured, prompt=prompt)
    provider = ollama_metadata(OllamaSettings(), prompt=prompt)
    provider["generation_options"] = PLANNING_OPTIONS
    with closing(get_evidence_selector()) as selectors:
        model = next(selectors)
        planner(model, "Find the onboarding guide for new operators.")
        rows = [evaluate_case(model, case, planner) for case in dataset["cases"]]
    return {
        "dataset": dataset_path.name,
        "planner": "structured" if schema else "native",
        "prompt_variant": variant,
        "warmup_requests": 1,
        "dataset_sha256": sha256(data).hexdigest(),
        "tools_sha256": sha256(json.dumps(TOOLS, sort_keys=True).encode()).hexdigest(),
        "decision_schema": schema,
        "ollama": provider,
        "summary": summarize(rows),
        "cases": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", choices=DATASETS, default="v1")
    variants = parser.add_mutually_exclusive_group()
    variants.add_argument(
        "--structured",
        action="store_true",
        help="evaluate the experimental JSON router",
    )
    variants.add_argument(
        "--examples",
        action="store_true",
        help="evaluate the JSON router with worked examples",
    )
    variants.add_argument(
        "--intent", action="store_true", help="evaluate intent-first routing"
    )
    variants.add_argument(
        "--references",
        action="store_true",
        help="classify intent and extract filenames in Python",
    )
    args = parser.parse_args()
    print(
        json.dumps(
            run_benchmark(
                DATASETS[args.version],
                structured=args.structured,
                examples=args.examples,
                intent=args.intent,
                references=args.references,
            ),
            indent=2,
        )
    )
