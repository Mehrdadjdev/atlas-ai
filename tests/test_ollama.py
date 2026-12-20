import json

import httpx
import pytest

from app.answers import EvidenceDraft
from app.ollama import (
    UNIT_PROMPT,
    OllamaEvidenceSelector,
    OllamaResponseError,
    OllamaSettings,
    OllamaUnavailable,
    OllamaUnitSelector,
    get_evidence_selector,
)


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


UNIT_PASSAGES = [
    "Retry after 20 seconds. Entries are kept\nfor 400 days. They cannot be edited.",
    "| Ring | Soak time |\n| --- | --- |\n| Canary | 6 hours |",
]


def _unit_selector(chosen, seen=None):
    def respond(request):
        if seen is not None:
            seen.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "done": True,
                "message": {"content": json.dumps({"evidence": chosen})},
            },
        )

    client = httpx.Client(
        transport=httpx.MockTransport(respond), base_url="http://test"
    )
    return OllamaUnitSelector(client, "test-model")


def test_unit_selector_numbers_the_units_and_limits_the_answer_to_them():
    seen = []
    selector = _unit_selector([2], seen)

    selector.select_evidence("How long?", UNIT_PASSAGES, [None, "Rollout > Rings"])

    payload = seen[0]
    assert payload["messages"][0] == {"role": "system", "content": UNIT_PROMPT}
    assert payload["messages"][1]["content"] == (
        'Question: "How long?"\n\n'
        "Passage 1:\n"
        "[1] Retry after 20 seconds.\n"
        "[2] Entries are kept for 400 days.\n"
        "[3] They cannot be edited.\n\n"
        'Passage 2 (section "Rollout > Rings"):\n'
        "[4] | Ring | Soak time |\n"
        "[5] | Canary | 6 hours |"
    )
    items = payload["format"]["properties"]["evidence"]["items"]
    assert items == {"type": "integer", "enum": [1, 2, 3, 4, 5]}
    assert payload["format"]["properties"]["evidence"]["maxItems"] == 4


def test_unit_selector_cuts_quotes_from_the_passages_as_written():
    draft = _unit_selector([5, 2]).select_evidence("?", UNIT_PASSAGES, [None, None])

    assert draft.model_dump() == {
        "evidence": [
            {"passage": 1, "quote": "Entries are kept\nfor 400 days."},
            {"passage": 2, "quote": "| Canary | 6 hours |"},
        ]
    }
    for selected in draft.evidence:
        assert selected.quote in UNIT_PASSAGES[selected.passage - 1]


def test_neighbouring_units_join_into_one_quote_within_a_passage():
    draft = _unit_selector([3, 2, 4, 2]).select_evidence(
        "?", UNIT_PASSAGES, [None, None]
    )

    assert [(item.passage, item.quote) for item in draft.evidence] == [
        (1, "Entries are kept\nfor 400 days. They cannot be edited."),
        (2, "| Ring | Soak time |"),
    ]


def test_unit_selector_returns_no_evidence_for_an_empty_selection():
    draft = _unit_selector([]).select_evidence("?", UNIT_PASSAGES, [None, None])

    assert draft.evidence == []


@pytest.mark.parametrize("chosen", [[0], [6], [-1], ["2"], [1, 2, 3, 4, 5]])
def test_unit_selector_rejects_numbers_it_did_not_offer(chosen):
    with pytest.raises(OllamaResponseError):
        _unit_selector(chosen).select_evidence("?", UNIT_PASSAGES, [None, None])


def test_passages_without_units_skip_the_model_call():
    def respond(_request):
        raise AssertionError("no call expected")

    client = httpx.Client(
        transport=httpx.MockTransport(respond), base_url="http://test"
    )
    draft = OllamaUnitSelector(client, "test-model").select_evidence("?", [" "], [None])

    assert draft.evidence == []


@pytest.mark.parametrize(
    ("mode", "selector"),
    [("quotes", OllamaEvidenceSelector), ("units", OllamaUnitSelector)],
)
def test_setting_chooses_how_evidence_is_selected(monkeypatch, mode, selector):
    monkeypatch.setenv("OLLAMA_EVIDENCE", mode)

    with_selector = get_evidence_selector()
    try:
        assert type(next(with_selector)) is selector
    finally:
        with_selector.close()
    assert OllamaSettings().evidence == mode


def test_default_evidence_selection_is_by_unit_number(monkeypatch):
    monkeypatch.delenv("OLLAMA_EVIDENCE", raising=False)

    assert OllamaSettings(_env_file=None).evidence == "units"


def test_neighbouring_units_stay_apart_when_the_joined_quote_would_be_too_long():
    sentence = "The relay keeps " + "very " * 110 + "long records."
    passage = f"{sentence} {sentence} Short tail."
    assert len(sentence) < 1000 < len(passage)

    draft = _unit_selector([1, 2, 3]).select_evidence("?", [passage], [None])

    assert [item.quote for item in draft.evidence] == [
        sentence,
        f"{sentence} Short tail.",
    ]


def test_a_unit_longer_than_the_quote_limit_is_cut_at_a_whole_word():
    row = "| Setting | " + "a long description of the setting " * 32 + "| 60 seconds |"
    assert len(row) > 1000

    draft = _unit_selector([1]).select_evidence("?", [row], [None])

    quote = draft.evidence[0].quote
    assert len(quote) <= 1000
    assert row.startswith(quote)
    assert row[len(quote)].isspace()
