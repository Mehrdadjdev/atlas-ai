import json
from collections import Counter
from unittest.mock import Mock

import pytest

from app.source_scope import mask_location_examples, unsupported_location
from evaluation import tools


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
            question = case["question"]
            if path.stem != "tools-v12":
                assert unsupported_location(question) is None, case["id"]
            assert unsupported_location(mask_location_examples(question)) is None, case[
                "id"
            ]


def test_quoted_locations_are_masked_only_for_documentation_questions():
    cases = json.loads(tools.DATASETS["v12"].read_bytes())["cases"]
    by_id = {case["id"]: case for case in cases}
    for case in cases:
        model = Mock(last_completion={})
        model.chat_message.return_value = {"content": '{"intent":"documentation"}'}
        question = case["question"]
        literal = question.split("`")[1]
        row = tools.evaluate_case(model, case, tools.classify, contextual=True)
        assert row["passed"], case["id"]
        if case["expected_tool"] is None:
            model.chat_message.assert_not_called()
            assert row["blocked_location"] in {"local", "external"}
            assert row["arguments"] is None
        else:
            assert (
                literal
                in by_id[case["id"].replace("-question", "-operation")]["question"]
            )
            model.chat_message.assert_called_once()
            assert row["masked_example"]
            sent = model.chat_message.call_args.kwargs["messages"][-1]["content"]
            assert literal not in sent
            assert literal not in str(row["arguments"])
            if case["expected_tool"] == "search_index":
                assert row["arguments"]["query"] == sent


@pytest.mark.parametrize("quote", ['"', "'", "`"])
def test_delimiters_and_mixed_references(quote):
    example = f"Are URLs like {quote}https://example.org/a{quote} supported?"
    assert mask_location_examples(example) == "Are URLs like [example URL] supported?"
    mixed = example + " Then fetch it."
    assert mask_location_examples(mixed) == mixed
    assert (
        unsupported_location(mask_location_examples(example + " Also use /tmp/b.txt."))
        == "local"
    )
    assert (
        mask_location_examples("Use paths like `manual.md`.")
        == "Use paths like `manual.md`."
    )


@pytest.mark.parametrize("suffix", ["yaml", "YML", "toml", "JSON", "xml"])
def test_extended_mask_preserves_only_known_configuration_types(suffix):
    question = f"Are files like `/local/private.{suffix}?token=example` allowed?"
    assert (
        mask_location_examples(question, keep_type=True, extended=True)
        == f"Are files like [example .{suffix.lower()} file] allowed?"
    )


@pytest.mark.parametrize("suffix", ["pem", "key", "env", "private", "yaml.bak", "xyz"])
def test_extended_mask_excludes_unknown_and_sensitive_suffixes(suffix):
    assert (
        mask_location_examples(
            f"Is a file like `/local/private.{suffix}` allowed?",
            keep_type=True,
            extended=True,
        )
        == "Is a file like [example path] allowed?"
    )
