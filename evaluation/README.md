# Atlas AI evaluation dataset

[Version 1](v1.json) contains 14 hand-labeled questions for three synthetic documents in this repository. It includes nine answerable cases and five abstention cases. The export runbook adds similar terminology and a different error code and retention period so that returning the right topic alone is insufficient.

- `documents` lists the full corpus. Each `path` is relative to the repository root, and `source_id` is the ID to use when ingesting it. Compare runs using the same corpus and IDs.
- `cases` gives each question a stable ID and an expected answer status. An `answered` case lists every required evidence passage. An `abstained` case has an empty list because the corpus lacks the requested evidence.
- Each expected citation records an original one-based PDF page or an inclusive line range, plus a verbatim reference excerpt. The excerpt identifies the relevant text even if multiple passages share a page. For multi-part questions, the citation list includes evidence for every part.

Treat this as a small regression dataset. Create a new version when changing its documents or labels so previous results can still be reproduced.

Run the dataset checks with `uv run pytest -q -W error tests/test_evaluation_dataset.py`. These tests use Atlas's ingestion preview to confirm that every labeled excerpt exists at its specified location.
