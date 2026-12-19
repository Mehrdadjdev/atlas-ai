from collections.abc import Sequence
from pathlib import Path, PureWindowsPath
from shutil import copyfileobj
from tempfile import TemporaryDirectory
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel
from pypdf.errors import PdfReadError
from sqlalchemy import Engine

from app.access import require_editor
from app.db import get_database_engine
from app.document_store import (
    DocumentAlreadyExists,
    StoredDocument,
    list_document_ids,
    load_document,
    load_document_passages,
    save_document,
)
from app.embeddings import (
    MODEL_DIMENSIONS,
    MODEL_ID,
    MODEL_REVISION,
    embed_passages,
)
from app.ingestion import (
    PdfChunk,
    TextChunk,
    chunk_pdf_pages,
    chunk_plain_text,
    extract_markdown_sections,
    extract_pdf,
    extract_plain_text,
    searchable_text,
)

router = APIRouter(prefix="/ingestion", tags=["ingestion"])

MAX_UPLOAD_EMBEDDINGS = 32
MAX_STORED_PASSAGES = 512
UPLOAD_BODY_LIMIT = 5 * 1024 * 1024
UPLOAD_FORM_LIMITS = {"max_files": 1, "max_fields": 1}


class PreviewEmbeddings(BaseModel):
    model: str
    revision: str
    dimensions: int
    vectors: list[list[float]]


class IngestionPreview(BaseModel):
    source_id: str
    chunks: Sequence[TextChunk | PdfChunk]
    embeddings: PreviewEmbeddings | None = None


class DocumentCatalog(BaseModel):
    source_ids: list[str]
    next_after: str | None = None


@router.post(
    "/preview",
    operation_id="preview_document",
    dependencies=[Depends(require_editor)],
    max_body_size=UPLOAD_BODY_LIMIT,
    form_limits=UPLOAD_FORM_LIMITS,
    response_model_exclude_none=True,
)
def preview_document(
    file: UploadFile,
    source_id: Annotated[str | None, Form()] = None,
    embed: Annotated[bool, Query(description="Generate local embeddings.")] = False,
) -> IngestionPreview:
    """Preview the extracted passages and citations for one uploaded document."""
    document_id, chunks, sections = _read_upload(file, source_id)
    return IngestionPreview(
        source_id=document_id,
        chunks=chunks,
        embeddings=_embed_preview(chunks, sections) if embed else None,
    )


@router.post(
    "/documents",
    operation_id="store_document",
    status_code=201,
    dependencies=[Depends(require_editor)],
    max_body_size=UPLOAD_BODY_LIMIT,
    form_limits=UPLOAD_FORM_LIMITS,
)
def store_document(
    file: UploadFile,
    engine: Annotated[Engine, Depends(get_database_engine)],
    source_id: Annotated[str | None, Form()] = None,
) -> IngestionPreview:
    """Extract, embed, and save one document under its source ID."""
    document_id, chunks, sections = _read_upload(file, source_id)
    if not chunks:
        raise HTTPException(422, "The document has no passages to save.")
    if len(chunks) > MAX_STORED_PASSAGES:
        raise HTTPException(
            422,
            f"The document has {len(chunks)} passages. "
            f"Store up to {MAX_STORED_PASSAGES} per document.",
        )

    embeddings = _embed_chunks(chunks, sections)
    document = StoredDocument(
        source_id=document_id,
        chunks=chunks,
        model=embeddings.model,
        revision=embeddings.revision,
        vectors=embeddings.vectors,
        sections=sections,
    )
    try:
        save_document(engine, document)
    except DocumentAlreadyExists as error:
        raise HTTPException(409, "This document ID is already stored.") from error

    return IngestionPreview(source_id=document_id, chunks=chunks, embeddings=embeddings)


@router.get("/documents/catalog", operation_id="list_documents")
def list_documents(
    engine: Annotated[Engine, Depends(get_database_engine)],
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    after: Annotated[str | None, Query(min_length=1)] = None,
) -> DocumentCatalog:
    """List saved source IDs in order, starting after the supplied cursor."""
    source_ids = list_document_ids(engine, after=after, limit=limit + 1)
    return DocumentCatalog(
        source_ids=source_ids[:limit],
        next_after=source_ids[limit - 1] if len(source_ids) > limit else None,
    )


@router.get(
    "/documents", operation_id="read_document", response_model_exclude_none=True
)
def read_document(
    source_id: Annotated[str, Query(min_length=1)],
    engine: Annotated[Engine, Depends(get_database_engine)],
    include_embeddings: bool = True,
) -> IngestionPreview:
    """Read a saved document and its cited embeddings in passage order."""
    if not include_embeddings:
        chunks = load_document_passages(engine, source_id)
        if not chunks:
            raise HTTPException(404, "No document was found for this ID.")
        return IngestionPreview(source_id=source_id, chunks=chunks)

    document = load_document(engine, source_id)
    if document is None:
        raise HTTPException(404, "No document was found for this ID.")

    return IngestionPreview(
        source_id=document.source_id,
        chunks=document.chunks,
        embeddings=PreviewEmbeddings(
            model=document.model,
            revision=document.revision,
            dimensions=MODEL_DIMENSIONS,
            vectors=document.vectors,
        ),
    )


def _read_upload(
    file: UploadFile, source_id: str | None
) -> tuple[str, list[TextChunk] | list[PdfChunk], list[str | None]]:
    filename = PureWindowsPath(file.filename or "").name
    suffix = Path(filename).suffix.lower()
    if suffix not in {".txt", ".md", ".pdf"}:
        raise HTTPException(415, "Choose a .txt, .md, or .pdf file.")

    document_id = filename if source_id is None else source_id.strip()
    if not document_id:
        raise HTTPException(422, "Enter a nonblank document ID.")

    chunks: list[TextChunk] | list[PdfChunk]
    sections: list[str | None] | None = None
    with TemporaryDirectory() as work:
        path = Path(work) / "document"
        with path.open("wb") as target:
            copyfileobj(file.file, target)

        try:
            if suffix == ".pdf":
                chunks = chunk_pdf_pages(extract_pdf(path, source_id=document_id))
            elif suffix == ".md":
                chunks, sections = extract_markdown_sections(
                    path, source_id=document_id
                )
            else:
                chunks = chunk_plain_text(
                    extract_plain_text(path, source_id=document_id)
                )
        except UnicodeDecodeError as error:
            raise HTTPException(422, "Text files must use UTF-8.") from error
        except PdfReadError as error:
            raise HTTPException(422, "Could not read the PDF.") from error

    return document_id, chunks, sections or [None] * len(chunks)


def _embed_preview(
    chunks: list[TextChunk] | list[PdfChunk], sections: list[str | None]
) -> PreviewEmbeddings:
    if len(chunks) > MAX_UPLOAD_EMBEDDINGS:
        raise HTTPException(
            422, f"Embed up to {MAX_UPLOAD_EMBEDDINGS} passages at a time."
        )
    return _embed_chunks(chunks, sections)


def _embed_chunks(
    chunks: list[TextChunk] | list[PdfChunk], sections: list[str | None]
) -> PreviewEmbeddings:
    """Embed each passage under its section headings so the vector knows its subject."""
    return PreviewEmbeddings(
        model=MODEL_ID,
        revision=MODEL_REVISION,
        dimensions=MODEL_DIMENSIONS,
        vectors=embed_passages(
            [
                searchable_text(chunk.text, section)
                for chunk, section in zip(chunks, sections, strict=True)
            ]
        ),
    )
