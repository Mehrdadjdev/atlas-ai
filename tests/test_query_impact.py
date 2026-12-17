from contextlib import nullcontext
from unittest.mock import Mock

import pytest

from app.ollama import OllamaResponseError
from evaluation import query_impact


@pytest.mark.parametrize("failed", [False, True])
def test_query_impact_compares_both_queries_against_the_same_passage(
    monkeypatch, failed
):
    expected = {"source_id": "test.txt", "start_line": 1, "end_line": 1}
    question = "Which component reported the error?"
    benchmark = Mock(
        metadata={},
        cases=[
            {
                "id": "test",
                "expected_status": "answered",
                "question": question,
                "expected_citations": [{**expected, "quote": "Relay"}],
            },
            {"id": "unknown", "expected_status": "abstained"},
        ],
    )
    hit = {"chunk": {**expected, "text": "Relay"}}
    benchmark.client.post.side_effect = [
        Mock(**{"json.return_value": [hit]}),
        Mock(**{"json.return_value": []}),
    ]

    def selector():
        model = Mock(last_completion={})
        if failed:
            model.chat_message.side_effect = OllamaResponseError()
        else:
            model.chat_message.return_value = {
                "tool_calls": [
                    {
                        "function": {
                            "name": "search_index",
                            "arguments": {"query": "error"},
                        }
                    }
                ]
            }
        yield model

    monkeypatch.setattr(
        query_impact, "seeded_benchmark", lambda path: nullcontext(benchmark)
    )
    monkeypatch.setattr(query_impact, "get_evidence_selector", selector)
    monkeypatch.setattr(query_impact, "ollama_metadata", lambda settings, prompt: {})

    report = query_impact.run_benchmark()
    requests = [{"query": question, "limit": 4}]
    if not failed:
        requests.append({"query": "error", "limit": 4})
    assert [
        call.kwargs["json"] for call in benchmark.client.post.call_args_list
    ] == requests
    assert report["summary"]["original"]["recall_at_k"] == 1
    assert report["summary"]["planned"]["recall_at_k"] == 0
    assert report["cases"][0]["original"]["lines"] == [1]
