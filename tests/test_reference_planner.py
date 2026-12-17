import json
from unittest.mock import Mock

import pytest

from app.tool_workflow import InvalidToolPlan, ReadArguments, SearchArguments
from evaluation.reference_planner import Intent, references, select_reference
from evaluation.tools import DATASETS


@pytest.mark.parametrize("path", DATASETS.values())
def test_references_match_all_labeled_lookups(path):
    for case in json.loads(path.read_bytes())["cases"]:
        if case["expected_tool"] is None:
            continue
        expected = {case["source_id"]} if "source_id" in case else set()
        assert references(case["question"]) == expected, case["id"]


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("Compare one.txt with two.md.", {"one.txt", "two.md"}),
        ("Use [v2.1/Setup.PDF].", {"v2.1/Setup.PDF"}),
        ("See “Ops/C++ #1.MD” and `Ops/C++ #1.MD`.", {"Ops/C++ #1.MD"}),
        ("Read 'QA/Réseau privé.txt'.", {"QA/Réseau privé.txt"}),
        ("Is .md or .pdf supported?", set()),
        ("Read https://example.org/a.pdf", set()),
        ("Read ../private.md or /tmp/test.txt", set()),
        ("What about a.pdf.bak?", set()),
    ],
)
def test_reference_syntax(question, expected):
    assert references(question) == expected


@pytest.mark.parametrize(
    ("action", "question", "expected"),
    [
        ("lookup", "Read ops/A.md.", ReadArguments(source_id="ops/A.md")),
        ("lookup", "Use A.md and A.md.", ReadArguments(source_id="A.md")),
        ("lookup", "Compare A.md and B.md.", None),
        (
            "lookup",
            "How is .pdf indexed?",
            SearchArguments(query="How is .pdf indexed?"),
        ),
        ("decline", "Delete A.md.", None),
    ],
)
def test_only_lookup_can_produce_a_single_call(action, question, expected):
    model = Mock()
    model.chat_message.return_value = {"content": json.dumps({"action": action})}
    assert select_reference(model, question) == expected
    model.chat_message.assert_called_once()
    assert model.chat_message.call_args.kwargs["format"] == Intent.model_json_schema()


@pytest.mark.parametrize(
    "message",
    [
        {"content": '{"action":"lookup","source_id":"invented.pdf"}'},
        {"content": '{"action":"read_indexed_document"}'},
        {"content": '{"action":"decline"}', "tool_calls": [{}]},
        {"content": "incomplete"},
    ],
)
def test_invalid_intent_cannot_become_a_lookup_or_valid_decline(message):
    model = Mock()
    model.chat_message.return_value = message
    with pytest.raises(InvalidToolPlan):
        select_reference(model, "Read notes.md")
