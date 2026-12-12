import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app

ROOT = Path(__file__).resolve().parents[1]
DATASET = json.loads((ROOT / "evaluation/v1.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def corpus():
    chunks = {}
    with TestClient(app) as client:
        for document in DATASET["documents"]:
            source_id = document["source_id"]
            path = ROOT / document["path"]
            response = client.post(
                "/ingestion/preview",
                data={"source_id": source_id},
                files={"file": (path.name, path.read_bytes())},
            )
            assert response.status_code == 200, (source_id, response.text)
            passages = response.json()["chunks"]
            assert passages, source_id
            chunks[source_id] = passages
    return chunks


def test_dataset_has_unique_documents_and_questions():
    cases = DATASET["cases"]
    documents = DATASET["documents"]
    assert DATASET["version"] == 1
    assert documents
    assert len({doc["source_id"] for doc in documents}) == len(documents)
    assert len({case["id"] for case in cases}) == len(cases)
    assert len({case["question"].strip().casefold() for case in cases}) == len(cases)
    assert {case["expected_status"] for case in cases} == {"answered", "abstained"}


@pytest.mark.parametrize("case", DATASET["cases"], ids=lambda case: case["id"])
def test_expected_citations_match_ingested_passages(case, corpus):
    assert case["id"].strip()
    assert case["question"].strip()
    citations = case["expected_citations"]
    assert bool(citations) == (case["expected_status"] == "answered")
    locations = []
    for citation in citations:
        quote = citation["quote"]
        location = {key: value for key, value in citation.items() if key != "quote"}
        assert quote.strip()
        assert location not in locations, citation
        locations.append(location)
        assert any(
            quote in passage["text"]
            and location
            == {key: value for key, value in passage.items() if key != "text"}
            for passage in corpus[location["source_id"]]
        ), citation
