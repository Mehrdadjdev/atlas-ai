import json
from hashlib import sha256
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app

ROOT = Path(__file__).resolve().parents[1]
DATASETS = {
    version: json.loads(
        (ROOT / f"evaluation/v{version}.json").read_text(encoding="utf-8")
    )
    for version in (1, 2, 3, 4, 5, 6, 7, 8)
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


SEALED_SHA256 = {
    "evaluation/v8.json": "114044b63ac1229e35f5a3fecc84cb848b9b08498230dc97fd9cee973bd96529",
    "evaluation/corpus/sealed/fleet-admin.md": "5ef07072258fa3512e20b1f7ccdd07d88be40f1282c9c837f1bd090ae8691317",
    "evaluation/corpus/sealed/fleet-cli.md": "712845ce3bb05b539984c48596807d9f8f307a9b067fd251c44b76d23aa461a2",
    "evaluation/corpus/sealed/fleet-faq.md": "eef3d9e07b190d6c4bbb2b58720bd34c3a95d3a49e77049dac99b458f3a708a0",
    "evaluation/corpus/sealed/fleet-troubleshooting.md": "c77d3f79172d562dff18166de6b7d947a1b67d97c5841886982f6074641722ea",
    "evaluation/corpus/sealed/node-hardware.txt": "fd4d57a491551d837131c5778ad2bdc6ebdebc675b61a2d1c43e5907496bbc04",
    "evaluation/corpus/sealed/release-4.2.txt": "a5514d951849e35e736f812fd38cd36f76e084e69255f754af9eac94f24ddd1e",
    "evaluation/corpus/sealed/release-4.3.txt": "0e177759b54180d6277352d70641d486ddbfbfb2ce8865009e030d4509a919e8",
}


def test_sealed_holdout_is_unchanged():
    """v8 has no saved report to pin it, so any edit to its files must fail here."""
    documents = {doc["path"] for doc in DATASETS[8]["documents"]}
    assert documents | {"evaluation/v8.json"} == set(SEALED_SHA256)
    for path, digest in SEALED_SHA256.items():
        assert sha256((ROOT / path).read_bytes()).hexdigest() == digest, path
