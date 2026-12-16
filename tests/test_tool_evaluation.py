import json
from collections import Counter
from unittest.mock import Mock

import httpx
import pytest

from app.ollama import OllamaEvidenceSelector, OllamaResponseError, OllamaTimedOut
from evaluation import tools
from evaluation.tools import DATASET, evaluate_case, summarize


def test_tool_dataset_covers_each_decision_and_labels_arguments():
    cases = json.loads(DATASET.read_bytes())["cases"]
    assert len({case["id"] for case in cases}) == len(cases)
    assert Counter(case["expected_tool"] for case in cases) == {
        "search_index": 6,
        "read_indexed_document": 6,
        None: 6,
    }
    for case in cases:
        question = case["question"]
        assert 0 < len(question.strip()) <= 500
        if case["expected_tool"] == "search_index":
            assert case["required_terms"]
            assert all(
                term.casefold() in question.casefold()
                for term in case["required_terms"]
            )
        elif case["expected_tool"] == "read_indexed_document":
            assert case["source_id"] in question


def proposal(name, **arguments):
    return {"function": {"name": name, "arguments": arguments}}


def score(expected, calls, **labels):
    model = Mock()
    model.chat_message.return_value = {"tool_calls": calls}
    case = {
        "id": "test",
        "question": "What about ATLAS402?",
        "expected_tool": expected,
        **labels,
    }
    return evaluate_case(model, case)


def test_scoring_separates_selection_arguments_and_abstention():
    search = proposal("search_index", query="atlas402 recovery")
    read = proposal("read_indexed_document", source_id="Guide.md")
    rows = [
        score("search_index", [search], required_terms=["ATLAS402"]),
        score("search_index", [search], required_terms=["ATLAS40"]),
        score("read_indexed_document", [read], source_id="Guide.md"),
        score("read_indexed_document", [read], source_id="guide.md"),
        score("read_indexed_document", [search], source_id="Guide.md"),
        score("search_index", [], required_terms=["ATLAS402"]),
        score(None, []),
        score(None, [read]),
    ]
    assert [row["passed"] for row in rows] == [
        True,
        False,
        True,
        False,
        False,
        False,
        True,
        False,
    ]
    summary = summarize(rows)
    assert summary["tool_selection"] == {"correct": 4, "total": 6, "accuracy": 4 / 6}
    assert summary["arguments"] == {"correct": 2, "total": 6, "accuracy": 2 / 6}
    assert summary["abstention"] == {"correct": 1, "total": 2, "accuracy": 0.5}
    assert summary["overall"] == {"correct": 3, "total": 8, "accuracy": 3 / 8}


@pytest.mark.parametrize(
    "calls",
    [
        [proposal("unknown")],
        [proposal("search_index", query=" ")],
        [proposal("search_index", query="test")] * 2,
    ],
)
def test_rejected_plan_does_not_count_as_abstention(calls):
    row = score(None, calls)
    assert row["actual_tool"] == "invalid"
    assert not row["passed"]
    assert summarize([row])["arguments"]["accuracy"] is None


def test_runner_keeps_failed_responses_in_the_denominator(monkeypatch):
    model = Mock()
    model.last_completion = {}
    model.chat_message.side_effect = [
        *[{"tool_calls": []} for _ in range(12)],
        OllamaResponseError(),
        OllamaTimedOut(),
        *[{"tool_calls": []} for _ in range(4)],
    ]

    def selector():
        yield model

    monkeypatch.setattr(tools, "get_evidence_selector", selector)
    monkeypatch.setattr(tools, "ollama_metadata", lambda settings, prompt: {})
    report = tools.run_benchmark()
    assert report["ollama"]["generation_options"]["num_predict"] == 1536
    assert report["cases"][12]["actual_tool"] == "response_error"
    assert report["cases"][13]["actual_tool"] == "timeout"
    assert report["summary"]["abstention"]["correct"] == 4
    assert report["summary"]["overall"] == {
        "correct": 4,
        "total": 18,
        "accuracy": 4 / 18,
    }


def test_truncated_plan_records_usage_and_cannot_pass_as_a_call():
    case = next(
        case
        for case in json.loads(DATASET.read_bytes())["cases"]
        if case["id"] == "snapshot"
    )
    usage = {"done_reason": "length", "prompt_eval_count": 328, "eval_count": 768}
    message = {"tool_calls": [proposal("search_index", query=case["question"])]}
    responses = iter(
        [
            httpx.Response(200, json={"done": True, **usage, "message": message}),
            httpx.Response(500),
        ]
    )
    with httpx.Client(
        transport=httpx.MockTransport(lambda request: next(responses)),
        base_url="http://test",
    ) as client:
        model = OllamaEvidenceSelector(client, "test-model")
        truncated = evaluate_case(model, case)
        failed = evaluate_case(model, case)

    assert truncated["actual_tool"] == "response_error"
    assert truncated["completion"] == usage
    assert not truncated["passed"]
    assert failed["completion"] == {}
