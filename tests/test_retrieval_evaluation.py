import pytest

from evaluation import retrieval

PDF = {"source_id": "guide.pdf", "page_number": 3, "quote": "Restart the service."}
TEXT = {
    "source_id": "guide.txt",
    "start_line": 4,
    "end_line": 5,
    "quote": "Check the status.",
}


def _hit(citation, **changes):
    passage = {key: value for key, value in citation.items() if key != "quote"}
    return {"chunk": passage | {"text": citation["quote"]} | changes}


def test_score_requires_the_source_location_and_excerpt_within_k():
    hits = [
        _hit(PDF, source_id="other.pdf"),
        _hit(PDF, text="A different passage from page 3."),
        _hit(PDF, text="Restart the service. Then read the status."),
        _hit(PDF),
        _hit(TEXT),
    ]

    scores = retrieval.score_ranking(hits, [PDF, TEXT], k=4)

    assert scores == {
        "relevant_ranks": [3],
        "recall_at_k": 0.5,
        "precision_at_k": 0.25,
        "reciprocal_rank_at_k": pytest.approx(1 / 3),
    }


def test_score_handles_empty_results_and_short_rankings():
    empty = retrieval.score_ranking([], [TEXT], k=3)
    short = retrieval.score_ranking([_hit(TEXT)], [TEXT], k=3)

    assert empty == {
        "relevant_ranks": [],
        "recall_at_k": 0.0,
        "precision_at_k": 0.0,
        "reciprocal_rank_at_k": 0.0,
    }
    assert short["precision_at_k"] == pytest.approx(1 / 3)
    assert short["recall_at_k"] == short["reciprocal_rank_at_k"] == 1.0


def test_evaluate_averages_per_question_and_times_only_answerable_cases(monkeypatch):
    cases = [
        {
            "id": "both",
            "question": "Both",
            "expected_status": "answered",
            "expected_citations": [PDF, TEXT],
        },
        {
            "id": "one",
            "question": "One",
            "expected_status": "answered",
            "expected_citations": [TEXT],
        },
        {
            "id": "absent",
            "question": "Absent",
            "expected_status": "abstained",
            "expected_citations": [],
        },
    ]
    calls = []

    def search(_client, route, question, k):
        assert k == 2
        calls.append((route, question))
        if question == "Both":
            return [_hit(PDF)], 10.0
        assert question == "One"
        return [_hit(PDF), _hit(TEXT)], 20.0

    monkeypatch.setattr(retrieval, "_search", search)
    report = retrieval.evaluate_retrieval(None, cases, k=2, repeats=2)

    assert set(report) == {"keyword", "semantic", "hybrid", "reranked"}
    for mode, route in retrieval.SEARCH_ROUTES.items():
        result = report[mode]
        assert result["recall_at_k"] == 0.75
        assert result["precision_at_k"] == 0.5
        assert result["mrr_at_k"] == 0.75
        assert result["median_latency_ms"] == 15.0
        assert result["timed_requests"] == 4
        assert [row["relevant_ranks"] for row in result["cases"]] == [[1], [2]]
        assert [question for path, question in calls if path == route] == [
            "Both",
            "Both",
            "Both",
            "One",
            "One",
        ]
