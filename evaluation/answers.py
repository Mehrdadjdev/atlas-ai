import argparse
import json
from collections.abc import Iterator
from contextlib import closing, contextmanager
from hashlib import sha256
from inspect import isgenerator
from pathlib import Path
from statistics import median
from time import perf_counter

import httpx

from app.answers import ANSWER_PASSAGE_LIMIT
from app.main import app
from app.ollama import (
    GENERATION_OPTIONS,
    SYSTEM_PROMPT,
    UNIT_PROMPT,
    OllamaSettings,
    get_evidence_selector,
)
from evaluation.benchmark import DEFAULT_DATASET, Benchmark, seeded_benchmark
from evaluation.drafts import RecordingSelector, summarize_drafts


def score_answer(case: dict, response: dict, passages: dict[str, list[dict]]) -> dict:
    expected = case["expected_citations"]
    citations = response["citations"]
    matched = set()
    faithful = None
    anchored = []
    for citation in citations:
        chunk = citation["chunk"]
        quote = citation["quote"]
        grounded = bool(quote.strip()) and any(
            chunk == passage and quote in passage["text"]
            for passage in passages.get(chunk["source_id"], [])
        )
        anchored.append(grounded)
        if grounded:
            location = {key: value for key, value in chunk.items() if key != "text"}
            for index, reference in enumerate(expected):
                reference_location = {
                    key: value for key, value in reference.items() if key != "quote"
                }
                if (
                    index not in matched
                    and location == reference_location
                    and reference["quote"] in quote
                ):
                    matched.add(index)
                    break

    if response["status"] == "answered":
        rendered = "\n\n".join(
            f"{citation['quote']} [{citation['number']}]" for citation in citations
        )
        faithful = (
            bool(citations)
            and all(anchored)
            and all(
                citation["number"] == number
                for number, citation in enumerate(citations, start=1)
            )
            and response["answer"] == rendered
        )
    clean_abstention = (
        response["status"] == "abstained"
        and response["answer"] is None
        and not citations
    )
    passed = (
        clean_abstention
        if case["expected_status"] == "abstained"
        else faithful is True and len(matched) == len(expected) == len(citations)
    )
    return {
        "id": case["id"],
        "expected_status": case["expected_status"],
        "expected_citations": len(expected),
        "matched_citations": len(matched),
        "faithful": faithful,
        "clean_abstention": clean_abstention,
        "passed": passed,
        "response": response,
    }


def summarize_answers(rows: list[dict]) -> dict:
    if not rows:
        raise ValueError("The dataset must contain at least one question.")

    expected_abstentions = [
        row for row in rows if row["expected_status"] == "abstained"
    ]
    answered = [row for row in rows if row["response"]["status"] == "answered"]
    required = sum(row["expected_citations"] for row in rows)
    returned = sum(len(row["response"]["citations"]) for row in rows)
    matched = sum(row["matched_citations"] for row in rows)
    faithful = sum(row["faithful"] is True for row in answered)
    correct_abstentions = sum(row["clean_abstention"] for row in expected_abstentions)
    passed = sum(row["passed"] for row in rows)
    return {
        "questions": len(rows),
        "passed": passed,
        "answered": len(answered),
        "matched_citations": matched,
        "returned_citations": returned,
        "required_citations": required,
        "citation_precision": matched / returned if returned else None,
        "citation_recall": matched / required if required else None,
        "faithful_answers": faithful,
        "faithfulness": faithful / len(answered) if answered else None,
        "correct_abstentions": correct_abstentions,
        "expected_abstentions": len(expected_abstentions),
        "abstention_accuracy": (
            correct_abstentions / len(expected_abstentions)
            if expected_abstentions
            else None
        ),
        "median_latency_ms": round(median(row["latency_ms"] for row in rows), 3),
    }


