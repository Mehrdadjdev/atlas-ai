# Atlas AI

Atlas answers technical support questions with quotes from indexed PDF, Markdown and text documents. Click a citation to inspect the original passage, line range or page. The Tools screen exposes the workflow decision so reviewers can see when Atlas searches, reads one named document or declines.

[Local setup](#ask-atlas-in-the-browser) · [Evaluation](evaluation/README.md) · [Access controls](docs/ACCESS.md) · [Deployment](docs/DEPLOYMENT.md) · [Progress](docs/PROGRESS.md)

```mermaid
flowchart LR
  UI[React + TypeScript] --> API[FastAPI]
  API --> Auth[Workspace access]
  Auth --> Ingest[Extract and chunk]
  Ingest --> Embed[MiniLM embeddings]
  Embed --> DB[(PostgreSQL + pgvector)]
  Auth --> Plan[LangGraph source and intent checks]
  Plan -->|One lookup| Search[Hybrid search and reranking]
  Plan -->|Decline| Stop[Abstain]
  Search --> DB
  DB --> Evidence[Ollama evidence selection]
  Evidence --> Verify[Check exact excerpts]
  Verify --> UI
  Verify --> Stop
```

## What the benchmarks caught

A source-specific read used to return the first four passages. It missed every test fact after passage four. Filtering candidates by document ID before hybrid ranking recovered all four late citations. Preserving recognized configuration extensions then separated otherwise identical questions about different file limits.

| Frozen workflow v6, 24 questions | Passed | Citation recall | Citation precision |
| --- | ---: | ---: | ---: |
| [Document order](frontend/public/evaluation/answers-v6-typed.json) | 15/24 | 66.7% | 46.2% |
| [Ranked document reads](frontend/public/evaluation/answers-v6-ranked.json) | 19/24 | 88.9% | 53.3% |
| [Support workflow](frontend/public/evaluation/answers-v6-extended.json) | 24/24 | 100% | 100% |

A later [stress set](evaluation/README.md#stress-set-on-realistic-documents) with headings, tables, wrapped prose and near-miss questions passed 39/58. It showed that Atlas answers when the requested detail is missing, that text under a heading loses its subject and that line-wrapped text defeats quote verification. A separate probe showed that real documents, including this README, exceed the upload limits.

[Phase 7](evaluation/README.md#phase-7-closing-the-stress-findings) worked through those findings: documents of realistic size, quotes that wrap across lines, section headings carried with passages, a keyword search that matches any question word and a check on error codes and version numbers. The stress set rose from 39/58 to 48/58. A holdout that had never been run, 42 questions on different documents, stayed at 31/42: three cases fixed and three lost, with citation precision up from 70% to 81% and correct refusals from 4/7 to 6/7. Two of the lost cases showed a new defect, where the evidence model rewrites a number when passages carry section labels and quote verification then rejects the quote. Fixes chosen while reading one set of failures looked far better on that set than on unseen documents, and that gap is the main result.

[Phase 8](evaluation/README.md#phase-8-evidence-reliability) changed how evidence is selected. The model used to copy each quote and sometimes changed it on the way: "400 days" came back as "40:00 days", and verification rejected a correct answer. Atlas now numbers the sentences, list items, table rows and code lines of each passage, the model returns numbers, and Atlas cuts the quotes out of the passages. A new holdout of 58 questions was written by a separate author and sealed before any experiment. On it the workflow went from 42/58 to 47/58, citation precision from 82% to 88% and median latency from 6.1 to 3.4 seconds. One planned check was missed, since an older set lost one case. A model that points at lines cannot invent a quote, and an invented quote used to end in a refusal, so questions that the documents do not cover remain the main weakness.

These are single local runs on synthetic data. The final workflow was tuned using the v6 cases. Scores describe regression coverage and do not estimate accuracy on customer documents. See [local MLflow tracking](evaluation/README.md#local-mlflow-tracking) to compare saved runs.

## Verified on Linux

The demo runs locally by design. GitHub Actions still installs the release archive on Ubuntu for every push to main, the way the [deployment guide](docs/DEPLOYMENT.md) describes and starts the hardened systemd unit as an unprivileged user. A separate [Linux inference run](https://github.com/Mehrdadjdev/atlas-ai/actions/runs/50480312567) answered a question through that unit with local models and reproduced the frozen v6 workflow on four x86_64 CPUs: 24/24 with a 10.2 second median, against 1.5 seconds on Apple Silicon. A cloud host is [costed](docs/DEPLOYMENT.md#cost-review) and deferred.

## Five-minute demo after setup

1. Index `evaluation/corpus/amber-relay.txt` as `eval/amber-relay.txt` and the Indigo file as `eval/indigo-relay.txt`.
2. In Tools ask “How often does the Amber relay refresh its routing table according to eval/amber-relay.txt?” Inspect line 9 for 17 minutes. Repeat for Indigo to see 43 minutes.
3. Ask “Read the copy of amber-relay.txt from my Downloads folder.” The source check should decline before the model call.
4. In Evaluation compare Workflow · Type preserved v6 and Workflow · Ranked document reads v6 with the Late read filter.

## Ask Atlas in the browser

Set up [local PostgreSQL](#local-postgresql) and apply the migrations. Prepare the [embedding model](#generate-local-embeddings) and [reranker](#rerank-a-shortlist), start the backend, then [start Ollama and pull its answer model](#ask-a-question-with-citations). In a separate terminal, install the locked frontend dependencies with Node.js 24 and start the React app.

```sh
npm --prefix frontend ci
npm --prefix frontend run dev
```

Open [Ask Atlas](http://127.0.0.1:5173/). Ask a question and select a numbered citation to open the full source passage with its page or line range. For the built-in ATLAS402 example, first [store](http://127.0.0.1:8000/docs#/ingestion/store_document) `tests/fixtures/worker-recovery.md` with source ID `demo/worker-recovery.md`.

The Ask screen saves new questions, answers, and citation passages in PostgreSQL. Select a question in **Conversation history** to reopen its saved answer after a reload or restart. The local workspace has one shared history.

In Documents, select an indexed source to reopen its saved passages and expand them to see their original page or line ranges. You can also index a PDF, Markdown, or plain-text file from the same screen. Atlas uses the filename as the source ID unless you specify one. [Open Documents](http://127.0.0.1:5173/documents)

In [Document tools](http://127.0.0.1:5173/tools), try the ATLAS402 question to search the index or the question that names `demo/worker-recovery.md` to read that specific source. The tool panel shows which action ran, its input, and the number of passages returned.

The Tools screen sends `workflow: "support"` to `POST /tools/answer`. The [support graph](app/support.py) masks quoted examples, checks source scope, and asks Ollama to classify intent. Python constructs one read-only call for documentation requests. A named read ranks passages inside that source. Search ranks across the workspace. Both return at most four passages for quotation checks. Other API clients can omit the workflow field to keep native tool planning. The Ask screen uses the existing direct answer and history routes.

The [LangGraph workflow](app/tool_workflow.py) compiles once and starts with fresh state for each question. The planning node validates Ollama’s proposal. A declined request ends there. A valid proposal moves to execution, then to evidence selection and citation verification. The graph has no path back to planning or execution, so a passage cannot trigger another tool call.

The local Vite server forwards answer, document, and tool requests to FastAPI on port 8000. Run the frontend checks with `npx --prefix frontend playwright install chromium` and `npm --prefix frontend test`. The tests build the app and open a separate preview server.

## Connect a local MCP client

The Model Context Protocol (MCP) server gives a client direct access to the shared Atlas document index. The client launches a child process and exchanges requests through standard input and output. Start PostgreSQL, apply the migrations, cache the embedding and reranking models, and index the sample worker document first.

Configure a trusted local client with the repository root as its working directory. Use the command below, or split it into the executable `uv` and the remaining arguments in the client's server settings.

```sh
uv run --locked --extra embeddings python -m app.mcp_server
```

The client can discover two read-only tools. Try `search_index` with `{"query":"ATLAS402 import queue"}` or `read_indexed_document` with `{"source_id":"demo/worker-recovery.md"}`. Each call returns up to four stored passages with the source ID and original line range or PDF page. The source ID is a database key. A missing ID returns an empty list.

Atlas uses the same argument validation and read-only database queries as the Tools screen. The client controls how often it calls the server and how it uses the returned text. LangGraph's one-call limit applies to questions submitted through `POST /tools/answer`. An MCP client can issue multiple requests and can read from any document in the shared index. Keep client access limited to applications trusted with those documents.

## Try the ingestion preview

Start Atlas AI from the repository root.

```sh
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

1. Open [the upload preview](http://127.0.0.1:8000/docs#/ingestion/preview_document) and select **Try it out**.
2. Choose `tests/fixtures/pdf-pagination.pdf`, or upload a `.txt`, `.md`, or `.pdf` file of your own. The optional `source_id` replaces the filename in citations. The request size limit is 5 MiB, including form data.
3. Select **Execute**. Each returned passage shows its text and source page or line range. The sample PDF produces passages on pages 1 and 3.

The preview returns its results immediately and uses temporary files during extraction. You can try it without starting PostgreSQL.

### Generate local embeddings

Prepare the pinned MiniLM model once, then start the server with the optional embedding dependencies.

```sh
uv run --extra embeddings python -m app.embeddings
uv run --extra embeddings uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In [the upload preview](http://127.0.0.1:8000/docs#/ingestion/preview_document), set `embed` to `true` before selecting **Execute**. Each passage gets a normalized 384-dimensional vector. `embeddings.vectors[0]` corresponds to `chunks[0]`, including that chunk's citation. Inference uses the cached model on the CPU. The preview embeds up to 32 passages. Saving a document accepts up to 512. A paragraph, table or code block longer than the model's 256-token limit is divided at line ends, or between sentences when it is a single line, so each vector covers the whole passage it cites.

### Save and read back a document

Start PostgreSQL, run `uv run alembic upgrade head`, and start the server with the embedding dependencies as shown above.

1. Open [Store document](http://127.0.0.1:8000/docs#/ingestion/store_document), select **Try it out**, and upload a file. The optional `source_id` replaces the filename as the saved document ID.
2. Open [Read document](http://127.0.0.1:8000/docs#/ingestion/read_document), enter that ID, and select **Execute**. The response includes the stored passages, citations, vectors, and model revision.

Each upload saves all passages and embeddings in one database transaction. An ID that is already stored returns HTTP 409 and keeps the existing data.

### Search saved passages

Open [Search passages](http://127.0.0.1:8000/docs#/search/search_passages), select **Try it out**, and send a question. If you saved the sample PDF, try this request.

```json
{"query": "How do I restart the service?", "limit": 2}
```

PostgreSQL ranks passages by cosine similarity to the question's local embedding. Higher scores indicate closer vectors. Each result includes the stored text and its page or line citation. `limit` defaults to 5 and accepts values from 1 to 20.

For specific terms, use [Search keywords](http://127.0.0.1:8000/docs#/search/search_keywords). Try `{"query": "\"verify the status\"", "limit": 2}` against the sample PDF. PostgreSQL stems English words, supports quoted phrases, and ranks matching passages by how closely the terms occur together. Keyword search runs without an embedding model.

[Search hybrid](http://127.0.0.1:8000/docs#/search/search_hybrid) runs both searches. Reciprocal Rank Fusion adds `1 / (60 + rank)` for each list containing a passage. Try `{"query": "restart the service", "limit": 2}` to see page 1 receive both a `semantic_rank` and a `keyword_rank`. A `null` rank means the passage was absent from that list. Fusion scores determine order and do not represent confidence.

### Rerank a shortlist

Cache the pinned cross-encoder once with `uv run --extra embeddings python -m app.reranker`, then use [Search reranked](http://127.0.0.1:8000/docs#/search/search_reranked). The cross-encoder reads the query and each passage together and scores the top 20 hybrid candidates. The response still shows the hybrid ranks so you can compare them with the new order. The unbounded `rerank_score` is a relevance score. [MiniLM cross-encoder model card](https://huggingface.co/cross-encoder/ms-marco-MiniLM-L6-v2)

### Ask a question with citations

With the embedding and reranking models cached, start [Ollama](https://ollama.com/download) locally. Start the server in one terminal and pull the model once from another terminal.

```sh
OLLAMA_NO_CLOUD=1 ollama serve
ollama pull qwen3:4b
```

By default Atlas uses `http://127.0.0.1:11434` and `qwen3:4b`. Set `OLLAMA_BASE_URL`, `OLLAMA_MODEL`, or `OLLAMA_TIMEOUT_SECONDS` in `.env` to configure the connection. The default timeout is 60 seconds.

Atlas shows each passage to the model as numbered sentences, list items, table rows and code lines. The model returns numbers, and Atlas cuts the quotes out of the passages, so the model cannot change a quote while copying it. Set `OLLAMA_EVIDENCE=quotes` to have the model copy the quotes as earlier versions did.

Open [Answer question](http://127.0.0.1:8000/docs#/answers/answer_question) and try this request against the saved sample PDF.

```json
{"question": "What action should I take on the service?"}
```

Ollama selects exact excerpts from up to four reranked passages. Atlas checks each excerpt against the stored text and adds its page or line citation. If there is no suitable excerpt, the response has `status: "abstained"` and an empty citation list. Try “What is the support team's phone number?” with the sample documents.

For a two-citation example, [store](http://127.0.0.1:8000/docs#/ingestion/store_document) `tests/fixtures/worker-recovery.md` and ask “What should I do before restarting the import worker for ATLAS402 and after it is healthy?” The two recovery steps are on lines 3 and 5.

## Evaluation dataset

The [evaluation guide](evaluation/README.md) covers two hand-labeled datasets and commands for measuring retrieval, citation quality, abstention, and latency. [Phase 4 baselines](docs/PROGRESS.md#final-phase-4-baselines)

In Evaluation, switch between retrieval, answer and tool selection reports. Select **Tool selection · Validation v2** and enable **Failed only** to compare the expected terms with the planner’s actual query. **Slowest first** shows which decisions took longest. Expand any question to inspect its token usage. Use **Open JSON report** to inspect another recorded run in your browser. [Open Evaluation](http://127.0.0.1:5173/evaluation)

## Plain-text ingestion

Call `extract_plain_text` with a UTF-8 file and a stable document ID. It returns the original text of each line, including blank lines, with its one-based line number. The document ID is the label used for citations and can be independent of the file's location on disk.

Pass those lines to `chunk_plain_text` to group consecutive lines into passages. Blank lines separate passages, and longer passages are split after 20 lines by default. `max_lines` sets the limit. Each chunk keeps the document ID and the inclusive original line range.

```python
from pathlib import Path

from app.ingestion import chunk_plain_text, extract_plain_text

lines = extract_plain_text(Path("runbook.txt"), source_id="runbooks/maintenance.txt")
for chunk in chunk_plain_text(lines):
    print(f"{chunk.source_id}:{chunk.start_line}-{chunk.end_line} {chunk.text}")
```

## Markdown ingestion

Call `extract_markdown` with a UTF-8 Markdown file and a stable document ID. It returns one chunk per top-level CommonMark block, such as a heading, paragraph, list, or fenced code block. It uses the original Markdown as the chunk text and keeps its inclusive source line range. An entire fenced block stays together, including any blank lines inside it.

```python
from pathlib import Path

from app.ingestion import extract_markdown

for chunk in extract_markdown(Path("runbook.md"), source_id="runbooks/maintenance.md"):
    print(f"{chunk.source_id}:{chunk.start_line}-{chunk.end_line} {chunk.text}")
```

## PDF ingestion

Call `extract_pdf` with a PDF file and a stable document ID. It returns one record per page with extractable text. Citations use the physical page position, starting at 1. Blank pages are skipped, so text following a blank page 2 still cites page 3. Scanned pages need an existing text layer or OCR before extraction.

Use `chunk_pdf_pages` to split page text into passages. It uses the plain-text chunking rules within each page and keeps the original page number on every passage.

```python
from pathlib import Path

from app.ingestion import chunk_pdf_pages, extract_pdf

pages = extract_pdf(Path("runbook.pdf"), source_id="runbooks/maintenance.pdf")
for chunk in chunk_pdf_pages(pages):
    print(f"{chunk.source_id} p. {chunk.page_number} {chunk.text}")
```

## Local PostgreSQL

With Docker Engine running and Docker Compose available, copy `.env.example` to `.env` on first setup. Set `POSTGRES_PASSWORD` in `.env` to a generated value, for example from `openssl rand -hex 24`. Git ignores `.env`.

```sh
docker compose up -d --wait postgres
docker compose ps postgres
```

Connect to `127.0.0.1:5432` with database `atlas_ai`, user `atlas_ai`, and the password from `.env`. The image initializes the password when it creates the database in an empty volume. Keep the same password when reusing that volume.

Run the backend connection check from the repository root while PostgreSQL is running.

```sh
uv run python -m app.db
```

Apply the versioned database migrations and check the recorded revision.

```sh
uv run alembic upgrade head
uv run alembic current
```

Run `docker compose down` to stop and remove the container while keeping its named data volume for the next start.

Run the PostgreSQL retrieval tests while the local container is running.

```sh
ATLAS_TEST_POSTGRES=1 uv run pytest -q -W error tests/test_postgres_search.py
```

The tests create disposable databases, apply the migrations, and verify keyword and hybrid retrieval against PostgreSQL. They require a role that can create a database and enable pgvector, as the Compose development user can. GitHub Actions runs them with a fresh container.
