import json
from hashlib import sha256
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from app import tool_workflow
from app.answers import EvidenceDraft, EvidenceSelection
from app.ingestion import TextChunk
from app.main import app
from app.support import build_workflow
from app.tool_workflow import ToolContext, ToolTrace
from evaluation.answers import score_answer
from evaluation.benchmark import ROOT
from evaluation.masking import summarize
from evaluation.retrieval import score_ranking
from evaluation.workflow import DATASETS


def test_v6_pairs_late_document_reads_with_search_for_the_same_evidence():
    data = json.loads(DATASETS["v6"].read_bytes())
    previous = json.loads(DATASETS["v5"].read_bytes())
    assert {doc["source_id"] for doc in data["documents"]}.isdisjoint(
        doc["source_id"] for doc in previous["documents"]
    )
    cases = {case["id"]: case for case in data["cases"]}
    late = [case for case in cases.values() if case["group"] == "late-read"]
    assert len(late) == 4
    for case in late:
        search = cases[case["id"].removesuffix("-read") + "-search"]
        assert search["expected_tool"] == "search_index"
        assert case["expected_tool"] == "read_indexed_document"
        assert search["expected_citations"] == case["expected_citations"]
        assert case["expected_citations"][0]["start_line"] > 7


@pytest.mark.parametrize(
    ("version", "variant"),
    # These corpora hold one passage per line. The v7 stress report has its own test.
    [(v, mode) for v in ("v5", "v6") for mode in ("typed", "masked", "extended")]
    + [("v6", "ranked")],
)
def test_workflow_report_is_reproducible_from_recorded_evidence(version, variant):
    dataset = DATASETS[version]
    data = json.loads(dataset.read_bytes())
    report = json.loads(
        (
            ROOT / "frontend/public/evaluation" / f"answers-{version}-{variant}.json"
        ).read_bytes()
    )
    assert report["dataset_sha256"] == sha256(dataset.read_bytes()).hexdigest()
    assert report["variant"] == variant
    corpus = {}
    for doc in data["documents"]:
        content = (ROOT / doc["path"]).read_bytes()
        source = doc["source_id"]
        assert report["corpus_sha256"][source] == sha256(content).hexdigest()
        corpus[source] = [
            {"source_id": source, "start_line": i, "end_line": i, "text": line}
            for i, line in enumerate(content.decode().splitlines(), 1)
            if line
        ]
    rows = report["cases"]
    for row, case in zip(rows, data["cases"], strict=True):
        assert row["id"] == case["id"]
        assert row.get("group") == case.get("group")
        assert row["expected_tool"] == case["expected_tool"]
        route_ok = case["expected_tool"] == row["actual_tool"]
        if row["actual_tool"]:
            route_ok &= row["tool_input"] == case.get("source_id", row["question"])
        else:
            assert not row["retrieved"] and row["tool_input"] is None
        assert row["route_correct"] == route_ok
        assert len(row["retrieved"]) <= report["answer_passage_limit"]
        for chunk in row["retrieved"]:
            if row["actual_tool"] == "read_indexed_document":
                assert chunk["source_id"] == row["tool_input"]
            assert chunk in corpus[chunk["source_id"]]
        for citation in row["response"]["citations"]:
            assert citation["chunk"] in row["retrieved"]
        refs = case["expected_citations"]
        hits = [{"chunk": chunk} for chunk in row["retrieved"]]
        assert row["ranking"] == (
            score_ranking(hits, refs, report["answer_passage_limit"]) if refs else None
        )
        scores = score_answer(case, row["response"], corpus)
        assert scores.pop("passed") == row["answer_correct"]
        assert scores.items() <= row.items()
        assert row["passed"] == (row["answer_correct"] and route_ok)
    assert report["summary"] == summarize(rows) | {
        "correct_routes": sum(r["route_correct"] for r in rows)
    }


@pytest.mark.parametrize(
    ("version", "report_name"),
    [
        ("v7", "answers-v7-extended"),
        ("v7", "answers-v7-phase7-extended"),
        ("v8", "answers-v8-baseline-extended"),
        ("v8", "answers-v8-phase7-extended"),
        ("v8", "answers-v8-final-extended"),
        ("v7", "answers-v7-phase8-extended"),
        ("v8", "answers-v8-phase8-extended"),
        ("v9", "answers-v9-baseline-extended"),
        ("v9", "answers-v9-phase8-extended"),
    ],
)
def test_stress_report_is_reproducible_from_recorded_evidence(version, report_name):
    """The stress corpora have multi-line passages, so rebuild them with Atlas's own chunking."""
    dataset = DATASETS[version]
    data = json.loads(dataset.read_bytes())
    report = json.loads(
        (ROOT / f"frontend/public/evaluation/{report_name}.json").read_bytes()
    )
    assert report["dataset_sha256"] == sha256(dataset.read_bytes()).hexdigest()
    corpus = {}
    with TestClient(app) as client:
        for doc in data["documents"]:
            path = ROOT / doc["path"]
            source = doc["source_id"]
            assert (
                report["corpus_sha256"][source] == sha256(path.read_bytes()).hexdigest()
            )
            preview = client.post(
                "/ingestion/preview",
                data={"source_id": source},
                files={"file": (path.name, path.read_bytes())},
            )
            corpus[source] = preview.json()["chunks"]
    rows = report["cases"]
    for row, case in zip(rows, data["cases"], strict=True):
        assert row["id"] == case["id"] and row["group"] == case["group"]
        route_ok = case["expected_tool"] == row["actual_tool"]
        if row["actual_tool"]:
            route_ok &= row["tool_input"] == case.get("source_id", row["question"])
        assert row["route_correct"] == route_ok
        for chunk in row["retrieved"]:
            if row["actual_tool"] == "read_indexed_document":
                assert chunk["source_id"] == row["tool_input"]
            assert chunk in corpus[chunk["source_id"]]
        for citation in row["response"]["citations"]:
            assert citation["chunk"] in row["retrieved"]
        refs = case["expected_citations"]
        hits = [{"chunk": chunk} for chunk in row["retrieved"]]
        assert row["ranking"] == (
            score_ranking(hits, refs, report["answer_passage_limit"]) if refs else None
        )
        scores = score_answer(case, row["response"], corpus)
        assert scores.pop("passed") == row["answer_correct"]
        assert scores.items() <= row.items()
        assert row["passed"] == (row["answer_correct"] and route_ok)
    assert report["summary"] == summarize(rows) | {
        "correct_routes": sum(r["route_correct"] for r in rows)
    }


