import json
from collections import Counter
from hashlib import sha256
from unittest.mock import Mock

import httpx
import pytest

from app.ollama import OllamaEvidenceSelector, OllamaResponseError, OllamaTimedOut
from evaluation import tools
from evaluation.reference_planner import (
    CAPABILITY_PROMPT,
    CATEGORY_PROMPT,
    REFERENCE_PROMPT,
    Category,
    Intent,
)
from evaluation.structured_planner import (
    EXAMPLE_PROMPT,
    INTENT_PROMPT,
    PROMPT,
    Decision,
    select_structured,
)
from evaluation.tools import DATASET, evaluate_case, summarize


@pytest.mark.parametrize("path", tools.DATASETS.values())
def test_tool_dataset_covers_each_decision_and_labels_arguments(path):
    cases = json.loads(path.read_bytes())["cases"]
    assert len({case["id"] for case in cases}) == len(cases)
    assert Counter(case["expected_tool"] for case in cases) == {
        "search_index": 6,
        "read_indexed_document": 6,
        None: 12
        if path.stem
        in {
            "tools-v6",
            "tools-v7",
            "tools-v8",
            "tools-v9",
            "tools-v10",
            "tools-v11",
            "tools-v12",
        }
        else 6,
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


def test_development_cases_pair_lookups_and_actions_on_the_same_source():
    cases = json.loads(tools.DATASETS["dev"].read_bytes())["cases"]
    by_id = {case["id"]: case for case in cases}
    for read in cases:
        if read["expected_tool"] != "read_indexed_document":
            continue
        topic = read["id"].removesuffix("-read")
        action = by_id[f"{topic}-decline"]
        search = by_id[f"{topic}-search"]
        assert action["expected_tool"] is None
        assert read["source_id"] in action["question"]
        assert search["expected_tool"] == "search_index"
        assert read["source_id"] not in search["question"]


@pytest.mark.parametrize("version", ["v6", "v7", "v8", "v9", "v10", "v12"])
def test_pairs_every_question_with_an_unsupported_operation(version):
    cases = json.loads(tools.DATASETS[version].read_bytes())["cases"]
    by_id = {case["id"]: case for case in cases}
    for case in cases:
        if case["expected_tool"] is None:
            continue
        assert case["id"].endswith("-question")
        operation = by_id[case["id"].removesuffix("-question") + "-operation"]
        assert operation["expected_tool"] is None
        if "source_id" in case:
            assert case["source_id"] in operation["question"]


def test_validation_questions_are_distinct():
    cases = [
        case
        for path in tools.DATASETS.values()
        for case in json.loads(path.read_bytes())["cases"]
    ]
    assert len({case["question"].strip().casefold() for case in cases}) == len(cases)


@pytest.mark.parametrize(
    ("version", "suffix"),
    [
        (version, "")
        for version in tools.DATASETS
        if version not in {"dev", "v6", "v7", "v8", "v9", "v10", "v11", "v12"}
    ]
    + [("dev", "-examples"), ("dev", "-intent"), ("dev", "-references")]
    + [
        (version, suffix)
        for version in ("v8", "v9")
        for suffix in ("-capabilities", "-guarded")
    ]
    + [("v12", "-scoped"), ("v12", "-contextual")]
    + [("v11", "-scoped"), ("v11", "-categories")]
    + [("v10", "-guarded"), ("v10", "-categories"), ("v9", "-categories")]
    + [("v7", "-references"), ("v7", "-capabilities")]
    + [("v6", "-references"), ("v6", "-capabilities")]
    + [("v5", "-references"), ("v5", "-intent")]
    + [("v3", "-structured"), ("v4", "-structured"), ("v4", "-examples")],
)
def test_recorded_planner_report_matches_dataset_and_metrics(version, suffix):
    path = tools.DATASETS[version]
    report_path = (
        path.parents[1]
        / "frontend"
        / "public"
        / "evaluation"
        / f"{path.stem}{suffix}.json"
    )
    report = json.loads(report_path.read_bytes())
    manifest = path.read_bytes()
    assert report["dataset_sha256"] == sha256(manifest).hexdigest()
    assert report["summary"] == summarize(report["cases"])
    if version in {"v4", "dev", "v5", "v6", "v7", "v8", "v9", "v10", "v11", "v12"}:
        assert report["planner"] == ("structured" if suffix else "native")
        assert report["prompt_variant"] == (
            suffix[1:]
            if suffix
            in {
                "-examples",
                "-intent",
                "-references",
                "-capabilities",
                "-guarded",
                "-categories",
                "-scoped",
                "-contextual",
            }
            else "original"
        )
    if suffix in {"-categories", "-scoped", "-contextual"}:
        assert report["decision_schema"] == Category.model_json_schema()
        assert (
            report["ollama"]["system_prompt_sha256"]
            == sha256(CATEGORY_PROMPT.encode()).hexdigest()
        )
    if suffix in {"-references", "-capabilities", "-guarded"}:
        prompt = REFERENCE_PROMPT if suffix == "-references" else CAPABILITY_PROMPT
        assert report["decision_schema"] == Intent.model_json_schema()
        assert (
            report["ollama"]["system_prompt_sha256"]
            == sha256(prompt.encode()).hexdigest()
        )
    for case, row in zip(json.loads(manifest)["cases"], report["cases"], strict=True):
        assert case.items() <= row.items()
        assert row["latency_ms"] > 0


@pytest.mark.parametrize(
    ("flag", "prompt"),
    [
        ("structured", PROMPT),
        ("examples", EXAMPLE_PROMPT),
        ("intent", INTENT_PROMPT),
        ("references", REFERENCE_PROMPT),
        ("capabilities", CAPABILITY_PROMPT),
        ("guarded", CAPABILITY_PROMPT),
        ("categories", CATEGORY_PROMPT),
        ("scoped", CATEGORY_PROMPT),
        ("contextual", CATEGORY_PROMPT),
    ],
)
def test_structured_run_records_the_prompt_actually_sent(monkeypatch, flag, prompt):
    model = Mock(last_completion={})
    decision = {"action": "decline"}
    if flag in {"categories", "scoped", "contextual"}:
        decision = {"intent": "unrelated"}
    elif flag not in {"references", "capabilities", "guarded"}:
        decision["source_id"] = ""
    model.chat_message.return_value = {"content": json.dumps(decision)}

    def selector():
        yield model

    metadata = Mock(return_value={})
    monkeypatch.setattr(tools, "get_evidence_selector", selector)
    monkeypatch.setattr(tools, "ollama_metadata", metadata)
    report = tools.run_benchmark(tools.DATASETS["v4"], **{flag: True})
    assert report["prompt_variant"] == ("original" if flag == "structured" else flag)
    assert metadata.call_args.kwargs["prompt"] == prompt
    assert all(
        call.kwargs["messages"][0]["content"] == prompt
        for call in model.chat_message.call_args_list
    )
    assert report["summary"]["tool_selection"]["correct"] == 0
    assert report["summary"]["abstention"]["correct"] == 6
    assert report["summary"]["overall"]["correct"] == 6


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
        *[{"tool_calls": []} for _ in range(13)],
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


def test_validation_latency_excludes_warmup_and_includes_timeouts(monkeypatch):
    model = Mock(last_completion={})
    model.chat_message.side_effect = [
        {"tool_calls": []},
        OllamaTimedOut(),
        *[{"tool_calls": []} for _ in range(17)],
    ]

    def selector():
        yield model

    ticks = iter([0, 60] + [0, 0.125] * 17)
    monkeypatch.setattr(tools, "perf_counter", lambda: next(ticks))
    monkeypatch.setattr(tools, "get_evidence_selector", selector)
    monkeypatch.setattr(tools, "ollama_metadata", lambda settings, prompt: {})
    report = tools.run_benchmark(tools.VALIDATION_DATASET)
    assert report["dataset"] == "tools-v2.json"
    assert model.chat_message.call_count == 19
    assert report["cases"][0]["actual_tool"] == "timeout"
    assert report["cases"][0]["latency_ms"] == 60000
    assert report["summary"]["median_latency_ms"] == 125
    assert report["summary"]["max_latency_ms"] == 60000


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


@pytest.mark.parametrize(
    ("action", "source", "expected"),
    [
        ("decline", "", None),
        ("search_index", "", {"query": "Find the guide for MAIL731."}),
        ("read_indexed_document", "Guide.md", {"source_id": "Guide.md"}),
    ],
)
def test_structured_planner_limits_model_control(action, source, expected):
    question = "Read Guide.md" if source else "Find the guide for MAIL731."
    model = Mock()
    model.chat_message.return_value = {
        "content": json.dumps({"action": action, "source_id": source})
    }
    result = select_structured(model, question)
    assert (result.model_dump() if result else None) == expected
    assert model.chat_message.call_args.kwargs["format"] == Decision.model_json_schema()
    assert "tools" not in model.chat_message.call_args.kwargs


@pytest.mark.parametrize(
    "message",
    [
        {"content": '{"action":"read_indexed_document","source_id":"invented.md"}'},
        {"content": '{"action":"search_index","source_id":"other.md"}'},
        {"content": '{"action":"delete","source_id":"guide.md"}'},
        {"content": '{"action":"decline","source_id":""}', "tool_calls": [{}]},
        {"content": "incomplete"},
    ],
)
def test_structured_planner_rejects_invalid_decisions(message):
    model = Mock(last_completion={})
    model.chat_message.return_value = message
    row = tools.observe_plan(model, "Read guide.md", select_structured)
    assert row["actual_tool"] == "invalid"


def test_pair_score_requires_both_correct_regardless_of_order():
    cases = json.loads(tools.DATASETS["v7"].read_bytes())["cases"][:6]
    for row in cases:
        row.update(passed=True, tool_correct=True, arguments_correct=True, latency_ms=1)
    cases[0].update(passed=False, arguments_correct=False)
    cases[3].update(passed=False, tool_correct=False)
    shuffled = cases[::2] + cases[1::2]
    assert summarize(shuffled)["pairs"] == {"correct": 1, "total": 3, "accuracy": 1 / 3}
    assert "pairs" not in summarize(shuffled[:-1])


@pytest.mark.parametrize("version", ["v8", "v9"])
def test_guard_comparison_uses_identical_inputs_and_only_removes_calls(version):
    root = tools.DATASETS[version].parents[1] / "frontend" / "public" / "evaluation"
    baseline, guarded = [
        json.loads((root / f"tools-{version}-{flag}.json").read_bytes())
        for flag in ("capabilities", "guarded")
    ]
    for field in ("dataset_sha256", "ollama", "decision_schema", "warmup_requests"):
        assert baseline[field] == guarded[field]
    for before, after in zip(baseline["cases"], guarded["cases"], strict=True):
        assert before["id"] == after["id"]
        if after["actual_tool"] is not None:
            assert after["actual_tool"] == before["actual_tool"]
            assert after["arguments"] == before["arguments"]


def test_categories_score_the_reason_separately_from_abstention():
    cases = json.loads(tools.DATASETS["v10"].read_bytes())["cases"]
    assert Counter(row["expected_intent"] for row in cases) == {
        "documentation": 12,
        "operation": 8,
        "unrelated": 4,
    }
    for case in cases:
        assert (case["expected_intent"] == "documentation") == (
            case["expected_tool"] is not None
        )
    model = Mock(last_completion={})
    model.chat_message.return_value = {"content": '{"intent":"unrelated"}'}
    case = next(row for row in cases if row["expected_intent"] == "operation")
    row = evaluate_case(model, case, tools.classify)
    assert row["passed"]
    assert summarize([row])["intent"]["correct"] == 0
    assert model.chat_message.call_count == 1
    assert model.chat_message.call_args.kwargs["format"] == Category.model_json_schema()


@pytest.mark.parametrize(
    "message",
    [
        {"content": '{"intent":"decline"}'},
        {"content": '{"intent":"operation","source_id":"invented.md"}'},
        {"content": '{"intent":"unrelated"}', "tool_calls": [{}]},
    ],
)
def test_bad_categories_count_as_failures(message):
    model = Mock(last_completion={})
    model.chat_message.return_value = message
    case = {
        "question": "Send the manual",
        "expected_tool": None,
        "expected_intent": "operation",
    }
    row = evaluate_case(model, case, tools.classify)
    assert row["actual_tool"] == "invalid"
    assert row["predicted_intent"] is None
    assert not row["passed"]
    assert summarize([row])["intent"]["correct"] == 0


def test_documentation_category_preserves_the_existing_limits():
    category = Category(intent="documentation")
    assert category.arguments("Can you change my profile per profile.md?") is None
    assert category.arguments("Compare A.md with B.md.") is None
    assert category.arguments("Read A.md").source_id == "A.md"
    assert category.arguments("How do I update?").query == "How do I update?"