def _request_answer(benchmark: Benchmark, case: dict) -> tuple[dict, float]:
    start = perf_counter()
    response = benchmark.client.post("/answer", json={"question": case["question"]})
    latency_ms = (perf_counter() - start) * 1000
    if response.is_error:
        raise RuntimeError(
            f"{case['id']}: /answer returned {response.status_code}: {response.text}"
        )
    return response.json(), latency_ms


def evaluate_answers(
    benchmark: Benchmark, *, repeats: int = 1, recorder: RecordingSelector | None = None
) -> dict:
    if repeats < 1:
        raise ValueError("Answer benchmark repeats must be positive.")
    warmup = next(
        (case for case in benchmark.cases if case["expected_status"] == "answered"),
        None,
    )
    if warmup is None:
        raise ValueError("The dataset must contain an answerable question for warm-up.")
    _request_answer(benchmark, warmup)
    if recorder:
        recorder.take()

    rows = []
    runs = []
    for run in range(1, repeats + 1):
        trial = []
        for case in benchmark.cases:
            response, latency_ms = _request_answer(benchmark, case)
            scores = score_answer(case, response, benchmark.passages)
            if recorder:
                scores["drafts"] = recorder.take()
            trial.append(scores | {"run": run, "latency_ms": round(latency_ms, 3)})
        runs.append({"run": run, **summarize_answers(trial)})
        rows.extend(trial)
    drafts = {"drafts": summarize_drafts(rows)} if recorder else {}
    return {"summary": summarize_answers(rows), **drafts, "runs": runs, "cases": rows}


def ollama_metadata(settings: OllamaSettings, *, prompt: str | None = None) -> dict:
    with httpx.Client(
        base_url=str(settings.base_url),
        timeout=settings.timeout_seconds,
        trust_env=False,
    ) as client:
        version = client.get("api/version").raise_for_status().json()["version"]
        models = client.get("api/tags").raise_for_status().json()["models"]

    if prompt is None:
        prompt = UNIT_PROMPT if settings.evidence == "units" else SYSTEM_PROMPT
    model = settings.model
    tag = model if ":" in model.rsplit("/", 1)[-1] else f"{model}:latest"
    digest = next((entry["digest"] for entry in models if entry["name"] == tag), None)
    return {
        "version": version,
        "model": model,
        "evidence": settings.evidence,
        "digest": digest,
        "generation_options": GENERATION_OPTIONS,
        "system_prompt_sha256": sha256(prompt.encode()).hexdigest(),
    }


@contextmanager
def recording_selector(*, hide_sections: bool = False) -> Iterator[RecordingSelector]:
    """Wrap the evidence selector that the application is configured to use."""
    provider = app.dependency_overrides.get(
        get_evidence_selector, get_evidence_selector
    )
    provided = provider()
    if isgenerator(provided):
        with closing(provided):
            yield RecordingSelector(next(provided), hide_sections=hide_sections)
    else:
        yield RecordingSelector(provided, hide_sections=hide_sections)


def run_benchmark(
    dataset_path: Path, *, repeats: int = 1, hide_sections: bool = False
) -> dict:
    provider = ollama_metadata(OllamaSettings())
    with (
        seeded_benchmark(dataset_path) as benchmark,
        recording_selector(hide_sections=hide_sections) as recorder,
    ):
        # seeded_benchmark restores the application's own overrides when it exits.
        app.dependency_overrides[get_evidence_selector] = lambda: recorder
        return benchmark.metadata | {
            "answer_passage_limit": ANSWER_PASSAGE_LIMIT,
            "hide_sections": hide_sections,
            "repeats": repeats,
            "ollama": provider,
            **evaluate_answers(benchmark, repeats=repeats, recorder=recorder),
        }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Measure cited answers on a labeled Atlas dataset."
    )
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument(
        "--repeats", type=int, default=1, help="timed runs over the dataset"
    )
    parser.add_argument(
        "--hide-sections",
        action="store_true",
        help="never show section headings to the evidence model",
    )
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    report = run_benchmark(
        args.dataset, repeats=args.repeats, hide_sections=args.hide_sections
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
