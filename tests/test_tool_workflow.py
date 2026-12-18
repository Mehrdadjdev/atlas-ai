import json
from unittest.mock import Mock

import httpx
import pytest
from fastapi.testclient import TestClient

from app import tool_workflow
from app.answers import EvidenceDraft
from app.db import get_database_engine
from app.ingestion import TextChunk
from app.main import app
from app.ollama import OllamaEvidenceSelector, get_evidence_selector
from app.retrieval import RerankedHit

QUESTION = "How do I recover the worker?"
SOURCE_ID = "manuals/worker.txt"
QUOTE = "Pause the queue before restarting."
CHUNK = TextChunk(SOURCE_ID, 3, 5, f"Recovery procedure.\n{QUOTE}\nCheck the backlog.")


def tool_call(name, **arguments):
    return {"function": {"name": name, "arguments": arguments}}


@pytest.fixture
def workflow(monkeypatch):
    engine = Mock()
    search = Mock()
    read = Mock()
    monkeypatch.setattr(tool_workflow, "retrieve_reranked", search)
    monkeypatch.setattr(tool_workflow, "load_document_passages", read)
    monkeypatch.setitem(app.dependency_overrides, get_database_engine, lambda: engine)
    return engine, search, read


@pytest.fixture
def post_question(monkeypatch):
    def post(*model_messages):
        requests = []
        messages = iter(model_messages)

        def respond(request):
            requests.append(json.loads(request.content))
            return httpx.Response(200, json={"done": True, "message": next(messages)})

        with httpx.Client(
            transport=httpx.MockTransport(respond), base_url="http://test"
        ) as ollama:
            selector = OllamaEvidenceSelector(ollama, "test-model")
            monkeypatch.setitem(
                app.dependency_overrides, get_evidence_selector, lambda: selector
            )
            with TestClient(app) as client:
                response = client.post("/tools/answer", json={"question": QUESTION})
        assert len(requests) == len(model_messages)
        return response, requests

    return post


@pytest.mark.parametrize("name", ["search_index", "read_indexed_document"])
def test_tools_answer_with_only_returned_passages(workflow, post_question, name):
    engine, search, read = workflow
    search.return_value = [RerankedHit(CHUNK, 0.1, 1, None, 1.0)]
    read.return_value = [CHUNK]
    arguments = (
        {"query": QUESTION} if name == "search_index" else {"source_id": SOURCE_ID}
    )
    response, (plan, evidence) = post_question(
        {"tool_calls": [tool_call(name, **arguments)]},
        {"content": json.dumps({"evidence": [{"passage": 1, "quote": QUOTE}]})},
    )

    assert response.status_code == 200
    assert response.json() == {
        "answer": {
            "status": "answered",
            "answer": f"{QUOTE} [1]",
            "citations": [
                {
                    "number": 1,
                    "quote": QUOTE,
                    "chunk": {
                        "source_id": SOURCE_ID,
                        "start_line": 3,
                        "end_line": 5,
                        "text": CHUNK.text,
                    },
                }
            ],
        },
        "tool": {"name": name, "input": next(iter(arguments.values())), "passages": 1},
    }
    engine.execution_options.assert_called_once_with(postgresql_readonly=True)
    readonly = engine.execution_options.return_value
    if name == "search_index":
        search.assert_called_once_with(readonly, query=QUESTION, limit=4)
        read.assert_not_called()
    else:
        read.assert_called_once_with(readonly, SOURCE_ID, limit=4)
        search.assert_not_called()
    assert [tool["function"]["name"] for tool in plan["tools"]] == [
        "search_index",
        "read_indexed_document",
    ]
    assert plan["messages"][-1] == {"role": "user", "content": QUESTION}
    assert plan["options"] == {**evidence["options"], "num_predict": 1536}
    assert evidence["options"]["num_predict"] == 768
    assert "format" not in plan
    assert "tools" not in evidence
    assert evidence["format"] == EvidenceDraft.model_json_schema()
    assert evidence["messages"][-1]["content"] == (
        f"Question: {json.dumps(QUESTION)}\n\nPassage 1: {json.dumps(CHUNK.text)}"
    )