@pytest.mark.parametrize(
    "question",
    [
        "What is the upload limit for files like `/tmp/data.pdf`? Upload it now.",
        "How often do jobs run for URLs like `https://example.org`? Run one now.",
        "Read my local file demo.md.",
        "Check https://example.org/manual.pdf.",
    ],
)
def test_location_decline_skips_both_model_and_tool(monkeypatch, question):
    model = Mock()
    tool = Mock()
    monkeypatch.setattr(tool_workflow, "run_document_tool", tool)
    state = build_workflow(keep_type=True).invoke(
        {"question": question}, context=ToolContext(Mock(), model)
    )
    assert state["result"].answer.status == "abstained"
    assert state["blocked_location"] in {"local", "external"}
    assert not model.mock_calls
    tool.assert_not_called()


@pytest.mark.parametrize(
    ("keep_type", "marker"), [(False, "[example path]"), (True, "[example .pdf file]")]
)
def test_masked_question_reaches_all_stages_once(monkeypatch, keep_type, marker):
    model = Mock()
    model.chat_message.return_value = {"content": '{"intent":"documentation"}'}
    model.select_evidence.return_value = EvidenceDraft(
        evidence=[EvidenceSelection(passage=1, quote="Invented text")]
    )
    question = "What is the upload size limit for files like `/demo/test.pdf`?"
    expected = question.replace("`/demo/test.pdf`", marker)
    chunk = TextChunk("limits.txt", 1, 1, "The limit is 10 MB.")
    tool = Mock(
        return_value=(
            [chunk],
            ["Limits"],
            ToolTrace(name="search_index", input=expected, passages=1),
        )
    )
    monkeypatch.setattr(tool_workflow, "run_document_tool", tool)
    state = build_workflow(keep_type=keep_type).invoke(
        {"question": question}, context=ToolContext(Mock(), model)
    )
    model.chat_message.assert_called_once()
    assert model.chat_message.call_args.kwargs["messages"][-1]["content"] == expected
    tool.assert_called_once()
    assert tool.call_args.args[1].query == expected
    # One section tells nothing apart, so the model is not shown it.
    model.select_evidence.assert_called_once_with(expected, [chunk.text], [None])
    assert state["result"].answer.status == "abstained"
    assert not state["result"].answer.citations


def test_ranked_read_uses_one_tool_and_verifies_the_original_line(monkeypatch):
    model = Mock()
    model.chat_message.return_value = {"content": '{"intent":"documentation"}'}
    quote = "Refresh every 17 minutes."
    chunk = TextChunk("guide.txt", 13, 13, quote)
    model.select_evidence.return_value = EvidenceDraft(
        evidence=[EvidenceSelection(passage=1, quote=quote)]
    )
    ranked = Mock(return_value=[Mock(chunk=chunk)])
    monkeypatch.setattr(tool_workflow, "retrieve_reranked", ranked)
    monkeypatch.setattr(
        tool_workflow, "load_document_passages", Mock(side_effect=AssertionError)
    )
    tool = Mock(wraps=tool_workflow.run_document_tool)
    monkeypatch.setattr(tool_workflow, "run_document_tool", tool)
    question = "What refresh interval does guide.txt specify?"
    engine = Mock()
    state = build_workflow(keep_type=True).invoke(
        {"question": question}, context=ToolContext(engine, model, rank_reads=True)
    )
    tool.assert_called_once()
    engine.execution_options.assert_called_once_with(postgresql_readonly=True)
    ranked.assert_called_once_with(
        engine.execution_options.return_value,
        query=question,
        source_id="guide.txt",
        limit=4,
    )
    assert state["result"].answer.citations[0].chunk == chunk


def test_ranked_report_isolates_the_effect_of_ranking_named_reads():
    baseline, ranked = [
        json.loads(
            (
                ROOT / "frontend/public/evaluation" / f"answers-v6-{variant}.json"
            ).read_bytes()
        )
        for variant in ("typed", "ranked")
    ]
    for key in (
        "dataset_sha256",
        "corpus_sha256",
        "planner_prompt_sha256",
        "planner_options",
        "ollama",
        "embedding_model",
        "reranker_model",
        "answer_passage_limit",
    ):
        assert ranked[key] == baseline[key]
    for before, after in zip(baseline["cases"], ranked["cases"], strict=True):
        assert before["id"] == after["id"]
        assert before["question"] == after["question"]
        if after["expected_tool"] == "read_indexed_document":
            assert after["ranking"]["relevant_ranks"] == [1]
            assert after["passed"]
        else:
            assert after["passed"] == before["passed"]
            assert after["retrieved"] == before["retrieved"]
