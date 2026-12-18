import json
import os
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.db import DatabaseSettings, create_database_engine, get_database_engine
from app.document_store import HYBRID_CANDIDATE_LIMIT, RRF_RANK_CONSTANT
from app.embeddings import MODEL_ID, MODEL_REVISION
from app.main import app
from app.reranker import RERANKER_ID, RERANKER_REVISION
from app.retrieval import RERANK_CANDIDATE_LIMIT

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATASET = ROOT / "evaluation/v1.json"


@dataclass(frozen=True)
class Benchmark:
    client: TestClient
    cases: list[dict]
    passages: dict[str, list[dict]]
    metadata: dict
    engine: Engine | None = None


@contextmanager
def _temporary_database() -> Iterator[Engine]:
    settings = DatabaseSettings()
    name = f"atlas_eval_{uuid4().hex}"
    admin = create_database_engine(settings).execution_options(
        isolation_level="AUTOCOMMIT"
    )
    engine = create_database_engine(settings.model_copy(update={"db": name}))
    try:
        with admin.connect() as control:
            control.exec_driver_sql(f"CREATE DATABASE {name}")
            try:
                subprocess.run(
                    [sys.executable, "-m", "alembic", "upgrade", "head"],
                    cwd=ROOT,
                    env=os.environ | {"POSTGRES_DB": name},
                    stdout=sys.stderr,
                    check=True,
                )
                yield engine
            finally:
                engine.dispose()
                control.exec_driver_sql(f"DROP DATABASE {name}")
    finally:
        admin.dispose()


@contextmanager
def seeded_benchmark(dataset_path: Path) -> Iterator[Benchmark]:
    dataset_bytes = dataset_path.read_bytes()
    dataset = json.loads(dataset_bytes)
    with _temporary_database() as engine:
        with engine.connect() as connection:
            postgres = connection.exec_driver_sql("SHOW server_version").scalar_one()
            pgvector = connection.exec_driver_sql(
                "SELECT extversion FROM pg_extension WHERE extname = 'vector'"
            ).scalar_one()

        # Pin the in-process API to the same disposable database for every request.
        overrides = app.dependency_overrides
        app.dependency_overrides = overrides | {get_database_engine: lambda: engine}
        try:
            with TestClient(app) as client:
                passages = {}
                for document in dataset["documents"]:
                    source_id = document["source_id"]
                    path = ROOT / document["path"]
                    with path.open("rb") as source:
                        response = client.post(
                            "/ingestion/documents",
                            data={"source_id": source_id},
                            files={"file": (path.name, source)},
                        )
                    response.raise_for_status()
                    passages[source_id] = response.json()["chunks"]

                metadata = {
                    "dataset_version": dataset["version"],
                    "dataset_sha256": sha256(dataset_bytes).hexdigest(),
                    "documents": list(passages),
                    "postgres": postgres,
                    "pgvector": pgvector,
                    "embedding_model": {"id": MODEL_ID, "revision": MODEL_REVISION},
                    "reranker_model": {
                        "id": RERANKER_ID,
                        "revision": RERANKER_REVISION,
                    },
                    "hybrid_candidates_per_method": HYBRID_CANDIDATE_LIMIT,
                    "rrf_rank_constant": RRF_RANK_CONSTANT,
                    "rerank_candidates": RERANK_CANDIDATE_LIMIT,
                }
                yield Benchmark(client, dataset["cases"], passages, metadata, engine)
        finally:
            app.dependency_overrides = overrides
