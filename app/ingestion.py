from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from markdown_it import MarkdownIt
from pypdf import PdfReader


@dataclass(frozen=True)
class TextLine:
    source_id: str
    line_number: int
    text: str


@dataclass(frozen=True)
class TextChunk:
    source_id: str
    start_line: int
    end_line: int
    text: str


@dataclass(frozen=True)
class PdfPage:
    source_id: str
    page_number: int
    text: str


@dataclass(frozen=True)
class PdfChunk:
    source_id: str
    page_number: int
    text: str


def extract_plain_text(path: Path, *, source_id: str) -> list[TextLine]:
    """Read UTF-8 text with its original one-based line locations."""
    _validate_source_id(source_id)

    with path.open(encoding="utf-8-sig", newline=None) as document:
        return [
            TextLine(source_id, line_number, line.removesuffix("\n"))
            for line_number, line in enumerate(document, start=1)
        ]


def chunk_plain_text(
    lines: Iterable[TextLine], *, max_lines: int = 20
) -> list[TextChunk]:
    """Group contiguous nonblank lines into chunks with inclusive source ranges."""
    _validate_max_lines(max_lines)

    chunks: list[TextChunk] = []
    current: list[TextLine] = []
    for line in lines:
        is_blank = not line.text.strip()
        if current and (
            is_blank
            or len(current) == max_lines
            or line.source_id != current[-1].source_id
            or line.line_number != current[-1].line_number + 1
        ):
            chunks.append(_make_text_chunk(current))
            current.clear()

        if not is_blank:
            current.append(line)

    if current:
        chunks.append(_make_text_chunk(current))
    return chunks


def extract_markdown(path: Path, *, source_id: str) -> list[TextChunk]:
    """Return top-level CommonMark blocks with their original line ranges."""
    lines = extract_plain_text(path, source_id=source_id)
    markdown = "".join(f"{line.text}\n" for line in lines)
    chunks: list[TextChunk] = []

    for token in MarkdownIt("commonmark").parse(markdown):
        if token.level == 0 and token.map is not None:
            start, end = token.map
            chunks.append(_make_text_chunk(lines[start:end]))

    return chunks


def extract_pdf(path: Path, *, source_id: str) -> list[PdfPage]:
    """Read text-bearing PDF pages with their original one-based page numbers."""
    _validate_source_id(source_id)
    pages: list[PdfPage] = []

    with path.open("rb") as document:
        for page_number, page in enumerate(PdfReader(document).pages, start=1):
            text = page.extract_text()
            if text.strip():
                pages.append(PdfPage(source_id, page_number, text))

    return pages


def chunk_pdf_pages(pages: Iterable[PdfPage], *, max_lines: int = 20) -> list[PdfChunk]:
    """Chunk each PDF page independently and keep its physical page number."""
    _validate_max_lines(max_lines)
    chunks: list[PdfChunk] = []

    for page in pages:
        lines = (
            TextLine(page.source_id, number, text)
            for number, text in enumerate(page.text.splitlines(), start=1)
        )
        chunks.extend(
            PdfChunk(page.source_id, page.page_number, chunk.text)
            for chunk in chunk_plain_text(lines, max_lines=max_lines)
        )

    return chunks


def _validate_source_id(source_id: str) -> None:
    if not source_id.strip():
        raise ValueError("source_id must contain a document identifier")


def _validate_max_lines(max_lines: int) -> None:
    if max_lines < 1:
        raise ValueError("max_lines must be positive")


def _make_text_chunk(lines: list[TextLine]) -> TextChunk:
    return TextChunk(
        source_id=lines[0].source_id,
        start_line=lines[0].line_number,
        end_line=lines[-1].line_number,
        text="\n".join(line.text for line in lines),
    )
