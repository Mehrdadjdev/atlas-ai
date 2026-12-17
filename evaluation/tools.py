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
from evaluation.reference_planner import (
    CAPABILITY_PROMPT,
    CATEGORY_PROMPT,
    REFERENCE_PROMPT,
    Category,
    Intent,
    classify,
    select_reference,
)
from evaluation.source_scope import mask_location_examples, unsupported_location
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
    "v6": DATASET.with_name("tools-v6.json"),
    "v7": DATASET.with_name("tools-v7.json"),
    "v8": DATASET.with_name("tools-v8.json"),
    "v9": DATASET.with_name("tools-v9.json"),
    "v10": DATASET.with_name("tools-v10.json"),
    "v11": DATASET.with_name("tools-v11.json"),
    "v12": DATASET.with_name("tools-v12.json"),
    "dev": DATASET.with_name("tools-dev.json"),
}


def observe_plan(
    model, question: str, planner=select_tool, *, scoped=False, contextual=False
) -> dict:
    actual = None
    arguments = None
    category = None
    started = perf_counter()
    original = question
    if contextual:
        question = mask_location_examples(question)
    if (scoped or contextual) and (location := unsupported_location(question)):
        return {
            "actual_tool": None,
            "arguments": None,
            "blocked_location": location,
            "completion": {},
            "latency_ms": round((perf_counter() - started) * 1000, 6),
        }
    try:
        result = planner(model, question)
        if isinstance(result, Category):
            category = result.intent
            arguments = result.arguments(question)
        else:
            arguments = result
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
        **({"masked_example": True} if original != question else {}),
        **({"predicted_intent": category} if planner is classify else {}),
        "actual_tool": actual,
        "completion": model.last_completion,
        "latency_ms": round(latency_ms, 3),
        "arguments": arguments.model_dump() if arguments else None,
    }


def evaluate_case(
    model, case: dict, planner=select_tool, *, scoped=False, contextual=False
) -> dict:
    expected = case["expected_tool"]
    plan = observe_plan(
        model, case["question"], planner, scoped=scoped, contextual=contextual
    )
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
    summary = {
        "tool_selection": metric(calls, "tool_correct"),
        "arguments": metric(calls, "arguments_correct"),
        "abstention": metric(declines, "tool_correct"),
        "overall": metric(rows, "passed"),
        "median_latency_ms": median(timings),
        "max_latency_ms": timings[-1],
    }
    # The paired datasets share topic IDs across questions and operations.
    questions = {
        row["id"].removesuffix("-question"): row["passed"]
        for row in calls
        if row.get("id", "").endswith("-question")
    }
    operations = {
        row["id"].removesuffix("-operation"): row["passed"]
        for row in declines
        if row.get("id", "").endswith("-operation")
    }
    if (
        questions
        and questions.keys() == operations.keys()
        and len(questions) * 2 == len(rows)
    ):
        pairs = [
            {"passed": passed and operations[key]} for key, passed in questions.items()
        ]
        summary["pairs"] = metric(pairs, "passed")
    if rows and all(
        "expected_intent" in row and "predicted_intent" in row for row in rows
    ):
        labels = [
            {"correct": row["expected_intent"] == row["predicted_intent"]}
            for row in rows
        ]
        summary["intent"] = metric(labels, "correct")
    return summary


def run_benchmark(
    dataset_path: Path = DATASET,
    *,
    structured: bool = False,
    examples: bool = False,
    intent: bool = False,
    references: bool = False,
    capabilities: bool = False,
    guarded: bool = False,
    categories: bool = False,
    scoped: bool = False,
    contextual: bool = False,
) -> dict:
    data = dataset_path.read_bytes()
    dataset = json.loads(data)
    prompt = PLANNING_PROMPT
    planner = select_tool
    if (
        sum(
            (
                structured,
                examples,
                intent,
                references,
                capabilities,
                guarded,
                categories,
                scoped,
                contextual,
            )
        )
        > 1
    ):
        raise ValueError("Choose only one planner variant")
    variant = "intent" if intent else "examples" if examples else "original"
    schema = None
    if categories or scoped or contextual:
        variant = "contextual" if contextual else "scoped" if scoped else "categories"
        schema = Category.model_json_schema()
        prompt = CATEGORY_PROMPT
        planner = classify
    elif references or capabilities or guarded:
        variant = (
            "guarded" if guarded else "capabilities" if capabilities else "references"
        )
        schema = Intent.model_json_schema()
        prompt = REFERENCE_PROMPT if references else CAPABILITY_PROMPT
        planner = partial(select_reference, capabilities=capabilities, guarded=guarded)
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
        rows = [
            evaluate_case(model, case, planner, scoped=scoped, contextual=contextual)
            for case in dataset["cases"]
        ]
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
    variants.add_argument(
        "--capabilities",
        action="store_true",
        help="distinguish technical questions from operations",
    )
    variants.add_argument(
        "--guarded",
        action="store_true",
        help="check proposed lookups for direct operations and standalone math",
    )
    variants.add_argument(
        "--categories",
        action="store_true",
        help="classify documentation, operations and unrelated tasks",
    )
    variants.add_argument(
        "--scoped",
        action="store_true",
        help="decline explicit local and external sources before classification",
    )
    variants.add_argument(
        "--contextual",
        action="store_true",
        help="mask quoted examples before the source check",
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
                capabilities=args.capabilities,
                guarded=args.guarded,
                categories=args.categories,
                scoped=args.scoped,
                contextual=args.contextual,
            ),
            indent=2,
        )
    )
