# atlas-ai

An enterprise knowledge assistant featuring retrieval-augmented generation, hybrid search, source-grounded answers, agentic workflows and automated AI evaluation.

## Plain-text extraction

Call `extract_plain_text` with a UTF-8 file and a stable document ID. It returns the original text of each line, including blank lines, with its one-based line number. The document ID is the label used for citations and can be independent of the file's location on disk.

```python
from pathlib import Path

from app.ingestion import extract_plain_text

lines = extract_plain_text(Path("runbook.txt"), source_id="runbooks/maintenance.txt")
for line in lines:
    print(f"{line.source_id}:{line.line_number} {line.text}")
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
