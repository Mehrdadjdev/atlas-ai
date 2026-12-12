import argparse
import json
from pathlib import Path
from statistics import mean, median
from time import perf_counter

from fastapi.testclient import TestClient

from evaluation.benchmark import DEFAULT_DATASET, seeded_benchmark

SEARCH_ROUTES = {
    "keyword": "/search/keyword",
    "semantic": "/search",
    "hybrid": "/search/hybrid",
    "reranked": "/search/rerank",
}


def score_ranking(hits: list[dict], citations: list[dict], k: int) -> dict:
    """Score the first k hits against the expected evidence for one question."""
    if not citations:
        raise ValueError("Retrieval metrics require at least one expected passage.")

    unmatched = list(citations)
    relevant_ranks = []
    for rank, hit in enumerate(hits[:k], start=1):
        passage = hit["chunk"]
        location = {key: value for key, value in passage.items() if key != "text"}
        for index, citation in enumerate(unmatched):
            expected_location = {
                key: value for key, value in citation.items() if key != "quote"
            }
            if location == expected_location and citation["quote"] in passage["text"]:
                relevant_ranks.append(rank)
                unmatched.pop(index)
                break

    return {
        "relevant_ranks": relevant_ranks,
        "recall_at_k": len(relevant_ranks) / len(citations),
        "precision_at_k": len(relevant_ranks) / k,
        "reciprocal_rank_at_k": 1 / relevant_ranks[0] if relevant_ranks else 0.0,
    }


def _search(
    client: TestClient, route: str, question: str, k: int
) -> tuple[list[dict], float]:
    start = perf_counter()
    response = client.post(route, json={"query": question, "limit": k})
    latency_ms = (perf_counter() - start) * 1000
    response.raise_for_status()
    return response.json(), latency_ms


def evaluate_retrieval(
    client: TestClient, cases: list[dict], *, k: int, repeats: int
) -> dict:
    answerable = [case for case in cases if case["expected_status"] == "answered"]
    if not answerable:
        raise ValueError("The dataset must contain at least one answerable question.")

    results = {}
    for method, route in SEARCH_ROUTES.items():
        _search(client, route, answerable[0]["question"], k)
        measurements = []
        samples = []
        for case in answerable:
            hits, latency_ms = _search(client, route, case["question"], k)
            measurements.append(
                {"id": case["id"], **score_ranking(hits, case["expected_citations"], k)}
            )
            samples.append(latency_ms)
            for _ in range(repeats - 1):
                _, latency_ms = _search(client, route, case["question"], k)
                samples.append(latency_ms)

        results[method] = {
            "recall_at_k": mean(row["recall_at_k"] for row in measurements),
            "precision_at_k": mean(row["precision_at_k"] for row in measurements),
            "mrr_at_k": mean(row["reciprocal_rank_at_k"] for row in measurements),
            "median_latency_ms": round(median(samples), 3),
            "timed_requests": len(samples),
            "cases": measurements,
        }
    return results


def run_benchmark(dataset_path: Path, *, k: int, repeats: int) -> dict:
    with seeded_benchmark(dataset_path) as benchmark:
        return benchmark.metadata | {
            "answerable_questions": sum(
                case["expected_status"] == "answered" for case in benchmark.cases
            ),
            "k": k,
            "repeats": repeats,
            "results": evaluate_retrieval(
                benchmark.client, benchmark.cases, k=k, repeats=repeats
            ),
        }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Measure retrieval on a labeled Atlas dataset."
    )
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--k", type=int, default=3, help="ranking depth (default 3)")
    parser.add_argument(
        "--repeats", type=int, default=3, help="timed queries per case (default 3)"
    )
    args = parser.parse_args()
    if not 1 <= args.k <= 20 or args.repeats < 1:
        parser.error("--k must be from 1 to 20 and --repeats must be positive")
    print(
        json.dumps(
            run_benchmark(args.dataset, k=args.k, repeats=args.repeats), indent=2
        )
    )


if __name__ == "__main__":
    main()
