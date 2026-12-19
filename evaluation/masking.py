"""Measure how masking changes retrieval and verified answers on synthetic questions."""

import argparse
import json
from contextlib import closing
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from statistics import mean
from time import perf_counter

from app.answers import ANSWER_PASSAGE_LIMIT, answer_from_passages
from app.ingestion import TextChunk
from app.ollama import OllamaSettings, get_evidence_selector
from app.source_scope import mask_location_examples, unsupported_location
from evaluation.answers import ollama_metadata, score_answer, summarize_answers
from evaluation.benchmark import ROOT, seeded_benchmark
from evaluation.retrieval import score_ranking

DATASET = Path(__file__).with_name("v4.json")
VARIANTS = ("original", "masked", "typed")


def question_for(question: str, variant: str) -> str:
    if variant == "original":
        return question
    if variant not in VARIANTS:
        raise ValueError(f"Unknown variant: {variant}")
    masked = mask_location_examples(question, keep_type=variant == "typed")
    if question == masked or unsupported_location(masked):
        raise ValueError("Expected the example location to be fully masked")
    return masked


def evaluate(benchmark, selector, case, variant):
    start = perf_counter()
    question = question_for(case["question"], variant)
    response = benchmark.client.post(
        "/search/rerank", json={"query": question, "limit": ANSWER_PASSAGE_LIMIT}
    )
    response.raise_for_status()
    hits = response.json()
    passages = [TextChunk(**hit["chunk"]) for hit in hits]
    answer = answer_from_passages(
        selector,
        question=question,
        passages=passages,
        sections=[hit.get("section") for hit in hits],
    )
    latency = (perf_counter() - start) * 1000
    references = case["expected_citations"]
    ranking = (
        score_ranking(hits, references, ANSWER_PASSAGE_LIMIT) if references else None
    )
    return score_answer(case, asdict(answer), benchmark.passages) | {
        "group": case["group"],
        "question": question,
        "ranking": ranking,
        "retrieved": [hit["chunk"] for hit in hits],
        "latency_ms": round(latency, 3),
    }


def summarize(rows):
    rankings = [row["ranking"] for row in rows if row["ranking"] is not None]
    return summarize_answers(rows) | {
        key: mean(rank[key] for rank in rankings)
        for key in ("recall_at_k", "precision_at_k", "reciprocal_rank_at_k")
    }


def run_benchmark(output: Path) -> None:
    dataset = json.loads(DATASET.read_bytes())
    hashes = {
        doc["source_id"]: sha256((ROOT / doc["path"]).read_bytes()).hexdigest()
        for doc in dataset["documents"]
    }
    provider = ollama_metadata(OllamaSettings())
    output.mkdir(parents=True, exist_ok=True)
    with (
        seeded_benchmark(DATASET) as benchmark,
        closing(get_evidence_selector()) as selectors,
    ):
        selector = next(selectors)
        evaluate(benchmark, selector, benchmark.cases[0], "original")
        for variant in VARIANTS:
            rows = [
                evaluate(benchmark, selector, case, variant) for case in benchmark.cases
            ]
            report = benchmark.metadata | {
                "corpus_sha256": hashes,
                "ollama": provider,
                "variant": variant,
                "answer_passage_limit": ANSWER_PASSAGE_LIMIT,
                "summary": summarize(rows),
                "cases": rows,
            }
            path = output / f"answers-v4-{variant}.json"
            path.write_text(json.dumps(report, indent=2) + "\n")
            print(variant, report["summary"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    run_benchmark(parser.parse_args().output)
