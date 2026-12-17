"""Compare the user's question and the planner's search query on the same corpus."""

import json
from contextlib import closing
from pathlib import Path
from statistics import mean

from app.answers import ANSWER_PASSAGE_LIMIT
from app.ollama import OllamaSettings, get_evidence_selector
from app.tool_workflow import PLANNING_OPTIONS, PLANNING_PROMPT
from evaluation.answers import ollama_metadata
from evaluation.benchmark import seeded_benchmark
from evaluation.retrieval import score_ranking
from evaluation.tools import observe_plan

DATASET = Path(__file__).with_name("v3.json")


def rank(client, query, citations):
    hits = []
    if query is not None:
        response = client.post(
            "/search/rerank", json={"query": query, "limit": ANSWER_PASSAGE_LIMIT}
        )
        response.raise_for_status()
        hits = response.json()
    return {
        "query": query,
        "lines": [hit["chunk"]["start_line"] for hit in hits],
        **score_ranking(hits, citations, ANSWER_PASSAGE_LIMIT),
    }


def run_benchmark() -> dict:
    provider = ollama_metadata(OllamaSettings(), prompt=PLANNING_PROMPT)
    provider["generation_options"] = PLANNING_OPTIONS
    rows = []
    with (
        seeded_benchmark(DATASET) as benchmark,
        closing(get_evidence_selector()) as selectors,
    ):
        model = next(selectors)
        for case in benchmark.cases:
            if case["expected_status"] != "answered":
                continue
            question = case["question"]
            plan = observe_plan(model, question)
            query = (
                plan["arguments"]["query"]
                if plan["actual_tool"] == "search_index"
                else None
            )
            expected = case["expected_citations"]
            rows.append(
                {
                    "id": case["id"],
                    "original": rank(benchmark.client, question, expected),
                    "actual_tool": plan["actual_tool"],
                    "completion": plan["completion"],
                    "planned": rank(benchmark.client, query, expected),
                }
            )
    summary = {
        variant: {
            metric: mean(row[variant][metric] for row in rows)
            for metric in ("recall_at_k", "reciprocal_rank_at_k")
        }
        for variant in ("original", "planned")
    }
    return {
        **benchmark.metadata,
        "ollama": provider,
        "k": ANSWER_PASSAGE_LIMIT,
        "summary": summary,
        "cases": rows,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark(), indent=2))
