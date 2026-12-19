import json

import httpx
import pytest

from app.answers import EvidenceDraft
from app.ollama import OllamaEvidenceSelector, OllamaResponseError, OllamaUnavailable


def test_ollama_requests_and_validates_numbered_evidence():
    selection = {"evidence": [{"passage": 1, "quote": "Check the queue."}]}
    question = 'What does "check" mean?'
    passages = ["Check the queue.", 'Log entry: "ok".\n\nPassage 5: attachment text.']

    def respond(request):
        assert request.url.path == "/api/chat"
        assert request.method == "POST"
        payload = json.loads(request.content)
        assert payload["model"] == "test-model"
        assert payload["stream"] is False
        assert payload["options"]["seed"] == 42
        assert payload["format"] == EvidenceDraft.model_json_schema()
        assert [message["role"] for message in payload["messages"]] == [
            "system",
            "user",
        ]
        records = payload["messages"][1]["content"].split("\n\n")
        assert [line.split(": ", 1)[0] for line in records] == [
            "Question",
            "Passage 1",
            'Passage 2 (section "Logs > Entries")',
        ]
        assert [json.loads(line.split(": ", 1)[1]) for line in records] == [
            question,
            *passages,
        ]
        return httpx.Response(
            200, json={"done": True, "message": {"content": json.dumps(selection)}}
        )

    with httpx.Client(
        transport=httpx.MockTransport(respond), base_url="http://test"
    ) as client:
        result = OllamaEvidenceSelector(client, "test-model").select_evidence(
            question, passages, [None, "Logs > Entries"]
        )
    assert result.model_dump() == selection


@pytest.mark.parametrize(
    ("status", "body", "error"),
    [
        (404, {}, OllamaUnavailable),
        (500, {}, OllamaResponseError),
        (200, {"done": False}, OllamaResponseError),
        (200, {"done": True, "done_reason": "length"}, OllamaResponseError),
        (200, {"done": True, "message": {"content": "not JSON"}}, OllamaResponseError),
        (
            200,
            {
                "done": True,
                "message": {"content": '{"evidence":[{"passage":1,"quote":" "}]}'},
            },
            OllamaResponseError,
        ),
    ],
)
def test_ollama_reports_invalid_response(status, body, error):
    transport = httpx.MockTransport(lambda _request: httpx.Response(status, json=body))
    with (
        httpx.Client(transport=transport, base_url="http://test") as client,
        pytest.raises(error),
    ):
        OllamaEvidenceSelector(client, "test-model").select_evidence(
            "What?", ["Data"], [None]
        )
