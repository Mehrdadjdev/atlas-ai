from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from markdown_it import MarkdownIt
from pypdf import PdfReader

from app.token_budget import (
    SECTION_TOKEN_LIMIT,
    SPECIAL_TOKENS,
    TOKEN_LIMIT,
    balanced_target,
    count_tokens,
    split_to_fit,
)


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
    """Group contiguous nonblank lines into chunks with inclusive source ranges.

    A group that is too long for the embedding model is divided further.
    """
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
            chunks.extend(_fit_chunks(current))
            current.clear()

        if not is_blank:
            current.append(line)

    if current:
        chunks.extend(_fit_chunks(current))
    return chunks


def extract_markdown(path: Path, *, source_id: str) -> list[TextChunk]:
    """Return top-level CommonMark blocks with their original line ranges.

    A block that is too long for the embedding model is divided further.
    """
    return extract_markdown_sections(path, source_id=source_id)[0]


def extract_markdown_sections(
    path: Path, *, source_id: str
) -> tuple[list[TextChunk], list[str | None]]:
    """Return the Markdown passages and, for each, the headings it sits under.

    A section such as "Gateway > Sandbox tier" is search context. It is kept apart from
    the passage text so that a citation still shows only what the passage says.
    """
    lines = extract_plain_text(path, source_id=source_id)
    markdown = "".join(f"{line.text}\n" for line in lines)
    tokens = MarkdownIt("commonmark").parse(markdown)
    chunks: list[TextChunk] = []
    sections: list[str | None] = []
    headings: list[tuple[int, str]] = []

    for index, token in enumerate(tokens):
        if token.level != 0 or token.map is None:
            continue
        if token.type == "heading_open":
            depth = int(token.tag[1:])
            headings = [heading for heading in headings if heading[0] < depth]
        section = _fitting_section([title for _, title in headings])
        if token.type == "heading_open":
            headings.append((depth, tokens[index + 1].content.strip()))

        start, end = token.map
        parts, kept = _fit_section_chunks(lines[start:end], section)
        chunks.extend(parts)
        sections.extend([kept] * len(parts))

    return chunks, sections


def searchable_text(text: str, section: str | None) -> str:
    """Return what the search models read: the passage under its section headings."""
    return f"{section}\n{text}" if section else text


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


def _fitting_section(titles: list[str]) -> str | None:
    """Join the headings above a passage, or keep the nearest one if they are long."""
    for candidate in (titles, titles[-1:]):
        section = " > ".join(title for title in candidate if title)
        if section and count_tokens(section) - SPECIAL_TOKENS <= SECTION_TOKEN_LIMIT:
            return section
    return None


def _fit_section_chunks(
    lines: list[TextLine], section: str | None
) -> tuple[list[TextChunk], str | None]:
    """Fit a block for embedding together with its section, when there is room.

    A block that fits on its own is never divided to make room for its section. It
    loses the section instead, so passage boundaries do not depend on headings.
    """
    reserved = count_tokens(section) - SPECIAL_TOKENS if section else 0
    total = count_tokens(_make_text_chunk(lines).text)
    if total + reserved <= TOKEN_LIMIT:
        return _fit_chunks(lines), section
    if total <= TOKEN_LIMIT:
        return _fit_chunks(lines), None
    return _fit_chunks(lines, reserved=reserved), section


def _fit_chunks(lines: list[TextLine], *, reserved: int = 0) -> list[TextChunk]:
    """Keep a group whole when the embedding model can read all of it.

    A longer group is divided at line ends into even parts, each with its own line
    range. A single line that is too long is cut between sentences or words, and every
    piece cites that line. Reserved tokens leave room for a section in each part.
    """
    whole = _make_text_chunk(lines)
    total = count_tokens(whole.text)
    if total <= TOKEN_LIMIT:
        return [whole]

    budget = TOKEN_LIMIT - SPECIAL_TOKENS - reserved
    target = balanced_target(total - SPECIAL_TOKENS, budget)
    chunks: list[TextChunk] = []
    current: list[TextLine] = []
    used = 0

    def close() -> None:
        nonlocal used
        while current and not current[0].text.strip():
            current.pop(0)
        while current and not current[-1].text.strip():
            current.pop()
        if current:
            chunks.append(_make_text_chunk(current))
        current.clear()
        used = 0

    for line in lines:
        size = count_tokens(line.text) - SPECIAL_TOKENS
        if size > budget:
            close()
            chunks.extend(
                TextChunk(line.source_id, line.line_number, line.line_number, piece)
                for piece in split_to_fit(line.text, limit=TOKEN_LIMIT - reserved)
            )
            continue
        if used + size > budget or used >= target:
            close()
        current.append(line)
        used += size
    close()
    return chunks


def _make_text_chunk(lines: list[TextLine]) -> TextChunk:
    return TextChunk(
        source_id=lines[0].source_id,
        start_line=lines[0].line_number,
        end_line=lines[-1].line_number,
        text="\n".join(line.text for line in lines),
    )
