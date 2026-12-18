"""Private single-origin deployment of the React build and API."""

import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from app.access import load_grants
from app.db import DatabaseSettings
from app.main import app as api

DIST = Path(__file__).resolve().parents[1] / "frontend" / "dist"


def create_site() -> FastAPI:
    if os.getenv("ATLAS_MODE") != "protected":
        raise RuntimeError("The bundled site requires ATLAS_MODE=protected")
    try:
        load_grants(os.environ["ATLAS_ACCESS_FILE"])
        DatabaseSettings()
    except (ValidationError, KeyError, OSError, ValueError):
        raise RuntimeError(
            "Check ATLAS_ACCESS_FILE and PostgreSQL settings before starting the site"
        ) from None
    site = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    site.mount("/api", api)
    site.mount("/assets", StaticFiles(directory=DIST / "assets"))

    @site.get("/")
    @site.get("/evaluation")
    @site.get("/tools")
    @site.get("/documents")
    def index():
        return FileResponse(
            DIST / "index.html",
            headers={
                "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'",
                "Referrer-Policy": "no-referrer",
                "Cache-Control": "no-store",
            },
        )

    site.mount("/evaluation", StaticFiles(directory=DIST / "evaluation"))
    return site
