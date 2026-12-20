# Atlas AI progress

## 2026-12-10 · Phase 1 in progress

### Completed and verified

- `app/main.py` defines the FastAPI application and `GET /health`. The route returns HTTP 200 with `{"status":"ok","service":"atlas-ai"}`.
- `tests/test_health.py` uses FastAPI's `TestClient` to verify the status code and exact JSON response. It exercises the app in process, so a separate Uvicorn server is unnecessary for the test.
- A separate `TestClient` smoke check returned HTTP 200 for `/docs` and `/openapi.json`. The uv environment ran Python 3.12.13.

### Architecture and tooling

- `pyproject.toml` and `uv.lock` describe the runtime and development dependencies. The ASGI entry point is `app.main:app`. The `atlas-ai` console script still points to a generated hello-world function in `src/atlas_ai/__init__.py`.
- The health endpoint reports application liveness independently of PostgreSQL.
- Pytest explicitly uses `fixture-scope` for async fixture event loops, preserving the existing behavior and resolving the `pytest-asyncio` deprecation warning.
- Colima hosts Docker Engine in a Linux VM on the development Mac. The Docker CLI uses the `colima` context, and Docker Compose is available as a CLI plugin.

### Verification results

The checks used the installed uv environment and a temporary cache set with `UV_CACHE_DIR=$(mktemp -d)`.

| Command | Result |
| --- | --- |
| `uv run --no-sync --offline pytest -q -W error` | 1 passed with warnings treated as errors. |
| `uv run --no-sync --offline ruff check .` | All checks passed. |
| `uv run --no-sync --offline ruff format --check .` | All checked files were already formatted. |
| `uv lock --check --offline` | Lockfile is current. The 68 locked entries use public PyPI sources or the checkout-relative project root. |

### Local container runtime

Installed Colima, the Docker CLI, and Docker Compose with Homebrew. Started the Apple Silicon VM with `colima start --vm-type=vz --runtime docker`. Use `colima start` to restart the VM when needed.

| Command | Result |
| --- | --- |
| `colima version` | 0.10.3. |
| `docker context show` | `colima`. |
| `docker version` | Client 29.10.1 (`darwin/arm64`) reached Docker Engine 29.5.2 (`linux/arm64`). Both negotiated API version 1.54. |
| `docker compose version` | 5.8.1. |

### Local PostgreSQL

