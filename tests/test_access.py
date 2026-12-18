import json
import secrets
from hashlib import sha256
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from app import db, ingestion_api
from app.main import app


@pytest.fixture
def protected(monkeypatch, tmp_path):
    keys = [secrets.token_urlsafe(32) for _ in range(2)]
    grants = [
        {"digest": sha256(key.encode()).hexdigest(), "database": name, "role": role}
        for key, name, role in zip(
            keys, ("alpha", "beta"), ("reader", "editor"), strict=True
        )
    ]
    path = tmp_path / "grants.json"
    path.write_text(json.dumps(grants))
    monkeypatch.setenv("ATLAS_MODE", "protected")
    monkeypatch.setenv("ATLAS_ACCESS_FILE", str(path))
    with TestClient(app) as client:
        yield client, [{"Authorization": f"Bearer {key}"} for key in keys]


def test_scope_and_upload_permissions(protected, monkeypatch):
    client, (reader, editor) = protected
    engine = Mock(side_effect=lambda database: database)
    monkeypatch.setattr(db, "workspace_engine", engine)
    monkeypatch.setattr(
        ingestion_api, "list_document_ids", lambda engine, **kwargs: [engine]
    )
    for headers, expected in [(reader, "alpha"), (editor, "beta"), (reader, "alpha")]:
        result = client.get(
            "/ingestion/documents/catalog?database=other", headers=headers
        )
        assert result.json()["source_ids"] == [expected]
        assert result.headers["cache-control"] == "no-store"
    for path in ["/ingestion/preview", "/ingestion/documents"]:
        assert client.post(path, headers=reader).status_code == 403
        assert client.post(path, headers=editor).status_code == 422


def test_protected_routes_fail_before_parsing(protected):
    client, _ = protected
    for path in ["/tools/answer", "/answer/history", "/search", "/ingestion/documents"]:
        assert client.post(path, content="bad").status_code == 401
    for path in [
        "/session",
        "/docs",
        "/openapi.json",
        "/answer/history",
        "/ingestion/documents/catalog",
    ]:
        assert (
            client.get(path, headers={"Authorization": "Bearer invalid"}).status_code
            == 401
        )
    assert client.get("/health").status_code == 200


def test_misconfigured_access_fails_closed(monkeypatch, tmp_path):
    monkeypatch.setenv("ATLAS_MODE", "protected")
    monkeypatch.delenv("ATLAS_ACCESS_FILE", raising=False)
    with TestClient(app) as client:
        assert client.get("/session").status_code == 503
        path = tmp_path / "empty.json"
        path.write_text("[]")
        monkeypatch.setenv("ATLAS_ACCESS_FILE", str(path))
        assert client.get("/session").status_code == 503