@pytest.mark.parametrize(
    "calls",
    [
        None,
        [tool_call("run_shell", command="pwd")],
        [tool_call("search_index", query=" ")],
        [tool_call("search_index", query="a" * 401)],
        [tool_call("read_indexed_document", source_id=123)],
        [tool_call("read_indexed_document", source_id=SOURCE_ID, limit=100)],
        [
            tool_call("search_index", query=QUESTION),
            tool_call("read_indexed_document", source_id=SOURCE_ID),
        ],
    ],
)
def test_invalid_proposals_stop_before_database_access(workflow, post_question, calls):
    engine, search, read = workflow
    response, _ = post_question({"tool_calls": calls})

    assert response.status_code == 502
    engine.execution_options.assert_not_called()
    search.assert_not_called()
    read.assert_not_called()


def test_model_can_decline_without_using_a_tool(workflow, post_question):
    engine, _, _ = workflow
    response, _ = post_question({"content": "Unsupported request."})

    assert response.status_code == 200
    assert response.json() == {
        "answer": {"status": "abstained", "answer": None, "citations": []},
        "tool": None,
    }
    engine.execution_options.assert_not_called()


def test_missing_document_skips_evidence_generation(workflow, post_question):
    _, _, read = workflow
    read.return_value = []
    response, _ = post_question(
        {"tool_calls": [tool_call("read_indexed_document", source_id="missing.txt")]}
    )

    assert response.status_code == 200
    assert response.json() == {
        "answer": {"status": "abstained", "answer": None, "citations": []},
        "tool": {
            "name": "read_indexed_document",
            "input": "missing.txt",
            "passages": 0,
        },
    }


def test_evidence_cannot_trigger_another_call_or_leak_into_next_run(
    workflow, post_question
):
    _, search, read = workflow
    read.return_value = [CHUNK]
    response, _ = post_question(
        {"tool_calls": [tool_call("read_indexed_document", source_id=SOURCE_ID)]},
        {
            "content": json.dumps({"evidence": [{"passage": 1, "quote": QUOTE}]}),
            "tool_calls": [tool_call("search_index", query="another document")],
        },
    )
    assert response.json()["answer"]["status"] == "answered"

    declined, _ = post_question({"tool_calls": []})
    assert declined.json() == {
        "answer": {"status": "abstained", "answer": None, "citations": []},
        "tool": None,
    }
    read.assert_called_once()
    search.assert_not_called()


def test_unverified_quote_is_never_returned(workflow, post_question):
    _, _, read = workflow
    read.return_value = [CHUNK]
    response, _ = post_question(
        {"tool_calls": [tool_call("read_indexed_document", source_id=SOURCE_ID)]},
        {"content": '{"evidence":[{"passage":1,"quote":"Delete the queue."}]}'},
    )

    assert response.status_code == 200
    assert response.json()["answer"] == {
        "status": "abstained",
        "answer": None,
        "citations": [],
    }


def test_support_api_blocks_external_access_and_ranks_a_named_read(
    workflow, monkeypatch
):
    _engine, search, read = workflow
    model = Mock()
    model.chat_message.return_value = {"content": '{"intent":"documentation"}'}
    model.select_evidence.return_value = EvidenceDraft(evidence=[])
    monkeypatch.setitem(app.dependency_overrides, get_evidence_selector, lambda: model)
    search.return_value = [RerankedHit(CHUNK, 0.03, 1, None, 1.0)]
    with TestClient(app) as client:
        blocked = client.post(
            "/tools/answer",
            json={"workflow": "support", "question": "Read /tmp/manual.pdf"},
        )
        assert blocked.json()["tool"] is None
        model.chat_message.assert_not_called()
        response = client.post(
            "/tools/answer",
            json={
                "workflow": "support",
                "question": f"According to {SOURCE_ID}, are files like `/local/secret.json` allowed?",
            },
        )
        assert response.status_code == 200
        assert response.json()["tool"]["input"] == SOURCE_ID
        search.assert_called_once()
        assert search.call_args.kwargs["source_id"] == SOURCE_ID
        assert "[example .json file]" in search.call_args.kwargs["query"]
        assert "secret" not in str(model.mock_calls)
        read.assert_not_called()
