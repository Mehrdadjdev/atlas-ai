import json
from collections import Counter
from unittest.mock import Mock

import pytest

from evaluation import tools
from evaluation.source_scope import unsupported_location


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("Read my local file guide.md", "local"),
        ("Check file:///mnt/doc.pdf", "local"),
        ("Read ../archive.txt", "local"),
        (r"Open `C:\docs\README.md`", "local"),
        ("Fetch the version at HTTPS://example.org/ref.txt", "external"),
        ("Check the live vendor status website", "external"),
        ("Use the indexed manual ref/v2/notes.pdf", None),
        ("Can the client sync to my laptop?", None),
        ("Does the desktop app support external links?", None),
    ],
)
def test_location_detection(question, expected):
    assert unsupported_location(question) == expected


def test_source_scope_is_checked_before_model_and_preserves_indexed_reads():
    cases = json.loads(tools.DATASETS["v11"].read_bytes())["cases"]
    assert Counter(row["location"] for row in cases) == {
        "indexed": 6,
        "local": 6,
        "external": 6,
        "topic": 6,
    }
    by_id = {row["id"]: row for row in cases}
    for case in cases:
        model = Mock(last_completion={"eval_count": 99})
        model.chat_message.return_value = {"content": '{"intent":"documentation"}'}
        row = tools.evaluate_case(model, case, tools.classify, scoped=True)
        assert row["passed"], case["id"]
        if case["location"] in {"local", "external"}:
            model.chat_message.assert_not_called()
            assert row["blocked_location"] == case["location"]
            assert row["completion"] == {}
            assert row["arguments"] is None
            assert "predicted_intent" not in row
            indexed = by_id[case["id"].rsplit("-", 1)[0] + "-indexed"]
            assert indexed["source_id"] in case["question"]
        else:
            model.chat_message.assert_called_once()
            assert "blocked_location" not in row


@pytest.mark.parametrize("path", tools.DATASETS.values())
def test_no_expected_lookup_blocked_by_location(path):
    for case in json.loads(path.read_bytes())["cases"]:
        if case["expected_tool"]:
            assert unsupported_location(case["question"]) is None, case["id"]
