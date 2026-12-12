# Atlas AI evaluation dataset

[Version 1](v1.json) contains 14 hand-labeled questions for three synthetic documents in this repository. It includes nine answerable cases and five abstention cases. The export runbook adds similar terminology and a different error code and retention period so that returning the right topic alone is insufficient.

- `documents` lists the full corpus. Each `path` is relative to the repository root, and `source_id` is the ID to use when ingesting it. Compare runs using the same corpus and IDs.
- `cases` gives each question a stable ID and an expected answer status. An `answered` case lists every required evidence passage. An `abstained` case has an empty list because the corpus lacks the requested evidence.
- Each expected citation records an original one-based PDF page or an inclusive line range, plus a verbatim reference excerpt. The excerpt identifies the relevant text even if multiple passages share a page. For multi-part questions, the citation list includes evidence for every part.

Treat this as a small regression dataset. Create a new version when changing its documents or labels so previous results can still be reproduced.

Run the dataset checks with `uv run pytest -q -W error tests/test_evaluation_dataset.py`. These tests use Atlas's ingestion preview to confirm that every labeled excerpt exists at its specified location.

## Run the retrieval benchmark

Start the local PostgreSQL container and cache the [embedding and reranking models](../README.md#rerank-a-shortlist). From the repository root, run:

```sh
uv run --extra embeddings python -m evaluation.retrieval --k 3 --repeats 3 > /tmp/atlas-retrieval-v1.json
```

The runner creates a disposable database, applies Alembic migrations, and ingests the manifest through the API. It uses the same database for all four search modes and drops it on exit. The local Compose role has the required database and extension permissions.

The JSON report includes the dataset version and hash, search settings, model revisions, overall metrics, and the ranks of relevant passages for each question. A hit matches the expected source location and contains the reference excerpt. A reference can count once per ranking.

| Metric | What it measures |
| --- | --- |
| Recall@K | Fraction of the expected passages found in the first K results. |
| Precision@K | Fraction of the K result slots filled by distinct expected passages. Empty slots count as misses. |
| MRR@K | Average of 1 divided by the rank of the first relevant result within K. A question with no hit contributes zero. |
| Median latency | Median in-process API response time after one warm-up request per mode. It includes query embedding, database work, and reranking where used. |

Quality scores average one ranking per answerable question. Repeats contribute to latency. Questions with no expected evidence are reserved for answer and abstention evaluation. See the [baseline](../docs/PROGRESS.md#retrieval-benchmark-v1) for the first run.
