import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app

ROOT = Path(__file__).resolve().parents[1]
DATASETS = {
    version: json.loads(
        (ROOT / f"evaluation/v{version}.json").read_text(encoding="utf-8")
    )
    for version in (1, 2, 3, 4, 5, 6, 7)
}


@pytest.fixture(scope="module")
def corpora():
    passages = {}
    with TestClient(app) as client:
        for version, dataset in DATASETS.items():
            chunks = {}
            for document in dataset["documents"]:
                source_id = document["source_id"]
                path = ROOT / document["path"]
                response = client.post(
                    "/ingestion/preview",
                    data={"source_id": source_id},
                    files={"file": (path.name, path.read_bytes())},
                )
                assert response.status_code == 200, (source_id, response.text)
                assert response.json()["chunks"], source_id
                chunks[source_id] = response.json()["chunks"]
            passages[version] = chunks
    return passages


@pytest.mark.parametrize("version", DATASETS)
def test_dataset_has_unique_documents_and_questions(version):
    dataset = DATASETS[version]
    cases = dataset["cases"]
    documents = dataset["documents"]
    assert dataset["version"] == version
    assert documents
    assert len({doc["source_id"] for doc in documents}) == len(documents)
    assert len({case["id"] for case in cases}) == len(cases)
    assert len({case["question"].strip().casefold() for case in cases}) == len(cases)
    assert {case["expected_status"] for case in cases} == {"answered", "abstained"}


@pytest.mark.parametrize(
    ("version", "case"),
    [
        pytest.param(version, case, id=f"v{version}-{case['id']}")
        for version, dataset in DATASETS.items()
        for case in dataset["cases"]
    ],
)
def test_expected_citations_match_ingested_passages(version, case, corpora):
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
            for passage in corpora[version][location["source_id"]]
        ), citation
