from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import Engine

from app.db import get_database_engine
from app.document_store import SearchHit, find_similar_chunks
from app.embeddings import MODEL_ID, MODEL_REVISION, embed_passages

router = APIRouter(tags=["search"])


class SearchRequest(BaseModel):
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    limit: int = Field(default=5, ge=1, le=20)


@router.post("/search", operation_id="search_passages")
def search_passages(
    request: SearchRequest, engine: Annotated[Engine, Depends(get_database_engine)]
) -> list[SearchHit]:
    """Rank saved passages by cosine similarity to a question."""
    (vector,) = embed_passages([request.query])
    return find_similar_chunks(
        engine,
        vector=vector,
        model=MODEL_ID,
        revision=MODEL_REVISION,
        limit=request.limit,
    )
