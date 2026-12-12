import argparse
import json
import os
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from statistics import mean, median
from time import perf_counter
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.db import DatabaseSettings, create_database_engine, get_database_engine
from app.document_store import HYBRID_CANDIDATE_LIMIT, RRF_RANK_CONSTANT
from app.embeddings import MODEL_ID, MODEL_REVISION
from app.main import app
from app.reranker import RERANKER_ID, RERANKER_REVISION
from app.retrieval import RERANK_CANDIDATE_LIMIT

ROOT = Path(__file__).resolve().parents[1]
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


@contextmanager
def temporary_database() -> Iterator[Engine]:
    settings = DatabaseSettings()
    name = f"atlas_retrieval_eval_{uuid4().hex}"
    admin = create_database_engine(settings).execution_options(
        isolation_level="AUTOCOMMIT"
    )
    engine = create_database_engine(settings.model_copy(update={"db": name}))
    try:
        with admin.connect() as control:
            control.exec_driver_sql(f"CREATE DATABASE {name}")
            try:
                subprocess.run(
                    [sys.executable, "-m", "alembic", "upgrade", "head"],
                    cwd=ROOT,
                    env=os.environ | {"POSTGRES_DB": name},
                    stdout=sys.stderr,
                    check=True,
                )
                yield engine
            finally:
                engine.dispose()
                control.exec_driver_sql(f"DROP DATABASE {name}")
    finally:
        admin.dispose()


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
    dataset_bytes = dataset_path.read_bytes()
    dataset = json.loads(dataset_bytes)
    with temporary_database() as engine:
        with engine.connect() as connection:
            postgres = connection.exec_driver_sql("SHOW server_version").scalar_one()
            pgvector = connection.exec_driver_sql(
                "SELECT extversion FROM pg_extension WHERE extname = 'vector'"
            ).scalar_one()

        # Pin the in-process API to the same disposable database for every request.
        overrides = app.dependency_overrides
        app.dependency_overrides = overrides | {get_database_engine: lambda: engine}
        try:
            with TestClient(app) as client:
                for document in dataset["documents"]:
                    path = ROOT / document["path"]
                    with path.open("rb") as source:
                        response = client.post(
                            "/ingestion/documents",
                            data={"source_id": document["source_id"]},
                            files={"file": (path.name, source)},
                        )
                    response.raise_for_status()
                results = evaluate_retrieval(
                    client, dataset["cases"], k=k, repeats=repeats
                )
        finally:
            app.dependency_overrides = overrides

    return {
        "dataset_version": dataset["version"],
        "dataset_sha256": sha256(dataset_bytes).hexdigest(),
        "documents": [doc["source_id"] for doc in dataset["documents"]],
        "answerable_questions": sum(
            case["expected_status"] == "answered" for case in dataset["cases"]
        ),
        "k": k,
        "repeats": repeats,
        "postgres": postgres,
        "pgvector": pgvector,
        "embedding_model": {"id": MODEL_ID, "revision": MODEL_REVISION},
        "reranker_model": {"id": RERANKER_ID, "revision": RERANKER_REVISION},
        "hybrid_candidates_per_method": HYBRID_CANDIDATE_LIMIT,
        "rrf_rank_constant": RRF_RANK_CONSTANT,
        "rerank_candidates": RERANK_CANDIDATE_LIMIT,
        "results": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Measure retrieval on a labeled Atlas dataset."
    )
    parser.add_argument("--dataset", type=Path, default=ROOT / "evaluation/v1.json")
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
