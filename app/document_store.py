from collections.abc import Sequence
from dataclasses import dataclass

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
    Table,
    Text,
    func,
    select,
    text,
)
from sqlalchemy.dialects.postgresql import TSVECTOR, insert

from app.embeddings import MODEL_DIMENSIONS
from app.ingestion import PdfChunk, TextChunk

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
        Computed("to_tsvector('pg_catalog.english', text)", persisted=True),
        nullable=False,
    ),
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
    source_id: str
    chunks: Sequence[TextChunk | PdfChunk]
    model: str
    revision: str
    vectors: list[list[float]]


@dataclass(frozen=True)
class SearchHit:
    chunk: TextChunk | PdfChunk
    similarity: float


@dataclass(frozen=True)
class KeywordHit:
    chunk: TextChunk | PdfChunk
    keyword_score: float


class DocumentAlreadyExists(Exception):
    """The source ID is already in use."""


def save_document(engine: Engine, document: StoredDocument) -> None:
    """Insert the document and all its chunks in one transaction."""
    if not document.chunks:
        raise ValueError("a stored document must have at least one passage")
    if any(chunk.source_id != document.source_id for chunk in document.chunks):
        raise ValueError("every passage must have the document's source ID")

    rows = []
    for position, (chunk, vector) in enumerate(
        zip(document.chunks, document.vectors, strict=True)
    ):
        rows.append(
            {
                "source_id": document.source_id,
                "position": position,
                "text": chunk.text,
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


def load_document(engine: Engine, source_id: str) -> StoredDocument | None:
    statement = (
        select(
            documents.c.embedding_model,
            documents.c.embedding_revision,
            document_chunks.c.text,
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
    )


def find_similar_chunks(
    engine: Engine, *, vector: list[float], model: str, revision: str, limit: int
) -> list[SearchHit]:
    """Return the nearest cited passages from the same embedding space."""
    distance = document_chunks.c.embedding.cosine_distance(vector).label("distance")
    statement = (
        select(
            document_chunks.c.source_id,
            document_chunks.c.text,
            document_chunks.c.start_line,
            document_chunks.c.end_line,
            document_chunks.c.page_number,
            distance,
        )
        .join(documents, documents.c.source_id == document_chunks.c.source_id)
        .where(
            documents.c.embedding_model == model,
            documents.c.embedding_revision == revision,
            func.vector_norm(document_chunks.c.embedding) > 0,
        )
        .order_by(distance, document_chunks.c.source_id, document_chunks.c.position)
        .limit(limit)
    )
    with engine.connect() as connection:
        return [
            SearchHit(_read_chunk(row.source_id, row), similarity=1.0 - row.distance)
            for row in connection.execute(statement)
        ]


def find_keyword_chunks(engine: Engine, *, query: str, limit: int) -> list[KeywordHit]:
    """Find passages that match the normalized PostgreSQL text query."""
    terms = document_chunks.c.search_terms
    parsed_query = func.websearch_to_tsquery(text("'pg_catalog.english'"), query)
    score = func.ts_rank_cd(terms, parsed_query).label("keyword_score")
    statement = (
        select(
            document_chunks.c.source_id,
            document_chunks.c.text,
            document_chunks.c.start_line,
            document_chunks.c.end_line,
            document_chunks.c.page_number,
            score,
        )
        .where(terms.bool_op("@@")(parsed_query), score > 0)
        .order_by(score.desc(), document_chunks.c.source_id, document_chunks.c.position)
        .limit(limit)
    )
    with engine.connect() as connection:
        return [
            KeywordHit(_read_chunk(row.source_id, row), keyword_score=row.keyword_score)
            for row in connection.execute(statement)
        ]


def _read_chunk(source_id: str, row: Row) -> TextChunk | PdfChunk:
    if row.page_number is not None:
        return PdfChunk(source_id, row.page_number, row.text)
    return TextChunk(source_id, row.start_line, row.end_line, row.text)
