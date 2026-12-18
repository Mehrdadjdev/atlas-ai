import json
import secrets
from hashlib import sha256

import pytest
from fastapi.testclient import TestClient

from app import site


def test_site_requires_protected_mode(monkeypatch):
    monkeypatch.delenv("ATLAS_MODE", raising=False)
    with pytest.raises(RuntimeError, match="protected"):
        site.create_site()


def test_site_checks_permissions_with_api_prefix(monkeypatch, tmp_path):
    key = secrets.token_urlsafe(32)
    grants = tmp_path / "keys.json"
    grants.write_text(
        json.dumps(
            [
                {
                    "database": "test_workspace",
                    "role": "reader",
                    "digest": sha256(key.encode()).hexdigest(),
                }
            ]
        )
    )
    monkeypatch.setenv("ATLAS_ACCESS_FILE", str(grants))
    monkeypatch.setenv("ATLAS_MODE", "protected")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("POSTGRES_PASSWORD", raising=False)
    with pytest.raises(RuntimeError, match="PostgreSQL"):
        site.create_site()
    monkeypatch.setenv("POSTGRES_PASSWORD", secrets.token_urlsafe(32))
    monkeypatch.setattr(site, "DIST", tmp_path)
    (tmp_path / "index.html").write_text("app")
    (tmp_path / "assets").mkdir()
    (tmp_path / "evaluation").mkdir()
    headers = {"Authorization": f"Bearer {key}"}
    with TestClient(site.create_site()) as client:
        for path in ["/", "/documents", "/tools", "/evaluation"]:
            assert client.get(path).text == "app"
        assert client.get("/keys.json").status_code == 404
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/session").status_code == 401
        assert client.get("/api/session", headers=headers).json() == {"role": "reader"}
        assert (
            client.post("/api/ingestion/documents", headers=headers).status_code == 403
        )
