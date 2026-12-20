import pytest

from app.answers import EvidenceDraft
from evaluation import answers
from evaluation.benchmark import Benchmark
from evaluation.drafts import RecordingSelector, compare, summarize_drafts

PASSAGES = [
    "Retry the upload after 20 seconds.\nEntries are kept for 400 days.",
    "Run `relay flush --all` to clear the queue.",
]


@pytest.mark.parametrize(
    ("quote", "number", "match"),
    [
        ("Retry the upload after 20 seconds.", 1, "verbatim"),
        ("after 20 seconds. Entries are kept", 1, "whitespace"),
        ("Run `relay flush --all` to clear the queue.", 1, "other-passage"),
        ("retry the upload after 20 seconds", 1, "punctuation"),
        ("Retry the upload after 2:00 seconds.", 1, "digits"),
        ("Entries are kept for 40:00 days.", 1, "digits"),
        ("Retry the download after 20 seconds.", 1, "wording"),
        ("20", 3, "no-passage"),
    ],
)
def test_compare_names_how_a_quote_differs_from_its_passage(quote, number, match):
    assert compare(quote, number, PASSAGES) == match


def test_a_quote_of_digits_alone_is_not_called_a_digit_mismatch():
    assert compare("25", 1, PASSAGES) == "wording"


class FakeSelector:
    model = "fake"

    def __init__(self, evidence):
        self.evidence = evidence
        self.seen = []

    def select_evidence(self, question, passages, sections):
        self.seen.append(sections)
        return EvidenceDraft.model_validate({"evidence": self.evidence})


def test_recorder_returns_the_draft_unchanged_and_keeps_each_quote():
    inner = FakeSelector([{"passage": 1, "quote": "Entries are kept for 40:00 days."}])
    recorder = RecordingSelector(inner)

    draft = recorder.select_evidence("How long?", PASSAGES, ["Logs", "Queues"])

    assert draft.evidence[0].quote == "Entries are kept for 40:00 days."
    assert inner.seen == [["Logs", "Queues"]]
    assert recorder.model == "fake"
    assert recorder.take() == [
        {
            "sections_shown": True,
            "quotes": [
                {
                    "passage": 1,
                    "quote": "Entries are kept for 40:00 days.",
                    "match": "digits",
                }
            ],
        }
    ]
    assert recorder.take() == []


def test_recorder_can_hide_sections_from_the_model():
    inner = FakeSelector([])
    recorder = RecordingSelector(inner, hide_sections=True)

    recorder.select_evidence("How long?", PASSAGES, ["Logs", "Queues"])

    assert inner.seen == [[None, None]]
    assert recorder.take() == [{"sections_shown": False, "quotes": []}]


def _row(case_id, expected, status, *matches):
    return {
        "id": case_id,
        "expected_status": expected,
        "response": {"status": status},
        "drafts": [
            {"quotes": [{"passage": 1, "quote": "q", "match": m} for m in matches]}
        ],
    }


def test_summary_counts_rejections_and_the_answers_they_cost():
    rows = [
        _row("kept", "answered", "answered", "verbatim", "whitespace"),
        _row("lost-number", "answered", "abstained", "verbatim", "digits"),
        _row("lost-wording", "answered", "abstained", "wording"),
        _row("right-refusal", "abstained", "abstained", "wording"),
        _row("empty-draft", "answered", "abstained"),
    ]

    assert summarize_drafts(rows) == {
        "quotes_proposed": 6,
        "quotes_rejected": 3,
        "rejected_by_kind": {"digits": 1, "wording": 2},
        "answers_lost_to_rejected_quote": ["lost-number", "lost-wording"],
        "answers_lost_to_digits": ["lost-number"],
    }


def test_answer_benchmark_attaches_drafts_and_skips_the_warm_up(monkeypatch):
    label = {
        "id": "kept-days",
        "expected_status": "answered",
        "expected_citations": [
            {"source_id": "log.txt", "start_line": 1, "end_line": 2, "quote": "400"}
        ],
    }
    benchmark = Benchmark(None, [label], {"log.txt": []}, {})
    recorder = RecordingSelector(
        FakeSelector([{"passage": 1, "quote": "Entries are kept for 40:00 days."}])
    )
    abstention = {"status": "abstained", "answer": None, "citations": []}

    def request(*_args):
        recorder.select_evidence("How long?", PASSAGES, [None, None])
        return abstention, 1.0

    monkeypatch.setattr(answers, "_request_answer", request)

    report = answers.evaluate_answers(benchmark, recorder=recorder)

    assert len(report["cases"][0]["drafts"]) == 1
    assert report["drafts"]["quotes_proposed"] == 1
    assert report["drafts"]["answers_lost_to_digits"] == ["kept-days"]
