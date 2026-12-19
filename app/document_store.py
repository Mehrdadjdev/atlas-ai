from collections.abc import Sequence
from dataclasses import dataclass, field

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import (
    CheckConstraint,
    Column,
    Computed,
    Engine,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Row,
    Select,
    Table,
    Text,
    cast,
    func,
    select,
    text,
)
from sqlalchemy.dialects.postgresql import TSQUERY, TSVECTOR, insert

from app.embeddings import MODEL_DIMENSIONS
from app.ingestion import PdfChunk, TextChunk

HYBRID_CANDIDATE_LIMIT = 40
RRF_RANK_CONSTANT = 60

metadata = MetaData()

documents = Table(
    "documents",
    metadata,
    Column("source_id", Text, primary_key=True),
    Column("embedding_model", Text, nullable=False),
    Column("embedding_revision", Text, nullable=False),
)

document_chunks = Table(
    "document_chunks",
    metadata,
    Column(
        "source_id",
        Text,
        ForeignKey("documents.source_id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("position", Integer, primary_key=True),
    Column("text", Text, nullable=False),
    Column(
        "search_terms",
        TSVECTOR,
        Computed(
            "to_tsvector('pg_catalog.english', coalesce(section, '') || ' ' || text)",
            persisted=True,
        ),
        nullable=False,
    ),
    Column("section", Text),
    Column("start_line", Integer),
    Column("end_line", Integer),
    Column("page_number", Integer),
    Column("embedding", VECTOR(MODEL_DIMENSIONS), nullable=False),
    CheckConstraint("position >= 0", name="ck_document_chunks_position"),
    CheckConstraint(
        "(page_number IS NOT NULL AND page_number >= 1 "
        "AND start_line IS NULL AND end_line IS NULL) OR "
        "(page_number IS NULL AND start_line IS NOT NULL AND end_line IS NOT NULL "
        "AND start_line >= 1 AND end_line >= start_line)",
        name="ck_document_chunks_citation",
    ),
)
Index(
    "ix_document_chunks_search_terms",
    document_chunks.c.search_terms,
    postgresql_using="gin",
)


@dataclass(frozen=True)
class StoredDocument:
    """A document's passages with one vector each, and one section when given."""

    source_id: str
    chunks: Sequence[TextChunk | PdfChunk]
    model: str
    revision: str
    vectors: list[list[float]]
    sections: Sequence[str | None] = ()


@dataclass(frozen=True)
class SearchHit:
    chunk: TextChunk | PdfChunk
    similarity: float
    section: str | None = field(default=None, kw_only=True)


@dataclass(frozen=True)
class KeywordHit:
    chunk: TextChunk | PdfChunk
    keyword_score: float
    section: str | None = field(default=None, kw_only=True)


@dataclass(frozen=True)
class HybridHit:
    chunk: TextChunk | PdfChunk
    rrf_score: float
    semantic_rank: int | None
    keyword_rank: int | None
    section: str | None = field(default=None, kw_only=True)


class DocumentAlreadyExists(Exception):
    """The source ID is already in use."""


def save_document(engine: Engine, document: StoredDocument) -> None:
    """Insert the document and all its chunks in one transaction."""
    if not document.chunks:
        raise ValueError("a stored document must have at least one passage")
    if any(chunk.source_id != document.source_id for chunk in document.chunks):
        raise ValueError("every passage must have the document's source ID")

    sections = document.sections or [None] * len(document.chunks)
    rows = []
    for position, (chunk, vector, section) in enumerate(
        zip(document.chunks, document.vectors, sections, strict=True)
    ):
        rows.append(
            {
                "source_id": document.source_id,
                "position": position,
                "text": chunk.text,
                "section": section,
                "start_line": chunk.start_line
                if isinstance(chunk, TextChunk)
                else None,
                "end_line": chunk.end_line if isinstance(chunk, TextChunk) else None,
                "page_number": chunk.page_number
                if isinstance(chunk, PdfChunk)
                else None,
                "embedding": vector,
            }
        )

    statement = (
        insert(documents)
        .values(
            source_id=document.source_id,
            embedding_model=document.model,
            embedding_revision=document.revision,
        )
        .on_conflict_do_nothing(index_elements=[documents.c.source_id])
        .returning(documents.c.source_id)
    )
    with engine.begin() as connection:
        if connection.scalar(statement) is None:
            raise DocumentAlreadyExists(document.source_id)
        connection.execute(document_chunks.insert(), rows)


def list_document_ids(engine: Engine, *, after: str | None, limit: int) -> list[str]:
    statement = (
        select(documents.c.source_id).order_by(documents.c.source_id).limit(limit)
    )
    if after is not None:
        statement = statement.where(documents.c.source_id > after)
    with engine.connect() as connection:
        return list(connection.scalars(statement))


def load_document_passages(
    engine: Engine, source_id: str, *, limit: int | None = None
) -> list[TextChunk | PdfChunk]:
    statement = (
        _select_passages()
        .where(document_chunks.c.source_id == source_id)
        .order_by(document_chunks.c.position)
        .limit(limit)
    )
    with engine.connect() as connection:
        return [_read_chunk(source_id, row) for row in connection.execute(statement)]


def load_document(engine: Engine, source_id: str) -> StoredDocument | None:
    statement = (
        select(
            documents.c.embedding_model,
            documents.c.embedding_revision,
            document_chunks.c.text,
            document_chunks.c.section,
            document_chunks.c.start_line,
            document_chunks.c.end_line,
            document_chunks.c.page_number,
            document_chunks.c.embedding,
        )
        .join(document_chunks, document_chunks.c.source_id == documents.c.source_id)
        .where(documents.c.source_id == source_id)
        .order_by(document_chunks.c.position)
    )
    with engine.connect() as connection:
        rows = connection.execute(statement).all()
    if not rows:
        return None

    return StoredDocument(
        source_id=source_id,
        chunks=[_read_chunk(source_id, row) for row in rows],
        model=rows[0].embedding_model,
        revision=rows[0].embedding_revision,
        vectors=[row.embedding for row in rows],
        sections=[row.section for row in rows],
    )


def find_similar_chunks(
    engine: Engine, *, vector: list[float], model: str, revision: str, limit: int
) -> list[SearchHit]:
    """Return the nearest cited passages from the same embedding space."""
    statement = _semantic_candidates(vector, model, revision, limit)
    with engine.connect() as connection:
        return [
            SearchHit(
                _read_chunk(row.source_id, row),
                similarity=1.0 - row.distance,
                section=row.section,
            )
            for row in connection.execute(statement)
        ]


def _semantic_candidates(
    vector: list[float], model: str, revision: str, limit: int
) -> Select:
    distance = document_chunks.c.embedding.cosine_distance(vector).label("distance")
    return (
        _select_passages()
        .add_columns(distance)
        .join(documents, documents.c.source_id == document_chunks.c.source_id)
        .where(
            documents.c.embedding_model == model,
            documents.c.embedding_revision == revision,
            func.vector_norm(document_chunks.c.embedding) > 0,
        )
        .order_by(distance, document_chunks.c.source_id, document_chunks.c.position)
        .limit(limit)
    )


def find_keyword_chunks(engine: Engine, *, query: str, limit: int) -> list[KeywordHit]:
    """Find passages that match the normalized PostgreSQL text query."""
    statement = _keyword_candidates(query, limit)
    with engine.connect() as connection:
        return [
            KeywordHit(
                _read_chunk(row.source_id, row),
                keyword_score=row.keyword_score,
                section=row.section,
            )
            for row in connection.execute(statement)
        ]


def _keyword_candidates(query: str, limit: int, *, any_term: bool = False) -> Select:
    """Rank passages by the text query.

    The default follows web search syntax and requires every word. With any_term a
    passage needs one of the words, and passages that hold more of them close together
    rank higher. A question rarely shares all of its words with the passage that
    answers it, so hybrid search uses the second form.
    """
    terms = document_chunks.c.search_terms
    language = text("'pg_catalog.english'")
    if any_term:
        every_word = cast(func.plainto_tsquery(language, query), Text)
        parsed_query = cast(func.replace(every_word, " & ", " | "), TSQUERY)
    else:
        parsed_query = func.websearch_to_tsquery(language, query)
    score = func.ts_rank_cd(terms, parsed_query).label("keyword_score")
    return (
        _select_passages()
        .add_columns(score)
        .where(terms.bool_op("@@")(parsed_query), score > 0)
        .order_by(score.desc(), document_chunks.c.source_id, document_chunks.c.position)
        .limit(limit)
    )


def find_hybrid_chunks(
    engine: Engine,
    *,
    query: str,
    vector: list[float],
    model: str,
    revision: str,
    limit: int,
    source_id: str | None = None,
) -> list[HybridHit]:
    """Fuse both rankings from one snapshot, optionally within one exact source."""
    semantic_query = _semantic_candidates(
        vector, model, revision, HYBRID_CANDIDATE_LIMIT
    )
    keyword_query = _keyword_candidates(query, HYBRID_CANDIDATE_LIMIT, any_term=True)
    if source_id is not None:
        # SQL applies this predicate before either candidate limit.
        scope = document_chunks.c.source_id == source_id
        semantic_query = semantic_query.where(scope)
        keyword_query = keyword_query.where(scope)
    with engine.connect().execution_options(
        isolation_level="REPEATABLE READ"
    ) as connection:
        semantic = connection.execute(semantic_query).all()
        keyword = connection.execute(keyword_query).all()
    return _fuse_rankings(semantic, keyword)[:limit]


def _fuse_rankings(semantic: Sequence[Row], keyword: Sequence[Row]) -> list[HybridHit]:
    rows = {(row.source_id, row.position): row for row in (*semantic, *keyword)}
    semantic_ranks = {
        (row.source_id, row.position): rank
        for rank, row in enumerate(semantic, start=1)
    }
    keyword_ranks = {
        (row.source_id, row.position): rank for rank, row in enumerate(keyword, start=1)
    }
    hits = []
    for key in sorted(rows):
        semantic_rank = semantic_ranks.get(key)
        keyword_rank = keyword_ranks.get(key)
        score = sum(
            1 / (RRF_RANK_CONSTANT + rank)
            for rank in (semantic_rank, keyword_rank)
            if rank is not None
        )
        row = rows[key]
        hits.append(
            HybridHit(
                _read_chunk(row.source_id, row),
                score,
                semantic_rank,
                keyword_rank,
                section=row.section,
            )
        )
    return sorted(hits, key=lambda hit: hit.rrf_score, reverse=True)


def _select_passages() -> Select:
    return select(
        document_chunks.c.source_id,
        document_chunks.c.position,
        document_chunks.c.text,
        document_chunks.c.section,
        document_chunks.c.start_line,
        document_chunks.c.end_line,
        document_chunks.c.page_number,
    )


def _read_chunk(source_id: str, row: Row) -> TextChunk | PdfChunk:
    if row.page_number is not None:
        return PdfChunk(source_id, row.page_number, row.text)
    return TextChunk(source_id, row.start_line, row.end_line, row.text)