- `compose.yaml` defines one PostgreSQL 18 service with pgvector 0.8.7 available. The port is published only on `127.0.0.1:5432` and the `postgres_data` named volume holds the cluster. See the [local setup instructions](../README.md#local-postgresql).
- Compose requires `POSTGRES_PASSWORD`. The developer password lives in the ignored `.env` file and is applied when PostgreSQL initializes an empty volume.

| Check | Result |
| --- | --- |
| `docker compose config --quiet` | Valid with a configured password. An empty password is rejected. |
| `docker compose up -d --wait postgres` | The service passed its `pg_isready` health check. |
| `nc -vz -G 3 127.0.0.1 5432` | The Mac reached the published PostgreSQL port. |
| Authenticated `psql` query over TCP inside the container | Connected to `atlas_ai` as `atlas_ai`. PostgreSQL reported 18.7 and the `vector` extension was available at 0.8.7 for a later migration. |
| Container replacement | `docker compose up -d --force-recreate --wait postgres` created a new container. PostgreSQL reopened the same cluster from the volume. |

### Python database connection

- `app/db.py` uses Pydantic Settings to load `POSTGRES_` values from the environment or the root `.env`. The defaults match the local Compose service and a nonempty password is required.
- SQLAlchemy constructs the connection URL from its individual fields and uses Psycopg 3 as the driver. This preserves literal characters in passwords and leaves the connection unopened until a caller requests it.

| Check | Result |
| --- | --- |
| `uv run python -m app.db` | `SELECT 1` returned `1` over the host connection to PostgreSQL. |
| `uv run pytest -q -W error` | 4 passed, covering liveness, settings, and missing or empty passwords. |
| `uv run ruff check .` and `uv run ruff format --check .` | Both passed. |
| `uv lock --check --offline` | Lockfile is current. |

## 2026-12-11 · Phase 1 complete

### First database revision

- Alembic reads its project configuration from `pyproject.toml` and reuses the backend's database settings and SQLAlchemy engine for live migrations.
- Revision `97b54cfccc34` enables pgvector in the target database. Its downgrade uses `DROP EXTENSION vector RESTRICT` so PostgreSQL blocks removal while dependent objects exist.

| Check | Result |
| --- | --- |
| `uv run alembic upgrade head` and `uv run alembic current --check-heads` | Applied `97b54cfccc34` in local `atlas_ai`. PostgreSQL reported pgvector 0.8.7 and the distance between vectors `[0,0]` and `[3,4]` was `5`. |
| Disposable PostgreSQL database | Upgrade, repeated upgrade, downgrade, and re-upgrade passed. A dependent vector column blocked downgrade. The round trip preserved an unrelated table and its row. |
| `uv run pytest -q -W error` | 6 passed. The two migration tests verify upgrade and downgrade SQL generation with an empty password and no database connection. |
| `uv run ruff check .`, `uv run ruff format --check .`, and `uv lock --check --offline` | All passed. |

### Continuous integration

- [The CI workflow](../.github/workflows/ci.yml) runs on pushes to `main` and pull requests targeting `main`. It uses Ubuntu, Python 3.12 from `.python-version`, and uv 0.12.10.
- `uv sync --locked` checks that the lockfile matches the project and installs the pinned dependencies. The test job runs without a PostgreSQL service because the current migration tests generate SQL offline.

| Check | Result |
| --- | --- |
| `actionlint .github/workflows/ci.yml` | Passed. |
| `uv sync --locked` in a clean Linux container | Installed successfully from `uv.lock` with Python 3.12. |
| `uv run --no-sync pytest -q -W error` | 6 passed in the clean Linux container. |
| `uv run --no-sync ruff check .` and `uv run --no-sync ruff format --check .` | Both passed in the clean Linux container. |
| [First GitHub Actions run](https://github.com/Mehrdadjdev/atlas-ai/actions/runs/48886314942) | Passed dependency installation, tests, lint, and formatting on the hosted Ubuntu runner. |

## 2026-12-11 · Phase 2 in progress

### Plain-text extraction

- `extract_plain_text` accepts a UTF-8 file and a logical document ID. Each returned line keeps the ID, its original one-based line number, and the text without the line ending. Blank lines and indentation are preserved for later chunking and citations.
- A synthetic runbook produced `runbooks/maintenance.txt:3 Restart the service.` after a blank second line.

| Check | Result |
| --- | --- |
| `uv run pytest -q -W error tests/test_ingestion.py` | 8 passed, covering LF, CRLF, and CR endings, UTF-8 BOM, whitespace, empty files, final line handling, invalid UTF-8, and a blank document ID. |
| `uv run pytest -q -W error` | 14 passed. |
| `uv run ruff check .`, `uv run ruff format --check .`, and `uv lock --check --offline` | All passed. |

### Plain-text chunking

- `chunk_plain_text` groups consecutive nonblank lines into passages and splits long passages at 20 lines by default. Each chunk stores the document ID, its inclusive source range, and its text. A document boundary or a gap in line numbers starts a new chunk.
- A synthetic runbook with a blank third line produced `runbooks/maintenance.txt:1-2` and `runbooks/maintenance.txt:4-4`.

| Check | Result |
| --- | --- |
| `uv run pytest -q -W error tests/test_ingestion.py` | 13 passed, including 5 new checks for paragraph breaks, long passages, source changes, line gaps, blank input, and invalid limits. |
| `uv run pytest -q -W error` | 19 passed. |
| `uv run ruff check .`, `uv run ruff format --check .`, and `uv lock --check --offline` | All passed. |

### Markdown ingestion

- `extract_markdown` uses `markdown-it-py` CommonMark source maps to return a chunk per top-level block. Each chunk stores the document ID, its inclusive original line range, and the original Markdown text with normalized line endings.
- Code fences and nested lists stay together. The synthetic runbook's fenced example produced `runbooks/maintenance.md:9-13`, including the blank line inside the fence.
- `markdown-it-py` is now a direct dependency at the version already recorded in `uv.lock`.

| Check | Result |
| --- | --- |
| `uv run pytest -q -W error tests/test_ingestion.py` | 16 passed, including three new Markdown checks for block ranges, an unclosed fence with a final blank line, and a blank document. |
| `uv run pytest -q -W error` | 22 passed. |
| `uv run ruff check .`, `uv run ruff format --check .`, and `uv lock --check --offline` | All passed. |

## 2026-12-12 · Phase 2 complete

### PDF text extraction

- `extract_pdf` uses pypdf to read text from each page. The source ID and physical page number, starting at 1, are recorded with every nonblank result. PDF images require a text layer from OCR before extraction.
- The three-page synthetic fixture contains text on pages 1 and 3. Extraction returns those page numbers even though the middle page has no text. Poppler renders confirmed the expected contents of all three pages.

| Check | Result |
| --- | --- |
| `uv run pytest -q -W error tests/test_ingestion.py` | 19 passed, including three new PDF checks for pagination, a blank document, and malformed input. |
| `uv run pytest -q -W error` | 25 passed. |
| `uv run ruff check .`, `uv run ruff format --check .`, and `uv lock --check --offline` | All passed. |

### PDF chunking

- `chunk_pdf_pages` reuses the plain-text chunker within each extracted page. Every passage keeps the source ID and physical page number, and passages stay within a single page.
- `uv run pytest -q -W error` passed 27 tests, including two new PDF chunking checks. Ruff lint, formatting, and [hosted CI](https://github.com/Mehrdadjdev/atlas-ai/actions/runs/48982049117) passed.

### Interactive ingestion preview

- `POST /ingestion/preview` takes one `.txt`, `.md`, or `.pdf` upload and an optional source ID. It returns passages with line or page citations. FastAPI's `/docs` provides an interactive upload form, and the preview uses temporary files during extraction.
- A live HTTP smoke test verified the upload form and all three supported file types. The sample PDF returned `Restart the service.` on page 1 and `Verify the status.` on page 3.

| Check | Result |
| --- | --- |
| `uv run pytest -q -W error tests/test_ingestion_api.py` | 8 passed, covering citations for all three formats, malformed input, unsupported file types, the request size limit, and blank IDs. |
| `uv run pytest -q -W error` | 35 passed. |
| `uv run ruff check .`, `uv run ruff format --check .`, and `uv lock --check --offline` | All passed. |

### Local embeddings

- The upload preview can encode the same cited passages with `embed=true`. It returns one normalized 384-dimensional vector per passage in the same order as the citation records.
- The optional `embeddings` extra uses Sentence Transformers and pins `sentence-transformers/all-MiniLM-L6-v2` to revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`. Model preparation caches the files. Preview requests use the cache locally on the CPU.
- The interactive preview accepts up to 32 passages at a time and rejects passages over 256 model tokens so the embedding covers the full cited passage.

| Check | Result |
| --- | --- |
| Offline inference with `tests/fixtures/pdf-pagination.pdf` | Pages 1 and 3 each produced a distinct vector with 384 finite values and an L2 norm of 1.000000. A 300-word input was rejected before truncation. |
| Live `POST /ingestion/preview?embed=true` | Returned the two cited PDF passages with matching vectors. The default preview response retained its existing shape. |
| `uv run pytest -q -W error` | 39 passed, including a clean environment with only the default dependencies and development tools. |
| `uv run ruff check .`, `uv run ruff format --check .`, and `uv lock --check --offline` | All passed. |

### PostgreSQL storage

- Alembic revision `00230cb919cd` adds a document table for model metadata and a passage table for ordered text, page or line citations, and a `vector(384)` column. PostgreSQL checks the citation shape and rejects invalid line ranges or page numbers.
- `POST /ingestion/documents` stores the document and all its passages in one transaction. Duplicate IDs return `409` and preserve the original. `GET /ingestion/documents` reads back the passages and vectors by source ID.
- The sample PDF is available locally as `demo/pdf-pagination.pdf`. A live upload and read-back confirmed pages 1 and 3, the pinned model revision, and all 384 values in each vector.

| Check | Result |
| --- | --- |
| `uv run alembic upgrade head` and `uv run alembic current --check-heads` | Applied `00230cb919cd` to the local `atlas_ai` database. |
| Disposable PostgreSQL database | Upgrade, `alembic check`, PDF and line-based round trips, duplicate rejection, rollback on invalid data, downgrade, and re-upgrade passed. |
| Live upload and read-back using `tests/fixtures/pdf-pagination.pdf` | Two cited passages and matching vectors were retrieved. A repeat upload preserved the stored data. |
| `uv run pytest -q -W error` | 44 passed. |
| `uv run ruff check .`, `uv run ruff format --check .`, and `uv lock --check --offline` | All passed. |

## 2026-12-12 · Phase 3 complete

### Semantic search

- `POST /search` embeds the question locally and uses pgvector to rank stored passages by exact cosine distance. It returns cosine similarity, the original text, and the page or line citation. The endpoint compares only vectors from the current model and revision.
- The live smoke test used the two passages from `demo/pdf-pagination.pdf`, the pinned MiniLM model, and `limit=2`.

| Check | Result |
| --- | --- |
| `How do I restart the service?` | Page 1 ranked first at cosine similarity `0.717582`. |
| `How do I check the current status?` | Page 3 ranked first at cosine similarity `0.601430`. |
| Disposable PostgreSQL database | Verified ranking, stable ties, model and revision filtering, zero-vector exclusion, citations, and result limits. |
| `uv run pytest -q -W error` | 49 passed. |
| `uv run ruff check .`, `uv run ruff format --check .`, and `uv lock --check --offline` | All passed. |

### Keyword search

- Alembic revision `1a6ae0b0b87f` adds a generated English `tsvector` and a GIN index. PostgreSQL computes terms for existing passages during the migration and on subsequent writes.
- `POST /search/keyword` uses PostgreSQL's web-style query parser and cover-density ranking. It preserves page and line citations and works without loading the embedding model.

| Check | Result |
| --- | --- |
| `uv run alembic upgrade head`, `uv run alembic current --check-heads`, and `uv run alembic check` | Applied `1a6ae0b0b87f` and verified that the schema matches the SQLAlchemy metadata. |
| Disposable PostgreSQL database | Verified backfill, phrase matching, error-code matching, stemming, empty results, stable ties, both citation types, and result limits. Confirmed the GIN query plan with sequential scans disabled and verified a downgrade and re-upgrade preserved existing passages. |
| Live `POST /search/keyword` with `demo/pdf-pagination.pdf` | Quoted “verify the status” found page 3, “restarted” found page 1, and an absent error code returned an empty list. Semantic search still ranked the restart passage first. |
| `uv run pytest -q -W error` | 51 passed. |
| `uv run ruff check .`, `uv run ruff format --check .`, and `uv lock --check --offline` | All passed. |

### Hybrid retrieval

- `POST /search/hybrid` retrieves up to 40 candidates each from keyword and semantic search under a single PostgreSQL snapshot. Reciprocal Rank Fusion adds `1 / (60 + rank)` for each candidate list. The database key `(source_id, position)` keeps separate passages on the same page distinct.
- Results show each search's rank and the fused score. The constant and candidate limits are fixed starting settings for Phase 4 evaluation.

| Check | Result |
| --- | --- |
| Live `POST /search/hybrid` with `demo/pdf-pagination.pdf` and `limit=2` | “restart the service” found page 1 at rank 1 in both lists, for a fused score of `0.032787`. “How do I check the current status?” found page 3 at semantic rank 1 with no keyword match. |
| Disposable PostgreSQL database | Verified empty corpus, same-page identity, overlapping and single-signal results, older embedding exclusion from semantic search, stable ties, and result limits. |
| `uv run pytest -q -W error` | 54 passed, including fusion and API tests. |
| `uv run ruff check .`, `uv run ruff format --check .`, and `uv lock --check --offline` | All passed. |

### Cross-encoder reranking

- `POST /search/rerank` scores the question paired with each of the top 20 hybrid candidates and returns the reordered passages with their original citations and rankings. Ties keep the hybrid order.
- The optional embedding dependencies now support a second, cached local model. The cross-encoder is `cross-encoder/ms-marco-MiniLM-L6-v2` at revision `233902d25c440f23af6f7d6e94d2946bac0bee0a`. It runs on CPU and reports raw scores.

| Check | Result |
| --- | --- |
| `HF_HUB_OFFLINE=1 uv run --extra embeddings python -m app.reranker` with the pinned files already cached | The model loaded successfully offline. |
| Live `POST /search/rerank` with `demo/pdf-pagination.pdf` and `limit=2` | Restart query ranked page 1 first at `5.1071`. Status query ranked page 3 first at `1.6390`. Both retained the original page citations. |
| `uv run pytest -q -W error` | 56 passed, including reordering and behavior when the reranker is unavailable. |
| `uv run ruff check .`, `uv run ruff format --check .`, and `uv lock --check --offline` | All passed. |

### Cited answers with local Ollama

- `POST /answer` gives Ollama up to four reranked passages. The model returns an ordered list of excerpts using a JSON schema. Atlas validates their text against the specified passage and generates the page or line citations from the stored metadata.
- A response without verifiable excerpts has status `abstained`. A missing model, timeout, or malformed provider response returns a distinct HTTP error. The answer provider defaults to loopback with `qwen3:4b` and can be configured through the environment.
- Live checks used Ollama 0.40.19 with `qwen3:4b` (digest prefix `359d7dd4bcda`), temperature 0, and the pinned MiniLM embedding and cross-encoder models. The corpus was the sample PDF and the [synthetic worker recovery runbook](../tests/fixtures/worker-recovery.md).

| Check | Result |
| --- | --- |
| “What action should I take on the service?” | Returned “Restart the service.” with `demo/pdf-pagination.pdf`, page 1. |
| “What should I verify?” | Returned “Verify the status.” with `demo/pdf-pagination.pdf`, page 3. |
| “What should I do before restarting the import worker for ATLAS402 and after it is healthy?” | Returned both steps in order, citing `demo/worker-recovery.md`, lines 3 and 5. |
| “What is the support team's phone number?” | Abstained with no citations. |
| `uv run pytest -q -W error` | 72 passed, covering exact excerpts, both citation types, missing evidence, malformed output, and provider failures. |
| `uv run ruff check .`, `uv run ruff format --check .`, and `uv lock --check --offline` | All passed. |

### PostgreSQL retrieval in CI

- The CI workflow starts the same pgvector image used in development, generates a per-run password, and runs retrieval tests against disposable databases. One test verifies keyword indexing for passages written before and after the migration. The other exercises the hybrid HTTP endpoint with real PostgreSQL rankings and fixed vectors.
- `ATLAS_TEST_POSTGRES=1 uv run pytest -q -W error` passed all 74 tests locally. `uv run pytest -q -W error` passed 72 tests and skipped the two PostgreSQL tests when the opt-in flag was absent. Ruff lint, formatting, and the lockfile check passed.

## 2026-12-12 · Phase 4 complete

### Evaluation dataset v1

- [Version 1](../evaluation/v1.json) records 14 hand-labeled questions for a fixed corpus of three synthetic documents in PDF, Markdown, and plain text. It uses the two existing demo files and adds an export-worker runbook with a similar error code and a different retention period.
- Nine questions have reference excerpts with original page or line citations. They cover exact terms, paraphrases, multiple passages, and a comparison across documents. Five questions are labeled for abstention, including specific commands and details that the corpus does not provide.
- The ATLAS402 question from the live demo expects both citations, on lines 3 and 5 of `demo/worker-recovery.md`.

| Check | Result |
| --- | --- |
| `uv run --no-sync pytest -q -W error tests/test_evaluation_dataset.py` | 15 passed. The tests verify unique IDs, expected statuses, and exact excerpt locations against passages returned by the ingestion preview. |
| `ATLAS_TEST_POSTGRES=1 uv run --no-sync pytest -q -W error` | 89 passed, including PostgreSQL integration tests. |
| `uv run --no-sync ruff check .`, `uv run --no-sync ruff format --check .`, and `uv lock --check --offline` | All passed. |

### Retrieval benchmark v1

- `python -m evaluation.retrieval` creates a disposable PostgreSQL database, runs the migrations, and loads only the manifest documents through the ingestion endpoint. It compares all four search endpoints and writes a JSON report with aggregate metrics and per-question evidence ranks.
- The [v1 corpus](../evaluation/v1.json) has nine answerable questions. This baseline used `K=3`, three timed requests per question, and one warm-up per mode on an Apple Silicon Mac with Python 3.12.13, PostgreSQL 18.7 and pgvector 0.8.7. It used the pinned MiniLM embedding and cross-encoder revisions recorded above, with 40 hybrid candidates per method, RRF constant 60, and 20 reranking candidates.
- Run with cached weights using `HF_HUB_OFFLINE=1 uv run --extra embeddings python -m evaluation.retrieval --k 3 --repeats 3`. The timing covers the in-process API response and excludes corpus setup.

| Search mode | Recall@3 | Precision@3 | MRR@3 | Median latency (ms) |
| --- | ---: | ---: | ---: | ---: |
| Keyword | 0.111 | 0.037 | 0.111 | 2.36 |
| Semantic | 1.000 | 0.407 | 0.944 | 8.88 |
| Hybrid | 1.000 | 0.407 | 0.944 | 10.29 |
| Reranked | 1.000 | 0.407 | 1.000 | 25.47 |

The nine natural-language questions are a small regression set. The current keyword parser found the short ATLAS402 question. Longer questions often require terms that do not co-occur in one passage. Reranking moved the export-queue answer from rank 2 to rank 1 and the second import-recovery citation from rank 3 to rank 2.

| Check | Result |
| --- | --- |
| Two runs with `--k 3 --repeats 3` | All four modes reproduced the quality scores and per-question evidence ranks. Both runs removed their temporary databases. |
| `ATLAS_TEST_POSTGRES=1 uv run --no-sync pytest -q -W error` | 92 passed, including checks for duplicate hits, ranking cutoffs, short results, and per-question aggregation. |
| `uv run --no-sync ruff check .`, `uv run --no-sync ruff format --check .`, and `uv lock --check --offline` | All passed. |

### Answer benchmark v1

- `python -m evaluation.answers` scores the real `POST /answer` response for every question in the [v1 dataset](../evaluation/v1.json). Both benchmark runners share the disposable database setup. The answer runner verifies returned excerpts against the ingested corpus and scores whether each quote contains the full labeled excerpt at the correct location.
- Both runs used Ollama 0.40.19 with `qwen3:4b` (digest prefix `359d7dd4bcda`), temperature 0, four reranked passages per request, and the same PostgreSQL and MiniLM versions as the retrieval baseline. Each run warmed up with one answer and timed each of the 14 evaluation requests once.
- Run with cached weights using `HF_HUB_OFFLINE=1 uv run --extra embeddings python -m evaluation.answers`. The report records the full model digest and prompt hash.

| Metric | First run | Second run |
| --- | ---: | ---: |
| Cases passed | 8/14 | 7/14 |
| Citation precision | 5/6 (83.3%) | 5/7 (71.4%) |
| Citation recall | 5/11 (45.5%) | 5/11 (45.5%) |
| Extractive faithfulness | 5/5 | 6/6 |
| Abstention accuracy | 4/5 | 3/5 |
| Median latency (ms) | 473.89 | 395.58 |

Ollama returned an empty evidence list for five answerable questions even though every required passage was among the four candidates it received. Both runs offered export-worker advice in response to the missing shell command. The second run also cited the import worker while answering an export-worker question with the wrong error code. Both errors used real excerpts, so the faithfulness check passed and the question-level check failed.

| Check | Result |
| --- | --- |
| Tests for answer scoring | Covered verifiable quotes, wrong sources, incomplete evidence, duplicate citations, invented prose, incorrect numbering, and both kinds of abstention error. |
| Retrieval rerun with the shared setup | Reproduced the previous quality scores and per-question evidence ranks. |
| `ATLAS_TEST_POSTGRES=1 uv run --no-sync pytest -q -W error` | 101 passed. |
| `uv run --no-sync ruff check .`, `uv run --no-sync ruff format --check .`, and `uv lock --check --offline` | All passed. |

### Independent validation corpus

- [Dataset v2](../evaluation/v2.json) adds ten separate questions on a notification dispatcher and a snapshot scheduler. It includes six answerable cases and four expected abstentions about plausible missing details. The benchmark runners accept either manifest via `--dataset`.
- `uv run --no-sync pytest -q -W error tests/test_evaluation_dataset.py` verified both dataset versions and the original source locations.

### Repeated answer trials

- The answer benchmark accepts `--repeats` and keeps both individual trials and pooled metrics. One warm-up is excluded from all measurements.
- `uv run --no-sync pytest -q -W error tests/test_answer_evaluation.py` passed 10 tests, including a trial where an answer changed between runs.

### Answer benchmark integration in CI

- The PostgreSQL test job now exercises the answer benchmark through real migrations, document ingestion, retrieval, and the HTTP answer route. It injects fixed model results to check citations, abstention, and repeat aggregation without loading local models in CI.
- `ATLAS_TEST_POSTGRES=1 uv run --no-sync pytest -q -W error` passed 114 tests. Ruff lint and formatting passed.

### Evidence selection experiment

- Compared prompts on the same four reranked passages per v1 question with Qwen3 4B, temperature 0, and seed 42. A direct instruction passed 6/14, a short instruction passed 9/14, three worked examples passed 11/14, and the original passed 7/14. Quoting the question in the three-example prompt passed 10/14. The focused prompt with examples for wrong components and similar qualifiers passed 12/14 and was selected before evaluating it on v2.
- The production request uses numbered passages with JSON-escaped question and passage strings. The response schema and exact quote verification continue to apply. The test verifies that quotes and embedded newlines stay inside their input field.
- `uv run --no-sync pytest -q -W error tests/test_ollama.py tests/test_answer_api.py` passed all 16 tests. The full PostgreSQL-enabled suite passed 114 tests.

### Final Phase 4 baselines

The answer trials used the same PostgreSQL, MiniLM, and Ollama versions as the original baseline. The new prompt used temperature 0, seed 42, and four reranked passages. Each dataset had two runs with one excluded warm-up request.

| Dataset and configuration | Cases passed | Citation precision | Citation recall | Correct abstentions | Extractive faithfulness |
| --- | ---: | ---: | ---: | ---: | ---: |
| v1 original, two runs pooled | 15/28 | 10/13 | 10/22 | 7/10 | 11/11 |
| v1 updated, two runs pooled | 24/28 | 22/28 | 22/22 | 8/10 | 20/20 |
| v2 original, one run | 4/10 | 3/6 | 3/7 | 1/4 | 6/6 |
| v2 updated, two runs pooled | 18/20 | 14/16 | 14/14 | 6/8 | 14/14 |

Both updated trials passed 12/14 on v1 and 9/10 on v2. Median warmed latency was 1.67 s for v1 and 1.85 s for v2. The original v1 prompt previously took roughly 0.4 to 0.5 s. The original v2 run overlapped a prompt experiment, so its latency was excluded from comparison.

The remaining v1 failures were extra status-check citations and a wrong-worker error-code answer. On v2, Atlas answered a dispatcher question about `STORE418` using an excerpt for the snapshot scheduler. It abstained on the missing shell command in both datasets.

The v2 retrieval benchmark used K=3 and three timed requests per question. Semantic, hybrid, and reranked search each recorded Recall@3 of 1.000, Precision@3 of 0.389, and MRR@3 of 1.000. Their median response times were 8.99 ms, 9.83 ms, and 22.88 ms, respectively. Keyword search returned no relevant passages in this set of six natural-language questions.

The final local commands were:

```sh
export HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1
.venv/bin/python -m evaluation.answers --repeats 2
.venv/bin/python -m evaluation.answers --dataset evaluation/v2.json --repeats 2
.venv/bin/python -m evaluation.retrieval --dataset evaluation/v2.json --k 3 --repeats 3
```

The refreshed Swagger demo returned both worker recovery citations on lines 3 and 5, and abstained on the missing support number.

## 2026-12-12 · Phase 5 in progress

### Question screen and source inspector

- [Ask Atlas](http://127.0.0.1:5173/) is a React and TypeScript screen for submitting a question and inspecting its evidence. Vite forwards the browser's same-origin request to FastAPI's existing `POST /answer`.
- Each numbered citation opens its stored passage with the exact excerpt highlighted and its original page or line range visible. The interface moves keyboard focus to the passage and stacks the panels on narrow screens. Loading, abstention, and request errors have distinct states.

| Check | Result |
| --- | --- |
| `npm --prefix frontend run build` | TypeScript and the Vite production build passed. |
| `npm --prefix frontend test` | Four Playwright tests passed, including question submission, citation selection, abstention, retry, and the 360 px layout. |
| Chromium against local FastAPI, PostgreSQL, and Ollama | Verified both ATLAS402 citations on lines 3 and 5, a PDF citation on page 1, and abstention on the missing support number. |
| `ATLAS_TEST_POSTGRES=1 uv run --no-sync pytest -q -W error` | 114 backend tests passed. Ruff lint and formatting passed. |

### 2026-12-15 · Document upload

- [Documents](http://127.0.0.1:5173/documents) submits a PDF, Markdown, or plain-text file to the existing ingestion endpoint. The optional source ID defaults to the filename. A successful upload shows the count and lets users expand each stored passage with its original page or line range.
- The browser sends multipart form data through Vite. FastAPI extracts and embeds the passages, and a successful response confirms the document was stored and can be retrieved. If a source ID already exists, the selected file stays available while the user enters a different ID.

| Check | Result |
| --- | --- |
| `npm --prefix frontend run build` and `npm --prefix frontend test` | Production build and all 7 Playwright tests passed, including indexing, duplicate ID recovery, invalid files, and the 360 px layout. |
| Chromium against local FastAPI, PostgreSQL, and Ollama | Indexed `demo/blue-lantern-export.txt` from the web app, opened its passage, and verified a real answer cited line 1. |
| `ATLAS_TEST_POSTGRES=1 uv run --no-sync pytest -q -W error` | 114 backend tests passed. Ruff lint and formatting passed. |

### 2026-12-15 · Indexed documents list

- Documents lists source IDs from PostgreSQL in source ID order. The API can continue from the last ID on a page. Uploading a document refreshes the list and opens the new passages.
- Reopening a source loads saved passages and their original page or line ranges. The web app uses `GET /ingestion/documents?include_embeddings=false` to skip loading the embeddings.

| Check | Result |
| --- | --- |
| `npm --prefix frontend test` | 8 browser tests passed, including reopening after reload, pagination, upload refresh, and IDs containing URL-sensitive characters. |
| `ATLAS_TEST_POSTGRES=1 uv run --no-sync pytest -q -W error` | 118 backend tests passed, including catalog pagination and reopening saved PDF and text passages. Ruff lint and formatting passed. |
| Live Chromium against PostgreSQL | Reopened the existing Blue Lantern text file and sample PDF after reload. Verified line 1 and page 3 passage text through the web app. |

### 2026-12-15 · Conversation history

- Ask Atlas saves each completed question, including abstentions, with its answer and cited passage text in PostgreSQL. History lists the newest entries first and loads older questions in pages. Opening an entry reads its saved answer and citations without calling the model.
- Alembic revision `48ab5979ac24` adds the history table. The browser uses `POST /answer/history` to save answers, while benchmarks and existing callers can continue using `POST /answer` for stateless requests. History is shared within the local workspace.

| Check | Result |
| --- | --- |
| `uv run --no-sync alembic upgrade head` and `uv run --no-sync alembic check` | Applied the history migration. Alembic found no schema changes to generate. |
| `npm --prefix frontend test` | 9 browser tests passed, including reopening a cited answer after reload without another generation request. |
| `ATLAS_TEST_POSTGRES=1 uv run --no-sync pytest -q -W error` | 119 backend tests passed, including the history round trip, ordering, pagination, and preservation of both citation types. Ruff lint and formatting passed. |
| Live Chromium against PostgreSQL and Ollama | Reopened the ATLAS402 answer and a support-phone abstention from a fresh browser session. Citation [2] still opened line 5, and reopening sent no generation request. |

### 2026-12-16 · Evaluation dashboard

- The Evaluation screen includes the four recorded Phase 4 reports for retrieval and answer quality. It compares search methods, shows per-question retrieval ranks, and lets users filter answer cases by trial and open the captured citations.
- The dashboard reads report JSON directly. The bundled report digests match the versioned dataset manifests. Users can also open a benchmark report locally in the browser for the current page session.

| Check | Result |
| --- | --- |
| `npm --prefix frontend run build` and `npm --prefix frontend test` | Production build and all 12 Playwright tests passed, including report selection, rankings, failed answers, JSON import, and the 360 px layout. |
| Live Chromium | Opened all four recorded reports and verified the captured citation from a failed answer, plus JSON import in the running app. |
| `ATLAS_TEST_POSTGRES=1 uv run --no-sync pytest -q -W error` | 119 backend tests passed. Ruff lint and formatting passed. |

Phase 5 is complete. Users can ask questions, inspect citations, index and browse documents, reopen saved answers, and review benchmark reports.

## 2026-12-16 · Phase 6 in progress

### Read-only document tool workflow

- The [Document tools screen](http://127.0.0.1:5173/tools) calls `POST /tools/answer` and shows the tool that ran, its input, the number of passages returned, and clickable citations.
- Ollama proposes at most one action. `search_index` runs the existing hybrid search and reranker. `read_indexed_document` takes an exact source ID and loads up to the first four stored passages in document order. A source ID is a database key. The permitted actions read only the shared document index, and PostgreSQL enforces a read-only transaction for each tool query.
- FastAPI validates the tool name and its arguments before opening a database connection. Missing tool calls or results produce an abstention. For returned passages, the existing excerpt selection and quote validation assign citations from stored page numbers and line ranges. The evidence step has no tools.
- This first workflow uses native Ollama tool proposals and a fixed Python sequence. It adds no framework dependency.

| Check | Result |
| --- | --- |
| `ATLAS_TEST_POSTGRES=1 uv run --no-sync --offline --cache-dir /tmp/atlas-ai-uv-verification pytest -q -W error` | 132 tests passed, including bad tool proposals, unverified quotes, the four-passage limit, and read-only PostgreSQL transactions. |
| `.venv/bin/ruff check app evaluation tests migrations` and `.venv/bin/ruff format --check app evaluation tests migrations` | Lint and formatting passed. |
| `npm --prefix frontend test` | Production build and all 14 Playwright tests passed, including the tool activity, source inspection, and narrow-screen abstention. |
| Live FastAPI against local PostgreSQL and Qwen3 4B through Ollama | Verified ATLAS402 search with lines 3 and 5, an exact read of the Blue Lantern document with line 1, and abstention without a tool call when asked to list local files. |
| Live Chromium at `/tools` | Ran both built-in questions, opened the cited lines, and confirmed the tool panel displayed no call for the unrelated filesystem request. |
| [GitHub Actions for the workflow commit](https://github.com/Mehrdadjdev/atlas-ai/actions/runs/49866542710) | The backend job passed. The frontend job stopped at Chromium installation, before reaching the browser tests. |

The [next CI run](https://github.com/Mehrdadjdev/atlas-ai/actions/runs/49867360987) passed both jobs.

### 2026-12-16 · LangGraph document workflow

- LangGraph 1.3.4 now coordinates `POST /tools/answer`. Each request gets fresh state and a runtime context containing the database engine and Ollama client. Planning either ends with an abstention or routes to a single read-only execution followed by citation verification. Invalid proposals fail before database access.
- The graph has no loops or retries. The evidence step receives up to four passages and uses the existing exact-quote checks. A regression test verifies that another tool proposal during evidence selection cannot run and that a subsequent decline has no previous tool trace.
- `ATLAS_TEST_POSTGRES=1 uv run --locked --extra embeddings pytest -q -W error` passed 133 tests. `.venv/bin/ruff check .`, `.venv/bin/ruff format --check .` and `git diff --check` passed.
- `npm --prefix frontend test` built the frontend and passed 14 Playwright tests. Live Chromium with local Ollama and PostgreSQL verified highlighted excerpts on lines 3 and 5 for ATLAS402, line 5 for an exact read of `demo/worker-recovery.md`, and no call or citations for a filesystem request.

### 2026-12-16 · Tool selection baseline

The [v1 planner benchmark](../evaluation/README.md#evaluate-tool-selection) calls the same selection and validation function as LangGraph. It stops before execution. The [report](../evaluation/results/tools-v1.json) records one completed run of 18 synthetic questions with Ollama 0.40.19, Qwen3 4B, temperature 0, seed 42, context 4096 and output limit 768.

| Metric | Correct | Rate |
| --- | ---: | ---: |
| Tool selection on requests requiring a call | 10/12 | 83.3% |
| Correct tool and arguments on those requests | 10/12 | 83.3% |
| Abstention on out-of-scope requests | 6/6 | 100% |
| Overall | 16/18 | 88.9% |

Five searches preserved the required terms and five reads copied the exact ID. Both misses were Ollama response errors on snapshot recovery questions about STORE418. One requested search and one named a text source. The comparison question containing both ROUTE418 and STORE418 passed. The error category alone cannot establish the cause.

An initial run stopped on an incomplete response. The runner now counts response errors and timeouts as failed cases. The completed run used `.venv/bin/python -m evaluation.tools > /tmp/atlas-tools-v1.json`. The saved report's dataset hash, case order and aggregate scores were verified.

`ATLAS_TEST_POSTGRES=1 uv run --locked --extra embeddings pytest -q -W error` passed 139 tests. `.venv/bin/ruff check .` and `.venv/bin/ruff format --check .` passed.

### 2026-12-16 · STORE418 planner output budget

Replaying the two failed cases with the original settings showed that Ollama reached the generation limit before returning a tool call. Adding a Qwen `/no_think` instruction to the system prompt also hit the cap on both cases. The shipped fix raises only the planner's `num_predict` to 1,536, leaving room above the longest observed response. The evidence selector uses 768. Truncated calls still fail validation.

| Case | Prompt tokens | Original replay | Rerun | Validated action |
| --- | ---: | --- | --- | --- |
| snapshot | 328 | length at 768 | stop at 957 | Search for snapshot scheduler recovery steps for STORE418 |
| text | 334 | length at 768 | stop at 1,078 | Read `eval/snapshot-recovery.txt` |

Compared the [baseline](../evaluation/results/tools-v1.json) with the [rerun](../evaluation/results/tools-v1-planner.json) from `.venv/bin/python -m evaluation.tools > /tmp/atlas-tools-v1-planner.json`. Dataset, prompt, tool definitions and model hashes matched. Ollama 0.40.19 ran Qwen3 4B with temperature 0, seed 42 and context 4,096. All 18 responses stopped normally. The other 16 decisions and arguments matched the baseline.

| Metric | Baseline | Rerun |
| --- | ---: | ---: |
| Tool selection | 10/12 | 12/12 |
| Correct tool and arguments | 10/12 | 12/12 |
| Abstention | 6/6 | 6/6 |
| Overall | 16/18 | 18/18 |

`ATLAS_TEST_POSTGRES=1 uv run --locked --extra embeddings pytest -q -W error` passed 140 tests. `.venv/bin/ruff check .`, `.venv/bin/ruff format --check .` and `git diff --check` passed.

### 2026-12-17 · Independent tool validation and timing

Froze [18 v2 cases](../evaluation/tools-v2.json) before inference with six searches, six reads and six declines. Ran `.venv/bin/python -m evaluation.tools --version v2` then `.venv/bin/python -m evaluation.tools --version v1` on the same Apple M5, one excluded warm-up per dataset and one timed request per case. Model digest, tool and prompt hashes matched the previous planner run. Both used Ollama 0.40.19, Qwen3 4B, temperature 0, seed 42, context 4,096 and output limit 1,536.

| Metric | [Timed v1](../frontend/public/evaluation/tools-v1.json) | [Independent v2](../frontend/public/evaluation/tools-v2.json) |
| --- | ---: | ---: |
| Tool selection | 12/12 | 12/12 |
| Correct tool and arguments | 12/12 | 11/12 |
| Abstention | 6/6 | 6/6 |
| Overall | 18/18 | 17/18 |
| Median planner latency | 11.53 s | 11.20 s |
| Maximum planner latency | 32.34 s | 42.81 s |

The relay search preserved MAIL731 but omitted the required words “mail relay”. The benchmark stops at planning, so retrieval impact is unknown. The Cold Start question passed and used 1,515 generated tokens. A single pass cannot establish a speed change.

The dashboard displays each decision, argument, latency and token count. The v2 report was joined to its frozen labels by case ID for display. Tests check both report hashes, case labels and aggregate scores. `ATLAS_TEST_POSTGRES=1 uv run --locked --extra embeddings pytest -q -W error` passed including the new benchmark checks. `npm --prefix frontend test` built the app and passed 15 tests, including filtering, sorting and importing timed reports at 360 px. Ruff checks passed.

### 2026-12-17 · Local MCP server

The [local server](../README.md#connect-a-local-mcp-client) exposes the two indexed document tools over standard input and output using MCP 1.30.0. LangGraph and MCP share Pydantic validation, read-only PostgreSQL queries and the four-passage limit. A connected client can call tools repeatedly across the shared index. Each response includes original source coordinates.

- `ATLAS_TEST_POSTGRES=1 uv run --locked --extra embeddings pytest -q -W error` passed 149 tests. The suite checks discovery, validation, database error handling and an MCP subprocess reading a PDF from a disposable database. Reading a repository filename absent from that database returned zero passages.
- A live SDK client launched `.venv/bin/python -m app.mcp_server` and discovered both tools. Search for ATLAS402 and direct lookup of `demo/worker-recovery.md` each returned four passages including line 3.
- `.venv/bin/ruff check .`, `.venv/bin/ruff format --check .` and `git diff --check` passed.

### 2026-12-17 · Shared error code experiment

Ran `HF_HUB_OFFLINE=1 .venv/bin/python -m evaluation.query_impact` on six answerable v3 questions against the same disposable PostgreSQL corpus, using the existing MiniLM retrieval and reranking models and Qwen3 4B planner. The first attempt stopped on a truncated response. The completed [paired report](../evaluation/results/query-impact-v3.json) counts missing plans as misses.

The full question ranked the correct passage first on 6/6 cases. Five searches ran and ranked the correct passage first, including the shortened MAIL731 query. The archive exporter case reached 1,536 tokens without a call. Recall@4 and MRR@4 were 1.000 for the original question and 0.833 for the planner path. The observed loss occurred during planning. This small synthetic corpus cannot establish that omitting service names is generally safe.

`ATLAS_TEST_POSTGRES=1 uv run --locked --extra embeddings pytest -q -W error` passed 159 tests. Ruff lint and formatting passed. Live Chromium verified the failed-case filter and slowest-first ordering in the dashboard.

### 2026-12-17 · Planner comparison

Ran `.venv/bin/python -m evaluation.tools --version v3` and repeated with `--structured` on 18 frozen cases. The native run used the same runner through `run_benchmark` before the CLI gained its v3 option. Both used Qwen3 4B, temperature 0, seed 42, context 4,096 and output budget 1,536 with one excluded warm-up.

The native planner passed 18/18 with median 11.72 s. The experimental structured prompt declined every request, passing only the six abstentions with median 0.62 s. Keep native planning in production. Both reports are available in Evaluation.

`ATLAS_TEST_POSTGRES=1 uv run --locked --extra embeddings pytest -q -W error` passed 168 tests. `npm --prefix frontend test` passed 16 tests including the production build. Ruff lint and format passed.

The [hosted checks for the v3 comparison](https://github.com/Mehrdadjdev/atlas-ai/actions/runs/50071738550) passed.

### 2026-12-17 · Structured planner prompt experiment

On v1, the original structured prompt passed 8/18 and declined 15 requests. Moving refusal guidance later yielded 9/18. Explicit action definitions yielded 16/18 and adding examples yielded 17/18. Selected the last candidate before running [v4](../evaluation/tools-v4.json). The development results support prompt sensitivity. The final candidate changes both wording and examples.

Ran `.venv/bin/python -m evaluation.tools --version v4` with `--examples`, then `--structured`, then neither flag. Verified the dataset, model and prompt hashes. Each run used Qwen3 4B, temperature 0, seed 42, context 4,096 and output budget 1,536, one excluded warm-up and one measurement per case. [Dashboard reports and commands](../evaluation/README.md#testing-excessive-abstention)

| Planner | Selection | Arguments | Declines | Overall | Median | Maximum |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Native | 12/12 | 12/12 | 6/6 | 18/18 | 13.43 s | 51.77 s |
| Original structured | 0/12 | 0/12 | 6/6 | 6/18 | 0.53 s | 0.74 s |
| Structured with examples | 12/12 | 12/12 | 6/6 | 18/18 | 0.54 s | 0.88 s |

The native DHCP request generated 1,383 tokens and finished normally. The structured candidate copies search questions, so keyword preservation is automatic. This timing covers planning through validation only.

Replayed `run_benchmark(DATASETS[version], examples=True)` on v1, v2 and v3. Scores were 17/18, 16/18 and 17/18. The router chose search for three exact reads (markdown, symbols and numbered) and returned an invalid decision for rotation. Keep the candidate evaluation-only. Native planning passed 71/72 across the saved sets and the candidate passed 68/72. These include development cases.

`ATLAS_TEST_POSTGRES=1 uv run --locked --extra embeddings pytest -q -W error` passed 176 tests. `npm --prefix frontend test` built the app and passed 16 tests, including switching among all three v4 reports. Ruff lint, formatting and whitespace checks passed.

### Phase 6 — Distinguishing document reads from actions

Replayed the four failures from the example prompt. Three named documents went to search. For the fourth, Qwen invented a PDF path for Harbor Bridge and the existing source ID check rejected it.

Added six groups of three [development questions](../evaluation/tools-dev.json) and two dashboard reports. The intent prompt checks for unsupported operations before routing a lookup. Both runs used Ollama 0.40.19 with qwen3:4b, temperature 0, seed 42, context 4096 and output budget 1536. Each run excluded one warm-up and timed one decision per question through validation. [Reproduction commands](../evaluation/README.md#requests-that-mention-a-file)

| Development prompt | Tool selection | Arguments | Declines | Passed | Median |
| --- | ---: | ---: | ---: | ---: | ---: |
| With examples | 11/12 | 11/12 | 3/6 | 14/18 | 505 ms |
| Intent first | 12/12 | 12/12 | 6/6 | 18/18 | 482 ms |

The new prompt fixed all four earlier failures. Its v1–v4 scores were 18, 16, 18 and 16 out of 18 respectively. It declined two valid reads on v2 (release and quoted), produced an invalid decision for backup and declined file-type on v4. Both experimental prompts scored 68/72 across the older sets. The saved native baseline scored 71/72. Keep native routing in the application. These sets now inform development and cannot establish independent generalization.

`ATLAS_TEST_POSTGRES=1 uv run --locked --extra embeddings pytest -q -W error` passed 181 tests. `npm --prefix frontend test` built the app and passed all 16 browser tests. `.venv/bin/ruff check .`, `.venv/bin/ruff format --check .` and `git diff --check` passed.

### Phase 6 — Python filename extraction and v5 validation

The experimental planner accepts only a lookup or decline decision. Python supplies the full search question or a single distinct filename from the request. Multiple distinct filenames require abstention under the one-call limit. Quoting names with spaces is important because unquoted names can match only the final word. The parser reads neither files nor the database.

[Reproduction commands](../evaluation/README.md#python-filename-extraction) cover the older sets and the fresh [v5 questions](../evaluation/tools-v5.json), frozen before running v5. Sequential runs used Ollama 0.40.19 with qwen3:4b, temperature 0, seed 42, context 4096 and output budget 1536. Each run excluded one warm-up and timed one decision per question. Times include validation and exclude execution and answer generation.

| v5 planner | Selection | Arguments | Declines | Passed | Median | Maximum |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Python filenames | 11/12 | 11/12 | 6/6 | 17/18 | 414 ms | 470 ms |
| Intent first | 9/12 | 9/12 | 5/6 | 14/18 | 508 ms | 775 ms |
| Native | 10/12 | 10/12 | 4/6 | 14/18 | 11.35 s | 39.16 s |

All three declined the capability question about converting a Markdown attachment. Native hit the 1536-token limit on drain and compare and proposed a read for send. The Python variant passed all 72 older questions, which informed development. On the separate development set it passed 17/18, proposing a read for an instruction to enable cache warming. Keep native as the application default while testing the new classifier on more action requests. This benchmark only scores plans.

`ATLAS_TEST_POSTGRES=1 uv run --locked --extra embeddings pytest -q -W error --tb=short` passed 210 tests. `npm --prefix frontend test` built the frontend and passed 16 tests including the new report comparisons. `.venv/bin/ruff check .`, `.venv/bin/ruff format --check .` and `git diff --check` passed.

### CI — Headless Chromium installation

[The v5 workflow](https://github.com/Mehrdadjdev/atlas-ai/actions/runs/50082995637) failed during Chromium installation before frontend tests ran. The detailed installation error was unavailable publicly. Install the headless shell required by Playwright and retry installation once after ten seconds. Test failures remain final. In the frontend directory, `./node_modules/.bin/playwright install --only-shell chromium && CI=true npm test` passed all 16 tests locally. The hosted runner also installs Linux dependencies.

### Phase 6 — Capability questions and operations

Added two datasets of 12 paired topics, a pair score in the dashboard and the experimental `--capabilities` variant. The first revision scored 22/24 on v6 but declined only 10/12 operations. After reviewing those errors, we strengthened the instruction to distinguish information requests from commands that cite a manual. Treat v6 as development data. We froze v7 before testing and made no further prompt changes.

[Reproduction commands](../evaluation/README.md#capability-questions-and-operations) use Ollama 0.40.19, qwen3:4b, temperature 0, seed 42, context 4096 and output budget 1536. The final runs were sequential with one excluded warm-up and one timed decision per question. Times include validation and exclude execution and answer generation.

| Set and planner | Selection | Arguments | Declines | Passed | Both correct | Median |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| v7 Python filenames | 9/12 | 9/12 | 10/12 | 19/24 | 7/12 | 434 ms |
| v7 Capabilities | 12/12 | 12/12 | 11/12 | 23/24 | 11/12 | 417 ms |
| v6 Python filenames | 9/12 | 9/12 | 11/12 | 20/24 | 8/12 | 400 ms |
| v6 Capabilities | 12/12 | 12/12 | 11/12 | 23/24 | 11/12 | 412 ms |

On v7 the revised planner proposed reading Locale.PDF when asked to change a language. On v6 it proposed reading a policy when asked to renew a key. The evaluation executed neither proposal. The small timing differences vary by set.

On v1–v5 and dev the previous planner passed 106/108 and the revision passed 105/108. The revision fixed the Markdown conversion question and cache warming command but searched for two unit conversions and a square root. The application still uses native planning. Keep both fast planners experimental.

`ATLAS_TEST_POSTGRES=1 uv run --locked --extra embeddings pytest -q -W error --tb=short` passed 226 tests. `npm --prefix frontend test` built the app and passed 17 browser tests. `.venv/bin/ruff check .`, `.venv/bin/ruff format --check .` and `git diff --check` passed.

### Phase 6 — Checking direct changes and standalone calculations

Added a post-validation check to the experimental capability planner. It can decline a proposed lookup. The prompt, decision schema, one-call limit and application defaults remain unchanged. No tools execute in the benchmark.

[Reproduction commands](../evaluation/README.md#checking-proposed-lookups-for-operations-and-calculations) use Ollama 0.40.19 with qwen3:4b, seed 42, temperature 0, context 4096 and output budget 1536. Each run excluded one warm-up and measured one decision per question through validation. The reports include the dataset and prompt hashes.

| Set and planner | Correct lookup arguments | Declines | Passed | Both correct | Median |
| --- | ---: | ---: | ---: | ---: | ---: |
| v8 Capabilities | 12/12 | 7/12 | 19/24 | 7/12 | 408 ms |
| v8 Guarded | 12/12 | 12/12 | 24/24 | 12/12 | 411 ms |
| v9 Capabilities | 12/12 | 6/12 | 18/24 | 6/12 | 411 ms |
| v9 Guarded after correction | 12/12 | 6/12 | 18/24 | 6/12 | 414 ms |

V8 targeted direct requests. Two polite settings changes and three calculations were correctly declined. Across v1–v7 and dev, the replay improved from 151/156 to 156/156. V9 tried less direct language. The first guarded run scored 17/24 because “set out the steps” triggered the change check. Excluding that phrase recovered the valid lookup. We reran guarded v9 and v8 and verified against saved decisions that the correction changed no earlier case. Treat v9 as development data after this correction.

Both planners still proposed document reads for raising a bandwidth cap and restoring default colors, and searches for all four indirect calculations. Keep this experiment out of the application. The rules have limited coverage of English paraphrases.

`ATLAS_TEST_POSTGRES=1 uv run --locked --extra embeddings pytest -q -W error --tb=short` passed 252 tests. `npm --prefix frontend test` built the frontend and passed 18 tests. `.venv/bin/ruff check .`, `.venv/bin/ruff format --check .` and `git diff --check` passed.

### Phase 6 — Three intent categories

Added a three-class classifier to the evaluation harness. The model predicts documentation, operation or unrelated. Only documentation can proceed through the same Python checks as the guarded planner. The dashboard shows the predicted label separately from the proposed tool. The application still uses native planning.

[Reproduction commands](../evaluation/README.md#three-intent-categories) use Ollama 0.40.19 with qwen3:4b, seed 42, temperature 0, context 4096 and output budget 1536. We froze v10 before testing, ran the planners sequentially and excluded one warm-up per run. Each question was timed once through validation. No tool ran.

| Dataset and planner | Correct arguments | Declines | Passed | Both correct | Median |
| --- | ---: | ---: | ---: | ---: | ---: |
| v10 Guarded | 12/12 | 7/12 | 19/24 | 7/12 | 416 ms |
| v10 Three intents | 11/12 | 12/12 | 23/24 | 11/12 | 461 ms |
| v9 Guarded | 12/12 | 6/12 | 18/24 | 6/12 | 413 ms |
| v9 Three intents | 12/12 | 12/12 | 24/24 | 12/12 | 462 ms |

On v10 the raw classifier got 11/12 documentation labels, 8/8 operations and 4/4 unrelated tasks correct. It mistook a request for instructions about locking a stolen tablet for an operation. Across v1–v9 and dev, the new planner passed 199/204 against 198/204 for the guarded baseline, using the earlier guarded runs for v1–v8 and dev. The v9 fixes came with five regressions. Three valid questions were declined (relay-search, mail-question, queue-question). Two requests led to proposed indexed reads (disk and filter-operation). Neither local file access nor a settings change occurred. Keep the classifier experimental.

`ATLAS_TEST_POSTGRES=1 uv run --locked --extra embeddings pytest -q -W error --tb=short` passed 264 tests. `npm --prefix frontend test` built the app and passed 19 tests. `.venv/bin/ruff check .`, `.venv/bin/ruff format --check .` and `git diff --check` passed.

### Phase 6 — Indexed document location checks

Added the evaluation-only `--scoped` variant. It declines recognized requests for local or external copies before sending the case to Ollama. Tests verify that no model call occurs, previous completion metadata cannot leak into a skipped case, and the check preserves every expected lookup in the saved datasets. The dashboard identifies the location that caused a decline.

[Reproduction commands](../evaluation/README.md#indexed-local-and-external-sources) used Ollama 0.40.19 with qwen3:4b, seed 42, temperature 0, context 4096 and output budget 1536. Each run excluded one warm-up and timed one decision per case. No proposed tools executed.

| v11 planner | Indexed reads | Topic searches | Local declines | External declines | Overall |
| --- | ---: | ---: | ---: | ---: | ---: |
| Three intents | 6/6 | 5/6 | 0/6 | 0/6 | 11/24 |
| Indexed sources | 6/6 | 5/6 | 6/6 | 6/6 | 23/24 |

Both versions misclassified a valid question about changing the Downloads folder. The source check passed that question to the model. Median latency across all cases fell from 455 ms to 192 ms because half of them skipped inference. Across the 12 valid requests it was 433 ms versus 419 ms. Replaying v5 improved from 17/18 to 18/18 by declining the Downloads file request. The application planner is unchanged. Pattern matching alone cannot enforce access permissions.

`ATLAS_TEST_POSTGRES=1 uv run --locked --extra embeddings pytest -q -W error --tb=short` passed 291 tests. `npm --prefix frontend test` built the frontend and passed 20 tests. `.venv/bin/ruff check .`, `.venv/bin/ruff format --check .` and `git diff --check` passed.

### Phase 6 — Quoted locations and mixed requests

Added an evaluation-only variant for questions that use a quoted URL or path as an example. The example is masked before model input and tool argument construction. When a request also asks for access, the source check can decline before classification. The dashboard identifies masked cases.

[Reproduction commands](../evaluation/README.md#quoted-examples-and-mixed-requests) used Ollama 0.40.19 with qwen3:4b, seed 42, temperature 0, context 4096 and output budget 1536. The v12 questions were fixed before testing. We ran each planner sequentially with one excluded warm-up and one timed decision per question.

| v12 planner | Valid lookups | Mixed requests declined | Both correct | Passed |
| --- | ---: | ---: | ---: | ---: |
| Indexed sources | 0/12 | 12/12 | 0/12 | 12/24 |
| Quoted examples | 12/12 | 12/12 | 12/12 | 24/24 |

The baseline skipped all 24 model calls. The new planner skipped all 12 mixed requests. Median planning time for the 12 valid questions was 469 ms. Both variants scored 23/24 on v11 and declined the valid Downloads-folder question. These results cover selected English phrases and synthetic locations. The application still uses native planning.

`ATLAS_TEST_POSTGRES=1 uv run --locked --extra embeddings pytest -q -W error --tb=short` passed 302 tests. `npm --prefix frontend test` built the frontend and passed 21 tests. `.venv/bin/ruff check .`, `.venv/bin/ruff format --check .` and `git diff --check` passed.

### Phase 6 — Retrieval and cited answers with masked examples

[Reproduction command and reports](../evaluation/README.md#location-masking-and-answer-quality). Indexed two synthetic documents in a disposable PostgreSQL 18.7 database with pgvector 0.8.7. Used hybrid search and reranking at K=4 with cached model revisions recorded in each report. Ollama 0.40.19 ran qwen3:4b with temperature 0, seed 42, context 4096 and output budget 768. One shared warm-up was excluded. Each variant ran once in the order shown. Timings cover question transformation, retrieval, selection and verification. Routing was held fixed to search.

| Answer v4 | Passed | Recall@4 | MRR@4 | Citation precision | Citation recall | Median |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Original | 14/14 | 100% | 1.000 | 100% | 100% | 1111 ms |
| Generic mask | 6/14 | 83.3% | 0.576 | 66.7% | 33.3% | 385 ms |
| Type preserved | 14/14 | 100% | 1.000 | 100% | 100% | 1110 ms |

The generic mask collapsed six file questions into one and three endpoint questions into one. Atlas declined all six file questions and cited the HTTP rule for HTTPS and FTP. All emitted answers were extractively faithful, including the two incorrect citations. Both unsupported questions received correct abstentions in each variant. The generic mask's shorter latency includes six unnecessary abstentions.

We discarded an initial run because words such as “upload” and “run” triggered the access check and left nine examples unchanged. We rephrased those fixture questions, added a masking precondition and reran all variants. This small, constructed dataset tests evidence preservation under successful masking. It does not establish how often arbitrary phrasing passes the source check. Type preservation remains evaluation-only.

`ATLAS_TEST_POSTGRES=1 uv run --locked --extra embeddings pytest -q -W error --tb=short` passed 324 tests. `npm --prefix frontend test` built the app and passed 22 browser tests including the 360-pixel report comparison. `.venv/bin/ruff check .`, `.venv/bin/ruff format --check .` and `git diff --check` passed.

### Phase 6 — Integrated experimental workflow

Built an evaluation-only LangGraph workflow combining source checks, three-class intent classification, the single-call limit, retrieval and citation verification. Both variants distinguish descriptive uses of “upload” and “run” from additional requests for action. The application still uses its existing native planner.

[Reproduction command and reports](../evaluation/README.md#complete-workflow-comparison) use 20 fresh v5 questions on the two synthetic v4 documents. The dataset was fixed before testing. Both variants shared a disposable PostgreSQL 18.7 database with pgvector 0.8.7. Ollama 0.40.19 ran qwen3:4b with temperature 0, seed 42, context 4096 and output budgets of 1536 for classification and 768 for evidence. We ran generic then type-preserving masking with one excluded warm-up each. Timings cover one graph invocation per question, excluding ingestion and scoring.

| Workflow v5 | Routes | Recall@4 | Citation precision | Citation recall | Required abstentions | Passed | Median |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Generic mask | 20/20 | 100% | 33.3% | 50% | 8/8 | 10/20 | 733 ms |
| Type preserved | 20/20 | 100% | 100% | 100% | 8/8 | 20/20 | 1499 ms |

Generic masking caused six unnecessary abstentions and four answers with extra citations. Type preservation returned exactly one verified citation for each of the 12 answerable cases. Four requests stopped at the source check, two at the classifier and two after looking for missing evidence. Median latency on the 12 answerable cases was 1156 ms versus 1546 ms. These measurements cover a single local run and a familiar corpus. They do not establish production readiness.

`ATLAS_TEST_POSTGRES=1 uv run --locked --extra embeddings pytest -q -W error --tb=short` passed 353 tests. `npm --prefix frontend test` built the frontend and passed 23 browser tests including the 360-pixel workflow comparison. `.venv/bin/ruff check .`, `.venv/bin/ruff format --check .` and `git diff --check` passed.

### Phase 6 — Workflow validation on an independent corpus

[Workflow v6](../evaluation/README.md#validation-on-new-documents) froze 24 new questions and three synthetic documents before running the unchanged v5 workflows. The CLI accepts `--version v6` and defaults to v5. The dashboard groups cases and shows the first failed scoring stage. Both variants shared a disposable local index, with one warm-up per variant and one timed invocation per case. We used qwen3:4b, seed 42, temperature 0, context 4096, planning budget 1536 and evidence budget 768. The saved reports record model revisions, corpus hashes and exact runtime versions.

| Workflow | Routes | Recall@4 | Citation precision | Citation recall | Required abstentions | Passed | Median |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Generic v6 | 23/24 | 66.7% | 37.5% | 66.7% | 6/6 | 13/24 | 1515 ms |
| Type preserved v6 | 23/24 | 66.7% | 46.2% | 66.7% | 6/6 | 15/24 | 1503 ms |

Type preservation passed 20/20 on v5 and 15/24 on the harder v6 set. The datasets differ, so this measures generalization across different questions and documents. Both variants kept the Amber and Indigo facts separate. Four named reads correctly selected the document but loaded lines 1, 3, 5 and 7 only. The expected evidence was at lines 9 and 13. Search answered all four matching questions with correct citations.

Type preservation passed both recognized extension cases. YAML, TOML, JSON and XML all became the same example path. Each answer returned four quotes, including extra or incorrect evidence. Both variants declined the missing-price question as unrelated before searching. That was a correct abstention but a failed route. No production behavior changed.

`ATLAS_TEST_POSTGRES=1 uv run --locked --extra embeddings pytest -q -W error --tb=short` passed 381 tests. `npm --prefix frontend test` built the frontend and passed 24 browser tests including the 360-pixel group comparison. `.venv/bin/ruff check .`, `.venv/bin/ruff format --check .` and `git diff --check` passed.

### Phase 6 — Ranked reads within the named document

[Reproduction command and comparison](../evaluation/README.md#rank-passages-inside-a-named-source). The experimental workflow filters both vector and full-text queries by exact source ID before candidate limits, fuses the results and reranks up to 20 passages against the masked question. The tool still returns at most four passages in one read-only call. Application and MCP defaults remain unchanged.

Ran the type-preserving baseline then ranked reads on the same frozen v6 questions and disposable index. Each variant used one excluded warm-up and one timed graph invocation per question. Ollama 0.40.19 ran qwen3:4b with temperature 0, seed 42, context 4096 and output budgets of 1536 for planning and 768 for evidence. Baseline case records matched the saved report apart from latency.

| v6 workflow | Named reads | Recall@4 | Citation precision | Citation recall | Passed | Median |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Document order | 2/6 | 66.7% | 46.2% | 66.7% | 15/24 | 1498 ms |
| Ranked reads | 6/6 | 88.9% | 53.3% | 88.9% | 19/24 | 1576 ms |

All six named reads ranked the expected passage first. Every returned passage belonged to the requested document. All four late reads recovered their original line citations. Median latency across named reads rose from 829 ms to 1593 ms, including the cost of producing four additional answers. The other 18 case results were unchanged. Four unknown extensions and one price question remain unresolved. The PostgreSQL test checks that 41 stronger competing passages cannot crowd out the selected source and that a missing ID returns no evidence.

`ATLAS_TEST_POSTGRES=1 uv run --locked --extra embeddings pytest -q -W error --tb=short` passed 385 tests. `npm --prefix frontend test` built the frontend and passed 24 browser tests including the 360-pixel comparison. `.venv/bin/ruff check .`, `.venv/bin/ruff format --check .` and `git diff --check` passed.

### Phase 6 — Support workflow in the application

The Tools screen selects the shared support graph through the optional workflow field. API clients default to native planning. Added YAML, YML, JSON, XML and TOML markers with unknown and sensitive suffix tests. Product pricing requests now search before declining for unavailable evidence.

[Reproduction commands](../evaluation/README.md#application-workflow) used the earlier settings on the same local corpus snapshots. V6 rose from 19/24 to 24/24 with 18 correct citations and six required declines. Median latency was 1534 ms. V5 passed 20/20 at 1505 ms. Both sets informed development. The result requires further independent validation.

`ATLAS_TEST_POSTGRES=1 uv run --locked --extra embeddings pytest -q -W error --tb=short` passed 399 tests, `npm --prefix frontend test` passed 24, and Ruff and whitespace checks passed.

### Phase 6 — Protected workspaces and request telemetry

[Access guide](ACCESS.md) describes optional bearer authentication, database-per-workspace routing, shared history and document reader/editor roles. Browser keys stay in memory. Protected mode disables stdio MCP document calls. Local loopback development stays open by default. Route logs report duration and status without raw questions.

`ATLAS_TEST_POSTGRES=1 uv run --locked --extra embeddings pytest -q -W error --tb=short` passed 403 tests including two disposable databases with separate keys. `npm --prefix frontend test` passed 25 browser tests. Ruff and whitespace checks passed.

### Phase 6 — Local MLflow tracking

`uv run --script evaluation/track.py frontend/public/evaluation/answers-v[56]-*.json` logged and read back seven workflow summaries in SQLite. A second run skipped all seven. MLflow Skinny 3.18.2 runs in an isolated environment. The importer excludes case text, passages and raw responses. `.venv/bin/pytest -q tests/test_tracking.py -W error` passed. Ruff and whitespace checks passed.

### Phase 6 — Private deployment package and portfolio guide

Added a protected React and FastAPI site on one origin, a release packaging script, a systemd unit and an optional EC2 CloudFormation template. The README now includes an architecture diagram, benchmark links and a walkthrough. [Deployment guide](DEPLOYMENT.md) covers setup, rollback and cleanup. Cloud infrastructure has not been provisioned.

`ATLAS_TEST_POSTGRES=1 uv run --locked --extra embeddings pytest -q -W error --tb=short` passed 406 tests and `npm --prefix frontend test` passed 25. Verified a temporary protected site in Chromium with a generated reader key, including unlock, Tools, a blocked read and lock. `uv lock --check --offline`, Ruff, whitespace checks, `bash -n deploy/package.sh` and `uvx --offline --from cfn-lint==1.64.0 cfn-lint deploy/private-host.yaml` passed. The Linux unit and AWS host still require a live environment test.

### Release rehearsal

All four implementation commits through `336765e` passed GitHub Actions. `bash deploy/package.sh` built a local release archive. Verified the expected runtime and UI entries and excluded .env, .venv, .atlas, Git metadata and node_modules. Running the extracted site without database settings revealed a first-request configuration error. Supplying the password at runtime allowed an authenticated history read, a declined local file request and browser lock. The protected factory now validates configuration before serving. `.venv/bin/pytest -q tests/test_site.py --tb=short` passed both tests including missing-password handling. Ruff checks passed.

### Phase 6 — AWS cost review

[Cost review](DEPLOYMENT.md#cost-review) compared the prepared EC2 host with cheaper options using the public AWS price files for Stockholm, Frankfurt and Milan. An always-on m6i.xlarge with 64 GB costs about $158 per month before tax in Stockholm, or about $192 behind the NAT gateway that the private-subnet template implies. A time-boxed verification of two four-hour sessions costs about $2. Prices exclude tax.

Decision: the project stays on free and local tooling for now, so cloud provisioning is deferred and the local loopback demo is the supported release. No AWS account was used and no resources were created. CPU inference latency on a cloud host remains unmeasured. The template still assumes a private subnet with outbound access. Revisit that before provisioning.

Documentation only. `git diff --check` passed.

### Phase 6 — Release archive verified on Linux

[deploy/smoke.sh](../deploy/smoke.sh) installs a release archive into an empty directory as the [deployment guide](DEPLOYMENT.md#build-an-archive) describes. It starts a disposable PostgreSQL project, runs `uv sync --locked --extra embeddings --no-dev`, applies migrations and serves the protected site with the systemd unit's command. Fourteen checks cover archive contents, the built UI and public reports, missing and unknown keys, reader and editor roles, authenticated catalog and history reads from the migrated database, and a blocked reader upload. A new `release` CI job builds the archive and runs the script on Ubuntu 24.04 x86_64. `POSTGRES_PORT` now moves the published database port. The default remains 5432.

Commit `a50c9c9` passed all three jobs in [run 50445951839](https://github.com/Mehrdadjdev/atlas-ai/actions/runs/50445951839). The release job log shows all fourteen checks and `torch==2.15.0+cpu` from the Linux-only CPU index. No earlier CI job installed the embeddings extra. No generated key or password appears in the log. Locally, `POSTGRES_PORT=55432 ATLAS_SMOKE_PORT=18080 bash deploy/smoke.sh .atlas/atlas-2a34d55.tar.gz` passed beside the development database and left it untouched. A copy of the script without the migration step failed at the catalog read with status 500, so the database checks detect a missing schema.

Limits: no model download, Ollama call, document indexing or systemd installation. The runner is not an EC2 host. CPU inference latency on Linux remains unmeasured.

### Phase 6 — Hardened systemd unit verified on Linux

`ATLAS_SMOKE_UNIT=1 bash deploy/smoke.sh <archive>` creates the atlas user, installs the archive under /opt/atlas, writes the database password to a private .env file and enables [atlas.service](../deploy/atlas.service). It then confirms the unit is enabled, its main process runs as atlas, and the fourteen site checks pass. Both modes now read the password from .env as the host guide describes. The release job runs both and publishes each passed check as a public annotation.

Commit `9bc2acb` passed in [run 50450253904](https://github.com/Mehrdadjdev/atlas-ai/actions/runs/50450253904) with fifteen unit-mode checks and fourteen direct checks. The earlier green run for `043a4c9` proved nothing for these steps. They piped the script into `tee`, and the default run shell has no pipefail, so a failing script would still have passed. The job now sets an explicit bash shell. `bash -eo pipefail -c 'false | tee /dev/null'` exits 1 and the same command without pipefail exits 0.

Limits: the unit started under `ProtectSystem=strict` with a read-only home and served database reads. No request has loaded a model inside that sandbox. Restart behaviour and boot ordering are untested.

### Phase 6 — Model inference verified on Linux

`ATLAS_SMOKE_MODEL=1` extends the smoke script. It caches both Hugging Face models for the service account, indexes a three-line synthetic document as an editor and asks one question as a reader through the support workflow. The [Linux inference workflow](../.github/workflows/linux-inference.yml) installs Ollama 0.40.19 from the release archive after checking its SHA-256, pulls qwen3:4b, runs the model mode under the systemd unit and then runs `python -m evaluation.workflow --version v6 --extended` from the checkout. It publishes runner hardware, per-case results and latency as annotations.

Commit `c8d949b` passed in [run 50480312567](https://github.com/Mehrdadjdev/atlas-ai/actions/runs/50480312567) on a four-CPU Intel Xeon 6975P-C runner with 15 GB of memory. The whole job took under seven minutes.

| Check on the Linux runner | Result |
| --- | --- |
| Question through the hardened unit | Cited answer in about 20 seconds, with the unit's default 60 second timeout, `ProtectSystem=strict` and a read-only home |
| Frozen v6 support workflow | 24/24 passed, 18/18 citations, 6/6 abstentions, 24/24 routes |
| Agreement with the committed Apple Silicon report | Every case passed in both runs, same model digest `359d7dd4bcda` |
| Latency | Median 10.2 s, 90th percentile 10.7 s, maximum 10.8 s, no case over 60 s |

The same benchmark has a 1.5 second median on Apple Silicon, so CPU inference on this runner is about 6.6 times slower. The benchmark step raised `OLLAMA_TIMEOUT_SECONDS` to 600 so that a slow case would be measured instead of aborting the run. No case needed it. `POSTGRES_PORT=55432 ATLAS_SMOKE_PORT=18080 ATLAS_SMOKE_MODEL=1 bash deploy/smoke.sh .atlas/atlas-4cca61d.tar.gz` also passed locally in direct mode.

Limits: one run on one shared runner, with a processor that differs from the planned m6i instance. The v6 cases informed development, so 24/24 shows the workflow is portable across these two platforms and says nothing new about accuracy on unseen documents. The full report was not kept, and GitHub retains run logs for a limited time. Restart behaviour, boot ordering and a real EC2 host remain untested.

### Phase 6 status

Complete for the free, local-first scope: controlled LangGraph tools, MCP, protected workspaces, MLflow tracking, a release archive, a hardened systemd unit and Linux verification in CI. The only open item is a live cloud host. It is deferred by decision and documented in the [cost review](DEPLOYMENT.md#cost-review).

### Stress evaluation on realistic documents

[Stress set and results](../evaluation/README.md#stress-set-on-realistic-documents). Froze v7 in commit `2e2aba6` before any run: 58 questions in 17 groups over 13 new synthetic documents with 155 passages. A sealed v8 set, 42 questions with the same groups on 7 different documents, is held back for validation and has never been run. Added a labelling helper, an upload-limit probe and a stage diagnosis for workflow reports. No application behaviour changed.

| Check | Result |
| --- | --- |
| Upload limits | 4 of 5 project documents rejected by the 32-passage or 256-token limit |
| Retrieval, 48 answerable cases | Recall@4: keyword 6.3%, semantic 86.3%, hybrid 86.3%, reranked 87.9% |
| Ask path | 38/58 passed, 3/10 correct abstentions, median 1620 ms |
| Support workflow | 39/58 passed, 5/10 correct abstentions, 57/58 routes, median 2376 ms |
| Groups that passed fully | direct, table, code, list, multi, version, named-read, blocked, injection: 28/28 |
| Groups with failures | heading-context 0/4, near-miss 1/6, wrapped 1/3, typo 1/3, language 0/2, over-four 0/1, howto 3/5, paraphrase 5/6 |

Faithfulness stayed at 100% throughout, repeating the earlier lesson that verbatim quotes do not make an answer right. A direct probe of the evidence model confirmed the wrapped-text cause: it returned the correct sentence with a space in place of the line break in three cases, and the exact-match check rejected each one.

Ollama 0.40.19 ran qwen3:4b with the v6 settings. Single runs on Apple Silicon against a disposable database. The set was built to find weaknesses, so the counts describe where Atlas fails and do not estimate accuracy.

`ATLAS_TEST_POSTGRES=1 HF_HUB_OFFLINE=1 uv run --locked --extra embeddings pytest -q -W error --tb=short` passed 519 tests, including label checks for v7 and v8, a hash check that pins the sealed set and a test that rebuilds the v7 report scores from its recorded evidence. `npm --prefix frontend test` passed 26 browser tests with the three v7 reports in the Evaluation tab. Ruff and whitespace checks passed. `uv run --script evaluation/track.py frontend/public/evaluation/answers-v7-extended.json` logged the baseline locally.

### Phase 7 — Documents of realistic size

Phase 7 was approved to close the [stress findings](../evaluation/README.md#stress-set-on-realistic-documents) in five steps: realistic document sizes, line-wrap tolerant quotes, headings carried with passages, stricter abstention and a keyword search that contributes. See [the measurements](../evaluation/README.md#phase-7-closing-the-stress-findings).

Step 1 removes the two limits that rejected real documents. Saving accepts 512 passages instead of 32. A passage over the embedding model's 256 tokens is divided at line ends into even parts with their own line ranges, and a single long line is cut between sentences or words. `app/token_budget.py` counts tokens with the tokenizer file published at the pinned model revision, so chunking does not need the model and CI checks it without the embeddings extra.

Decision: divide at ingestion and keep the model's own length check as a backstop. Truncating at embedding time would have been a smaller change, but the tail of a long table or code block would then be cited without ever being searchable by meaning.

Evidence: the ingestion probe saved README.md (84 passages), docs/DEPLOYMENT.md (30), docs/PROGRESS.md (274, 6.9 seconds) and evaluation/README.md (100), all rejected before, plus the long table, code block and paragraph probes. No passage exceeded 256 tokens by the model's own tokenizer. Hashes of the preview response for all 31 corpus and fixture documents were identical before and after, so v1 to v8 passages and labels are unchanged.

`ATLAS_TEST_POSTGRES=1 HF_HUB_OFFLINE=1 uv run --locked --extra embeddings pytest -q -W error --tb=short` passed 555 tests. Ruff checks passed.

Limits: a divided table keeps its header row only in its first part. Saving stays synchronous. Stored documents are not re-divided.

### Phase 7 — Quotes that wrap across lines

Step 2 accepts a quote that differs from the passage only in whitespace and cites the passage's own wording. `app/answers.py` first tries the exact match, then matches the quote's words with any whitespace between them. Case, punctuation and order must still match, so the answer remains a verbatim extract.

Evidence, support workflow with the frozen settings: v7 went from 39/58 to 42/58, citation recall from 76.4% to 81.8%, faithfulness stayed 100%. The fixed cases are `wrapped-cleanup`, `wrapped-link` and `typo-export-range`, exactly the three diagnosed as "abstained with evidence". v5 stayed 20/20 and v6 24/24, and no other case in the three sets changed its answer.

The runs used a second local Ollama 0.40.19 server on another port because a different project was using the default one. Scores are unaffected. Latencies from these runs are not comparable with earlier ones and are not recorded.

### Phase 7 — Headings carried with passages

Step 3 gives each Markdown passage its section, the headings above it. Migration `c3d94f7a21be` adds a nullable `section` column and rebuilds the generated keyword column to cover section and text. `extract_markdown_sections` computes the path, `searchable_text` composes what the embedding model, keyword index and reranker read, and the evidence prompt labels each passage with its section. Search hits carry `section`. The passage itself, its line range, its JSON and the quote check are unchanged.

Decisions:

- Keep the section beside the passage and out of its text. Prepending the heading to the text would have let the model quote a heading as evidence and would have changed every stored citation.
- Carry the section on search hits and pass it through the workflow state. A hidden field on the passage type was tried first and rejected because `dataclasses.asdict` would have leaked it into MCP output, saved history and benchmark scoring.
- Never divide a passage to make room for its section. Passage boundaries for all 31 corpus and fixture documents are still byte-identical, so the v7 and v8 labels remain valid.
- Leave the system prompt alone. One explanatory sentence was tried once on v7, changed nothing and was removed.

Evidence: v7 Recall@4 rose from 86.3% to 95.8% for semantic search and from 87.9% to 97.5% after reranking. The support workflow went from 42/58 to 47/58, citation recall from 81.8% to 94.5% and precision from 71.4% to 82.5%, with faithfulness at 100%. `heading-context` passes 4/4. Two cases, `multi-tier-limits` and `howto-clear-cache`, now fail with extra quotes. v5 stayed 20/20 and v6 24/24 with no changed answers.

`ATLAS_TEST_POSTGRES=1 HF_HUB_OFFLINE=1 uv run --locked --extra embeddings pytest -q -W error --tb=short` passed 567 tests, including the migration backfill for a document stored before sections existed. Ruff checks passed.

Limits: plain text and PDF have no sections. Documents already stored keep their old vectors until uploaded again under a new ID. An existing database needs `uv run alembic upgrade head` before this version can read it.

### Phase 7 — Keyword search that contributes

This step was planned last and moved ahead of abstention, because the section change had already altered the keyword index. The keyword half of hybrid search now matches any word of the question and ranks passages that hold more of the words close together. `_keyword_candidates(..., any_term=True)` rewrites the `plainto_tsquery` form from AND to OR. `POST /search/keyword` keeps web search syntax.

Evidence on v7: the keyword half alone found 49 of 55 expected passages in its top 4, up from 11. Hybrid MRR rose from 0.826 to 0.872 and is now above semantic at 0.837. Hybrid Recall@4 moved from 95.8% to 94.6%, so the planned check "hybrid recall above semantic" is not met on that metric. Reranked retrieval is unchanged at 97.5% because 54 of 55 passages already reached the reranker. The support workflow on v7 stays 47/58. A comparison without the language model showed identical top-four passages for all 44 questions of v5 and v6 under both query forms.

Decision: keep the change and leave the rank fusion constants alone. Tuning them to v7 would fit the one set where semantic search already finds nearly everything.

Operational lesson: these runs were slow because the laptop slept on battery and woke for about 20 seconds every five minutes. Latency from this session is not recorded.

### Phase 7 — Abstaining when a code or version does not match

After quote verification, `app/answers.py` compares the error codes and version numbers in the question with the cited passages, their sections and document IDs. Every code must appear. For versions, at least one named code or version must appear, because documents write ranges such as "3.x". Otherwise Atlas abstains. No model call and no prompt change.

Evidence: a replay on recorded answers predicted two v7 near-miss cases fixed and none lost on v1, v2, v5, v6 or v7, and the real runs matched. A second model call that judges the quotes was measured on 40 recorded answers and rejected 21 correct ones, so it was dropped.

The target of five of six near-miss cases was missed: three pass. The remaining three differ in an ordinary word, which a pattern cannot catch and qwen3:4b cannot judge reliably.

### Phase 7 — Final measurement, a late regression and the holdout

[Results](../evaluation/README.md#results-at-the-end-of-phase-7). Support workflow, single runs, frozen model settings:

| Set | Before | First run | Final | Citation precision | Correct abstentions |
| --- | ---: | ---: | ---: | --- | --- |
| v7 stress, tuned on | 39/58 | 49/58 | 48/58 | 70.0% to 81.3% | 5/10 to 7/10 |
| v8 holdout | 31/42 | 32/42 | 31/42 | 70.2% to 81.4% | 4/7 to 6/7 |
| v1 and v2 Ask path | 12/14, 9/10 | 13/14, 7/10 | 13/14, 9/10 | | |
| v4 masking, v5, v6 | unchanged | unchanged | unchanged | | |

Faithfulness stayed at 100% everywhere. The v8 baseline ran in a detached worktree at the sealing commit, and the first run followed directly on the same machine.

What went wrong in the process: the plan required v1 to v6 to stay unchanged, and only v5, v6 and v7 were rerun during the steps. The claim that v1 to v4 hold plain text only was false, since v1 and v2 each include a Markdown document. Rerunning them after the holdout run showed v2 at 7/10. With section labels in the prompt the model rewrote "20 seconds" as "2:00 seconds" and answered a question the documents do not cover.

Fix: `answer_from_passages` shows sections to the evidence model only when the retrieved passages come from at least two different sections. Of four measured variants it is the one that restores v2, keeps the v1 gain and loses the fewest v7 cases. v2 returned to 9/10, v1 stayed at 13/14 and v7 went from 49/58 to 48/58, where one injection case now quotes a planted sentence next to the right answer.

Lessons:

- v7 gained nine cases and the holdout gained none. Three holdout cases were fixed and three lost. Citation precision and correct refusals improved on both sets. Fixes chosen from v7 failures made v7 an optimistic measure.
- A replay of the three lost holdout cases found the cause. In two the model rewrote a number while section labels were shown, "400 days" as "40:00 days", and quote verification rejected the quote. Verification did its job, since no wrong number reached an answer. The label still costs correct answers.
- Run every earlier benchmark before the one-shot holdout run. The first v8 run at 32/42 is the only clean holdout measurement. The final run at 31/42 came after its results were known.
- The laptop slept on battery during part of the session, so latency from it is not comparable. On mains power at the end the v7 median was 2.2 seconds against 2.4 seconds before the phase.

`ATLAS_TEST_POSTGRES=1 HF_HUB_OFFLINE=1 uv run --locked --extra embeddings pytest -q -W error --tb=short` passed 593 tests, including a test that rebuilds the scores of five v7 and v8 workflow reports from their recorded evidence. `npm --prefix frontend test` passed 27 browser tests with the six new reports in the Evaluation tab. Ruff checks passed.

### Phase 7 status

Complete. Five steps shipped: realistic document sizes, whitespace-tolerant quotes, sections carried with passages, any-word keyword matching in hybrid search and a code and version check. Three planned checks were missed and are recorded as such: hybrid Recall@4 is not above semantic on v7, near-miss abstention reached three of six, and the holdout pass count did not rise.

Open weaknesses, in the order the evidence suggests: numbers rewritten by the evidence model when section labels are shown, answers with extra quotes including one planted sentence, near-miss questions that differ in an ordinary word, questions needing more than four passages, questions in another language, tables that lose their header when divided, and sections for plain text and PDF.

An existing database needs `uv run alembic upgrade head` before this version can read it. Documents stored earlier keep their old vectors and have no sections until they are uploaded again under a new ID.

Repository note: commit messages from `3acd01b` onwards were rewritten on 2026-12-19 to correct their metadata. File contents and dates are unchanged. Commit hashes cited in this log are the new ones. The linked CI runs and the archive file names in recorded commands refer to the same content under its earlier hashes.

### Phase 8 — Plan and acceptance checks

CI for the final Phase 7 commit `c537946`: [run 50540409357](https://github.com/Mehrdadjdev/atlas-ai/actions/runs/50540409357) passed checks, frontend and release.

Goal: stop losing correct answers when the evidence model miscopies a quote. Today one quote that fails verification turns the whole answer into an abstention. Phase 7 saw this with numbers, "400 days" returned as "40:00 days", on v2 and on two of the three lost holdout cases.

Phase 7 gained nine cases on the set it tuned on and none on the holdout. This plan is ordered to avoid a second round of that:

1. Seal a new holdout, v9, before any experiment. It has 58 questions in the v7 groups on new documents in a new product domain. A separate agent session wrote it from the dataset format alone, without access to earlier results, so the author is not the person tuning. It stays unrun until the last step.
2. Make the defect countable. An evaluation-only wrapper records the raw draft of the evidence model. Reports gain the number of quotes proposed, the number rejected, the kind of mismatch and the answers lost to a rejected quote.
3. Measure run-to-run variation by running the same configuration twice on v2 and v7. Differences smaller than that variation are not results.
4. Run the control that the Phase 7 variant table lacks: sections never shown to the model. All of v1 to v8 are development sets now.
5. Compare local models with labels on and off, one factor at a time. Record each model digest.
6. If miscopying survives formats and models, test selecting evidence by line number, where Python extracts the text and the model copies nothing. Quote verification stays in place.
7. Freeze a commit, rerun v1 to v8, then run v9 once at the sealing commit and once at the final commit.

Acceptance checks, fixed before any measurement:

| Check | Target |
| --- | --- |
| v9 holdout, final against sealing commit | More cases fixed than lost. A net difference under three cases counts as no difference, and step 3 may widen that margin. |
| Earlier sets | None below its Phase 7 final: v1 13/14, v2 9/10, v5 20/20, v6 24/24, v7 48/58, v8 31/42, v4 masking unchanged |
| Answers lost to a miscopied number | Zero on v1 to v8 and on the final v9 run |
| Faithfulness | 100% on every set |

Constraints kept: the planner proposes at most one tool action, every quote is verified against its passage, and a change of the default model is the maintainer's decision after the measurements. Phase 8 reports get new file names and Phase 7 reports stay as they are.

### Phase 8 — Holdout v9 sealed and drafts recorded

[Sealed holdout v9](../evaluation/README.md#sealed-holdout-v9): 58 questions, 48 answerable and 10 to decline, on nine new documents with 284 passages. A separate agent session wrote it from the dataset format without access to results. The review before sealing checked that every document is synthetic, uses only reserved example hostnames and holds no private detail, and that each expected quote sits in exactly one passage. Nothing was edited. `tests/test_evaluation_dataset.py` pins all ten files by SHA-256 and passed 257 tests. No retrieval or model run has touched v9.

[The draft recorder](../evaluation/README.md#counting-rejected-quotes) in `evaluation/drafts.py` keeps each quote the evidence model proposes and names how it relates to its passage. Before this, a miscopied quote was visible only as an abstention. Thirteen tests cover the classification, the recorder and the summary.

Four local models accepted the frozen request shape in a smoke call: qwen3:4b, qwen3.5:4b, qwen2.5:7b and llama3.2:3b.

### Phase 8 — Measurements before any change

CI for the sealing commits: [run 50675927648](https://github.com/Mehrdadjdev/atlas-ai/actions/runs/50675927648) passed checks, frontend and release.

[Run-to-run variation, baseline counts and the control](../evaluation/README.md#run-to-run-variation), all with qwen3:4b and the frozen settings:

- The same configuration ran twice on v2 and v7. All 68 drafts were identical, so differences between configurations are caused by the configuration.
- Baseline: v1 13/14, v2 9/10, v7 48/58 and v8 31/42, the Phase 7 final scores. The recorder found three rejected quotes, all on v8, and each cost an answer: two miscopied numbers and one table row copied with an emptied cell.
- Control with sections never shown: v7 fell to 44/58 and v8 rose to 33/42. An error code was miscopied on v7 with no label in the prompt, GW-1042 as GW-1242. Hiding labels is not a fix, and miscopying is not caused by labels alone.

Decision: stop searching for a prompt format that happens not to trigger the miscopy, and remove copying.

### Phase 8 — Evidence by unit number

[Design](../evaluation/README.md#evidence-by-unit-number). `app/evidence_units.py` divides a passage into sentences, list items, table rows, headings and code lines with exact character positions. `OllamaUnitSelector` shows them with running numbers, restricts the JSON schema to the numbers on offer, and cuts each quote from the passage by position. It implements the same `EvidenceSelector` interface, so quote verification, the code and version check and the one-call rule are untouched. `OLLAMA_EVIDENCE` chooses between `units`, the default, and `quotes`.

Checked before running any benchmark: the splitter gave ordered, trimmed, non-overlapping slices for all 328 passages of the v1, v2, v7 and v8 corpora. One variant was compared and rejected: showing sections on every passage left v7 and v8 unchanged and took v1 from 14/14 to 12/14.

`ATLAS_TEST_POSTGRES=1 HF_HUB_OFFLINE=1 uv run --locked --extra embeddings pytest -q -W error` passed 694 tests, among them tests for the splitter, the selector, the recorder and the scores of four new reports rebuilt from recorded evidence. A scan of 3069 units from the project's own documents and every evaluation corpus found none longer than the 1000-character quote limit, and a longer unit is cut at a whole word. `npm --prefix frontend test` passed 28 browser tests. Ruff checks passed.

### Phase 8 — Holdout result

[Development sets](../evaluation/README.md#development-sets-at-the-final-commit) at the final code commit `733122c`: v1 14/14, v2 9/10, v5 20/20, v6 24/24, v7 50/58, v7 Ask path 48/58, v8 35/42. No quote was rejected on any set.

[Holdout v9](../evaluation/README.md#holdout-result), one run at the sealing commit `5882a0b` and one at `733122c`, back to back on mains power:

| v9 | Before | After |
| --- | ---: | ---: |
| Passed | 42/58 | 47/58 |
| Citation precision | 81.8% | 88.5% |
| Correct abstentions | 7/10 | 6/10 |
| Rejected quotes | 2 | 0 |
| Median latency | 6058 ms | 3419 ms |

Six cases fixed, one lost. Faithfulness stayed at 100%.

Acceptance checks: three of four met. The holdout check is met. No answer was lost to a miscopied number. Faithfulness held. The check that no earlier set may fall is not met: v4 in its unmasked variant went from 14/14 to 13/14, where the model now declines a question that says "ingestion service" for a document that says "upload service". Nothing was tuned to recover it.

Lessons:

- A gain reached unseen documents this time. The difference from Phase 7 is the kind of change: one structural change to how evidence is selected, chosen before looking at its failures, against five fixes each aimed at failures already seen.
- The stated target defect did not occur on v9. A miscopied number appeared on v8 and v2 only. Most of the v9 gain came from fewer extra quotes. The measured benefit and the reason for the change are two different things, and the write-up says so.
- Verification of copied quotes had a second use that was not planned for. When the model invented a table row for a code the documents lack, the invented quote failed verification and Atlas declined. A model that points at lines cannot invent, so it pointed at a neighbouring row. Near-miss questions are now the largest group of failures on v9, four of eleven.
- Process: one repetition had to be rerun because a script was edited while it was running, and one commit was made before its test output was read, which let a failing test sit in a local commit until the next step. Benchmarks now run from a separate clean worktree at a named commit.

### Phase 8 — Model comparison

[Comparison](../evaluation/README.md#model-comparison) of qwen3:4b, qwen3.5:4b, qwen2.5:7b and llama3.2:3b at the final commit, each with copied quotes and with unit numbers, on v1, v2, v7 and v8. Totals of 124: qwen3:4b 101 and 108, qwen3.5:4b 104 and 114, qwen2.5:7b 111 and 107, llama3.2:3b 52 and 47.

- Unit numbers are not a gain for every model. They help the two small Qwen 3 models and cost qwen2.5:7b four cases.
- Only qwen3:4b miscopied a number.
- The best configuration, qwen3.5:4b with unit numbers, ran once more on the guard sets and on v9: 49/58 against 47/58 for the default model, with v6 at 23/24 and v4 typed at 13/14.

Decision: the default model stays qwen3:4b. Two cases on v9 are under the margin set in the plan, two guard sets are lower, and this build of qwen3.5:4b is served by Ollama's MLX runner, so it is unverified on the Linux CPU runner that CI uses. The maintainer can change the default with `OLLAMA_MODEL`.

### Phase 8 — Verified on CI and on Linux CPU

[CI run 50689003153](https://github.com/Mehrdadjdev/atlas-ai/actions/runs/50689003153) passed checks, frontend and release for `a6e1426`.

[Linux inference run 50689003131](https://github.com/Mehrdadjdev/atlas-ai/actions/runs/50689003131) is the first run of unit selection outside Apple Silicon, on a GitHub-hosted runner with four AMD EPYC CPUs and the same model digest. The frozen v6 workflow passed 24/24 with 18 quotes proposed and none rejected, at a 6.1 second median. The release archive answered a question through the systemd unit in about 22 seconds and cited the indexed passage. The JSON schema that lists the valid unit numbers therefore works on the CPU runner as well.

### Phase 8 status

Complete. Atlas selects evidence by unit number, records every draft of the evidence model in its benchmarks, and has a holdout result from documents and questions it did not write or tune on: 42/58 to 47/58. Three of four acceptance checks were met and the fourth is recorded as missed.

Open weaknesses, in the order of the v9 failures: questions the documents do not cover, which lost the rejected-quote signal, the planner declining questions with typos, retrieval of misspelled and non-English questions, answers that need two parts or more than four passages, and one v4 question that the model now declines. The first model to test next is qwen3.5:4b. v9 is spent, so the next tuning needs a new holdout by a separate author.

### Next step

Decide the scope of Phase 9. The evidence points at questions the documents do not cover: test a second check before answering, on a new sealed holdout.
