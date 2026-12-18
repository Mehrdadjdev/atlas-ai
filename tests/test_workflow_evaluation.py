import json
from hashlib import sha256
from unittest.mock import Mock

import pytest

from app import tool_workflow
from app.answers import EvidenceDraft, EvidenceSelection
from app.ingestion import TextChunk
from app.tool_workflow import ToolContext, ToolTrace
from evaluation.answers import score_answer
from evaluation.benchmark import ROOT
from evaluation.masking import summarize
from evaluation.retrieval import score_ranking
from evaluation.workflow import DATASETS, build_workflow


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


@pytest.mark.parametrize("version", DATASETS)
@pytest.mark.parametrize("variant", ["typed", "masked"])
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
        for chunk in row["retrieved"]:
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
    model.select_evidence.assert_called_once_with(expected, [chunk.text])
    assert state["result"].answer.status == "abstained"
    assert not state["result"].answer.citations
