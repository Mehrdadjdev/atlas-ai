from pathlib import Path, PureWindowsPath
from shutil import copyfileobj
from tempfile import TemporaryDirectory
from typing import Annotated

from fastapi import APIRouter, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel
from pypdf.errors import PdfReadError

from app.embeddings import (
    MODEL_DIMENSIONS,
    MODEL_ID,
    MODEL_REVISION,
    EmbeddingInputTooLong,
    EmbeddingModelUnavailable,
    embed_passages,
)
from app.ingestion import (
    PdfChunk,
    TextChunk,
    chunk_pdf_pages,
    chunk_plain_text,
    extract_markdown,
    extract_pdf,
    extract_plain_text,
)

router = APIRouter(prefix="/ingestion", tags=["ingestion"])

MAX_PREVIEW_EMBEDDINGS = 32


class PreviewEmbeddings(BaseModel):
    model: str
    revision: str
    dimensions: int
    vectors: list[list[float]]


class IngestionPreview(BaseModel):
    source_id: str
    chunks: list[TextChunk] | list[PdfChunk]
    embeddings: PreviewEmbeddings | None = None


@router.post(
    "/preview",
    operation_id="preview_document",
    max_body_size=5 * 1024 * 1024,
    form_limits={"max_files": 1, "max_fields": 1},
    response_model_exclude_none=True,
)
def preview_document(
    file: UploadFile,
    source_id: Annotated[str | None, Form()] = None,
    embed: Annotated[bool, Query(description="Generate local embeddings.")] = False,
) -> IngestionPreview:
    """Preview the extracted passages and citations for one uploaded document."""
    filename = PureWindowsPath(file.filename or "").name
    suffix = Path(filename).suffix.lower()
    if suffix not in {".txt", ".md", ".pdf"}:
        raise HTTPException(415, "Choose a .txt, .md, or .pdf file.")

    document_id = filename if source_id is None else source_id.strip()
    if not document_id:
        raise HTTPException(422, "Enter a nonblank document ID.")

    chunks: list[TextChunk] | list[PdfChunk]
    with TemporaryDirectory() as work:
        path = Path(work) / "document"
        with path.open("wb") as target:
            copyfileobj(file.file, target)

        try:
            if suffix == ".pdf":
                chunks = chunk_pdf_pages(extract_pdf(path, source_id=document_id))
            elif suffix == ".md":
                chunks = extract_markdown(path, source_id=document_id)
            else:
                chunks = chunk_plain_text(
                    extract_plain_text(path, source_id=document_id)
                )
        except UnicodeDecodeError as error:
            raise HTTPException(422, "Text files must use UTF-8.") from error
        except PdfReadError as error:
            raise HTTPException(422, "Could not read the PDF.") from error

    return IngestionPreview(
        source_id=document_id,
        chunks=chunks,
        embeddings=_preview_embeddings(chunks) if embed else None,
    )


def _preview_embeddings(chunks: list[TextChunk] | list[PdfChunk]) -> PreviewEmbeddings:
    if len(chunks) > MAX_PREVIEW_EMBEDDINGS:
        raise HTTPException(
            422, f"Embed up to {MAX_PREVIEW_EMBEDDINGS} passages at a time."
        )

    try:
        vectors = embed_passages([chunk.text for chunk in chunks])
    except EmbeddingInputTooLong as error:
        raise HTTPException(422, str(error)) from error
    except EmbeddingModelUnavailable as error:
        raise HTTPException(
            503,
            "Set up the local model with `uv run --extra embeddings python -m app.embeddings`.",
        ) from error

    return PreviewEmbeddings(
        model=MODEL_ID,
        revision=MODEL_REVISION,
        dimensions=MODEL_DIMENSIONS,
        vectors=vectors,
    )
