import pytest

from evaluation import answers
from evaluation.answers import score_answer, summarize_answers
from evaluation.benchmark import Benchmark

PDF = {
    "source_id": "guide.pdf",
    "page_number": 3,
    "text": "Restart the service.",
}
TEXT = {
    "source_id": "guide.txt",
    "start_line": 4,
    "end_line": 5,
    "text": "Check the status.\nRecord the result.",
}
CORPUS = {"guide.pdf": [PDF], "guide.txt": [TEXT]}
PDF_CITATION = {"number": 1, "quote": "Restart the service.", "chunk": PDF}
TEXT_CITATION = {"number": 2, "quote": "Check the status.", "chunk": TEXT}
ABSTENTION = {"status": "abstained", "answer": None, "citations": []}


def _label(*citations, expected_status="answered"):
    return {
        "id": "test",
        "expected_status": expected_status,
        "expected_citations": [
            {key: value for key, value in citation["chunk"].items() if key != "text"}
            | {"quote": citation["quote"]}
            for citation in citations
        ],
    }


def _answer(*citations):
    return {
        "status": "answered",
        "answer": "\n\n".join(
            f"{citation['quote']} [{citation['number']}]" for citation in citations
        ),
        "citations": list(citations),
    }


def test_complete_answer_credits_both_source_formats():
    response = _answer(PDF_CITATION, TEXT_CITATION)
    result = score_answer(_label(PDF_CITATION, TEXT_CITATION), response, CORPUS)

    assert result["matched_citations"] == 2
    assert result["faithful"] is True
    assert result["passed"] is True


@pytest.mark.parametrize(
    "citation",
    [
        TEXT_CITATION | {"quote": "Record the result.", "number": 1},
        TEXT_CITATION | {"quote": "Check the status", "number": 1},
    ],
)
def test_verbatim_text_from_expected_location_can_still_miss_reference(citation):
    result = score_answer(_label(TEXT_CITATION), _answer(citation), CORPUS)

    assert result["faithful"] is True
    assert result["matched_citations"] == 0
    assert result["passed"] is False


def test_an_echoed_chunk_from_a_nonexistent_page_is_not_grounded():
    false_citation = PDF_CITATION | {"chunk": PDF | {"page_number": 4}}

    result = score_answer(_label(PDF_CITATION), _answer(false_citation), CORPUS)

    assert result["faithful"] is False
    assert result["matched_citations"] == 0


@pytest.mark.parametrize(
    "response",
    [
        _answer(PDF_CITATION)
        | {"answer": "Restart the service. [1]\nAn invented step."},
        _answer(PDF_CITATION | {"number": 2}),
    ],
)
def test_answer_prose_and_citation_numbering_are_checked_separately(response):
    result = score_answer(_label(PDF_CITATION), response, CORPUS)

    assert result["matched_citations"] == 1
    assert result["faithful"] is False
    assert result["passed"] is False


def test_duplicate_citations_do_not_inflate_coverage():
    response = _answer(PDF_CITATION, PDF_CITATION | {"number": 2})

    result = score_answer(_label(PDF_CITATION), response, CORPUS)

    assert result["matched_citations"] == 1
    assert result["passed"] is False


def test_an_abstention_must_have_no_answer_or_citations():
    result = score_answer(
        _label(expected_status="abstained"),
        ABSTENTION | {"answer": "Unexpected content."},
        CORPUS,
    )

    assert result["clean_abstention"] is False
    assert result["passed"] is False


def test_summary_penalizes_a_missed_answer_and_a_false_answer_separately():
    partial_label = _label(PDF_CITATION, TEXT_CITATION)
    missing_label = _label(expected_status="abstained")
    trials = [
        (partial_label, _answer(PDF_CITATION, TEXT_CITATION)),
        (partial_label, _answer(PDF_CITATION)),
        (missing_label, _answer(PDF_CITATION)),
        (missing_label, ABSTENTION),
        (_label(PDF_CITATION), ABSTENTION),
    ]
    rows = [
        score_answer(label, response, CORPUS) | {"latency_ms": index * 10.0}
        for index, (label, response) in enumerate(trials, start=1)
    ]

    summary = summarize_answers(rows)

    assert (
        summary["matched_citations"],
        summary["returned_citations"],
        summary["required_citations"],
    ) == (3, 4, 5)
    assert summary["citation_precision"] == 0.75
    assert summary["citation_recall"] == 0.6
    assert summary["faithfulness"] == 1.0
    assert summary["abstention_accuracy"] == 0.5
    assert summary["passed"] == 2
    assert summary["median_latency_ms"] == 30.0


def test_repeated_runs_preserve_each_outcome_and_aggregate_counts(monkeypatch):
    benchmark = Benchmark(
        None, [_label(PDF_CITATION), _label(expected_status="abstained")], CORPUS, {}
    )
    outcomes = iter(
        [
            (_answer(PDF_CITATION), 100.0),  # Warm-up
            (_answer(PDF_CITATION), 1.0),
            (ABSTENTION, 2.0),
            (ABSTENTION, 3.0),
            (ABSTENTION, 4.0),
        ]
    )
    monkeypatch.setattr(answers, "_request_answer", lambda *_args: next(outcomes))

    report = answers.evaluate_answers(benchmark, repeats=2)

    assert [run["passed"] for run in report["runs"]] == [2, 1]
    assert [case["run"] for case in report["cases"]] == [1, 1, 2, 2]
    assert report["summary"]["passed"] == 3
    assert report["summary"]["questions"] == 4
    assert report["summary"]["citation_recall"] == 0.5
    assert report["summary"]["median_latency_ms"] == 2.5
