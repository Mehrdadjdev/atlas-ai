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
- Phase 1 still has Docker and Compose, PostgreSQL and migrations, and GitHub Actions ahead.

### Verification results

The checks used the installed uv environment and a temporary cache set with `UV_CACHE_DIR=$(mktemp -d)`.

| Command | Result |
| --- | --- |
| `uv run --no-sync --offline pytest -q -W error` | 1 passed with warnings treated as errors. |
| `uv run --no-sync --offline ruff check .` | All checks passed. |
| `uv run --no-sync --offline ruff format --check .` | All checked files were already formatted. |
| `uv lock --check --offline` | Lockfile is current. The 68 locked entries use public PyPI sources or the checkout-relative project root. |

### Next step

Set up Docker locally and verify that the engine responds with `docker version`. The Docker CLI was unavailable during the baseline review.
