from dataclasses import dataclass

from sqlalchemy import Engine

from app.document_store import HybridHit, find_hybrid_chunks
from app.embeddings import MODEL_ID, MODEL_REVISION, embed_passages
from app.ingestion import searchable_text
from app.reranker import score_passages

RERANK_CANDIDATE_LIMIT = 20


@dataclass(frozen=True)
class RerankedHit(HybridHit):
    rerank_score: float


def retrieve_hybrid(
    engine: Engine, *, query: str, limit: int, source_id: str | None = None
) -> list[HybridHit]:
    (vector,) = embed_passages([query])
    return find_hybrid_chunks(
        engine,
        query=query,
        vector=vector,
        model=MODEL_ID,
        revision=MODEL_REVISION,
        limit=limit,
        source_id=source_id,
    )


def retrieve_reranked(
    engine: Engine, *, query: str, limit: int, source_id: str | None = None
) -> list[RerankedHit]:
    candidates = retrieve_hybrid(
        engine, query=query, limit=RERANK_CANDIDATE_LIMIT, source_id=source_id
    )
    scores = score_passages(
        query, [searchable_text(hit.chunk.text, hit.section) for hit in candidates]
    )
    hits = [
        RerankedHit(
            hit.chunk,
            hit.rrf_score,
            hit.semantic_rank,
            hit.keyword_rank,
            score,
            section=hit.section,
        )
        for hit, score in zip(candidates, scores, strict=True)
    ]
    return sorted(hits, key=lambda hit: hit.rerank_score, reverse=True)[:limit]
