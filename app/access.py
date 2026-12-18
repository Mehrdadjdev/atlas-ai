"""Deployment access keys map to server-selected, separately migrated databases."""

import json
import os
from functools import cache
from hashlib import sha256
from pathlib import Path
from typing import Literal

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field


class Grant(BaseModel):
    model_config = ConfigDict(extra="forbid")
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    database: str = Field(pattern=r"^[a-z][a-z0-9_]{0,62}$")
    role: Literal["reader", "editor"]


@cache
def load_grants(filename: str) -> dict[str, Grant]:
    entries = json.loads(Path(filename).read_text())
    if not isinstance(entries, list) or not entries:
        raise ValueError("Expected a non-empty access list")
    grants = [Grant.model_validate(item) for item in entries]
    by_digest = {grant.digest: grant for grant in grants}
    if len(by_digest) != len(grants):
        raise ValueError("Duplicate access key")
    return by_digest


def authorize(request: Request) -> Grant | None:
    filename = os.getenv("ATLAS_ACCESS_FILE")
    if filename is None and os.getenv("ATLAS_MODE", "local") == "local":
        return None
    try:
        grants = load_grants(filename or "")
    except (OSError, ValueError):
        raise HTTPException(503, "Workspace access is not configured.") from None
    scheme, _, key = request.headers.get("authorization", "").partition(" ")
    grant = grants.get(sha256(key.encode()).hexdigest())
    if scheme.lower() != "bearer" or len(key) < 32 or not grant:
        raise HTTPException(
            401,
            "A valid workspace key is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if (
        request.method == "POST"
        and request.url.path.startswith("/ingestion/")
        and grant.role != "editor"
    ):
        raise HTTPException(403, "Only workspace editors can upload or preview files.")
    return grant


def main() -> None:
    """Create a new local grants file. Emit each random credential once."""
    import argparse
    import secrets

    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("--database", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    credentials = {role: secrets.token_urlsafe(32) for role in ("reader", "editor")}
    grants = [
        Grant(
            digest=sha256(key.encode()).hexdigest(), database=args.database, role=role
        ).model_dump()
        for role, key in credentials.items()
    ]
    args.output.parent.mkdir(exist_ok=True, parents=True, mode=0o700)
    with args.output.open("x", encoding="utf-8") as file:
        args.output.chmod(0o600)
        json.dump(grants, file, indent=2)
    for role, key in credentials.items():
        print(f"{role} {key}")


if __name__ == "__main__":
    main()
