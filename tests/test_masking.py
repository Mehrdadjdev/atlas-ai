import json
from hashlib import sha256
from unittest.mock import Mock

import pytest

from app.answers import ANSWER_PASSAGE_LIMIT, EvidenceDraft
from evaluation import masking
from evaluation.answers import score_answer
from evaluation.benchmark import ROOT
from evaluation.retrieval import score_ranking

DATA = json.loads(masking.DATASET.read_bytes())


@pytest.mark.parametrize("variant", masking.VARIANTS)
def test_saved_comparison_uses_the_same_corpus_and_recomputes_scores(variant):
    path = ROOT / "frontend" / "public" / "evaluation" / f"answers-v4-{variant}.json"
    report = json.loads(path.read_bytes())
    assert report["variant"] == variant
    assert report["dataset_sha256"] == sha256(masking.DATASET.read_bytes()).hexdigest()
    assert report["answer_passage_limit"] == ANSWER_PASSAGE_LIMIT
    corpus = {}
    for doc in DATA["documents"]:
        content = (ROOT / doc["path"]).read_bytes()
        source = doc["source_id"]
        assert report["corpus_sha256"][source] == sha256(content).hexdigest()
        corpus[source] = [
            {"source_id": source, "start_line": i, "end_line": i, "text": line}
            for i, line in enumerate(content.decode().splitlines(), 1)
            if line
        ]
    for case, row in zip(DATA["cases"], report["cases"], strict=True):
        assert row["question"] == masking.question_for(case["question"], variant)
        assert row["group"] == case["group"]
        assert len(row["retrieved"]) == ANSWER_PASSAGE_LIMIT
        for chunk in row["retrieved"]:
            assert chunk in corpus[chunk["source_id"]]
        for citation in row["response"]["citations"]:
            assert citation["chunk"] in row["retrieved"]
        scores = score_answer(case, row["response"], corpus)
        assert scores.items() <= row.items()
        refs = case["expected_citations"]
        hits = [{"chunk": chunk} for chunk in row["retrieved"]]
        assert row["ranking"] == (
            score_ranking(hits, refs, ANSWER_PASSAGE_LIMIT) if refs else None
        )
    assert report["summary"] == masking.summarize(report["cases"])


@pytest.mark.parametrize("variant", ["typed", "masked"])
def test_masked_variants_reject_unprocessed_or_mixed_locations(variant):
    for text in (
        "Read a file like `/demo/info.pdf`.",
        "Does a link like `https://example.org` work with /tmp/local?",
    ):
        with pytest.raises(ValueError, match="fully masked"):
            masking.question_for(text, variant)


def test_type_preservation_only_emits_recognized_tokens():
    for value, marker in [
        ("https://private.example.org/path?key=abc", "[HTTPS example]"),
        ("/tmp/private.PDF", "[example .pdf file]"),
        ("/tmp/private.custom", "[example path]"),
        ("https://example.org/file.pdf", "[HTTPS example]"),
    ]:
        question = f"Is an example like `{value}` valid?"
        assert (
            masking.question_for(question, "typed")
            == f"Is an example like {marker} valid?"
        )


def test_retrieval_and_evidence_selection_receive_the_same_masked_question():
    benchmark = Mock(passages={})
    benchmark.client.post.return_value.json.return_value = [
        {
            "chunk": {
                "source_id": "demo.txt",
                "start_line": 1,
                "end_line": 1,
                "text": "A passage.",
            }
        }
    ]
    selector = Mock()
    selector.select_evidence.return_value = EvidenceDraft(evidence=[])
    row = masking.evaluate(benchmark, selector, DATA["cases"][0], "typed")
    sent = benchmark.client.post.call_args.kwargs["json"]["query"]
    assert sent == selector.select_evidence.call_args.args[0] == row["question"]
    assert ".pdf" in sent and "/demo/" not in sent
    assert not row["passed"]
