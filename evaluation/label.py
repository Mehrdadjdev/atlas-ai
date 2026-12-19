"""Fill in citation locations for a draft dataset from Atlas's own passage boundaries.

Write each expected citation with a source_id and a verbatim quote. This command checks
that every document fits the storage limit, finds the one passage containing each quote
and writes its line range or page number back into the dataset file. Run it before the
first benchmark run, then keep the labels fixed.
"""

import argparse
import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.ingestion_api import MAX_STORED_PASSAGES
from app.main import app
from evaluation.benchmark import ROOT


def label(dataset_path: Path) -> None:
    dataset = json.loads(dataset_path.read_text(encoding="utf-8"))
    passages = {}
    with TestClient(app) as client:
        for document in dataset["documents"]:
            path = ROOT / document["path"]
            response = client.post(
                "/ingestion/preview",
                data={"source_id": document["source_id"]},
                files={"file": (path.name, path.read_bytes())},
            )
            if not response.is_success:
                raise SystemExit(
                    f"{document['source_id']}: {response.json()['detail']}"
                )
            passages[document["source_id"]] = response.json()["chunks"]
            if len(passages[document["source_id"]]) > MAX_STORED_PASSAGES:
                raise SystemExit(
                    f"{document['source_id']}: more than {MAX_STORED_PASSAGES} passages"
                )
            print(
                f"{len(passages[document['source_id']]):3} passages  {document['source_id']}"
            )

    for case in dataset["cases"]:
        for index, citation in enumerate(case.get("expected_citations", [])):
            source_id, quote = citation["source_id"], citation["quote"]
            matches = [chunk for chunk in passages[source_id] if quote in chunk["text"]]
            if len(matches) != 1:
                raise SystemExit(
                    f"{case['id']}: quote {quote!r} is in {len(matches)} passages of {source_id}"
                )
            location = {
                key: value for key, value in matches[0].items() if key != "text"
            }
            case["expected_citations"][index] = location | {"quote": quote}

    dataset_path.write_text(
        json.dumps(dataset, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"Labeled {len(dataset['cases'])} cases in {dataset_path.name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    label(parser.parse_args().dataset)
