# Atlas AI progress

## 2026-12-10 · Phase 1 in progress

### Completed and verified

- `app/main.py` defines the FastAPI application and `GET /health`. The route returns HTTP 200 with `{"status":"ok","service":"atlas-ai"}`.
- `tests/test_health.py` uses FastAPI's `TestClient` to verify the status code and exact JSON response. It exercises the app in process, so a separate Uvicorn server is unnecessary for the test.
- A separate `TestClient` smoke check returned HTTP 200 for `/docs` and `/openapi.json`. The uv environment ran Python 3.12.13.

### Architecture and tooling

- `pyproject.toml` and `uv.lock` describe the runtime and development dependencies. The ASGI entry point is `app.main:app`. The `atlas-ai` console script still points to a generated hello-world function in `src/atlas_ai/__init__.py`.
- The health endpoint currently reports application liveness. Database readiness checks belong with the database integration.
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

### Next step

Configure the Python backend to connect to PostgreSQL through SQLAlchemy and verify the connection with `SELECT 1`.
