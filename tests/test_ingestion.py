from codecs import BOM_UTF8
from pathlib import Path

import pytest
from pypdf import PdfWriter
from pypdf.errors import PdfReadError

from app.ingestion import (
    PdfChunk,
    PdfPage,
    TextChunk,
    TextLine,
    chunk_pdf_pages,
    chunk_plain_text,
    extract_markdown,
    extract_pdf,
    extract_plain_text,
)


@pytest.mark.parametrize(
    "line_ending", [b"\n", b"\r\n", b"\r"], ids=["lf", "crlf", "cr"]
)
def test_extract_preserves_text_and_source_locations(tmp_path, line_ending):
    path = tmp_path / "download.txt"
    source_id = "runbooks/maintenance.txt"
    content = ["Setup", "", "  café  ", "Restart."]
    encoded = line_ending.join(line.encode("utf-8") for line in content)
    path.write_bytes(BOM_UTF8 + encoded)

    assert extract_plain_text(path, source_id=source_id) == [
        TextLine(source_id, 1, "Setup"),
        TextLine(source_id, 2, ""),
        TextLine(source_id, 3, "  café  "),
        TextLine(source_id, 4, "Restart."),
    ]


@pytest.mark.parametrize(
    ("contents", "expected"),
    [(b"", []), (b"First\n", ["First"]), (b"First\n\n", ["First", ""])],
)
def test_extract_counts_actual_lines_at_end_of_file(tmp_path, contents, expected):
    path = tmp_path / "example.txt"
    path.write_bytes(contents)

    lines = extract_plain_text(path, source_id="example")
    assert [line.text for line in lines] == expected


def test_extract_rejects_invalid_utf8(tmp_path):
    path = tmp_path / "example.txt"
    path.write_bytes(b"valid line\n\xff")

    with pytest.raises(UnicodeDecodeError):
        extract_plain_text(path, source_id="example")


def test_extract_requires_source_id(tmp_path):
    path = tmp_path / "example.txt"
    path.write_text("Some text", encoding="utf-8")

    with pytest.raises(ValueError, match="source_id"):
        extract_plain_text(path, source_id="  ")


def test_chunk_preserves_citations_across_paragraph_breaks(tmp_path):
    path = tmp_path / "runbook.txt"
    source_id = "runbooks/maintenance.txt"
    path.write_text("\nRecovery\n  Restart the service.\n \t\nVerify status.\n")

    chunks = chunk_plain_text(extract_plain_text(path, source_id=source_id))

    assert chunks == [
        TextChunk(source_id, 2, 3, "Recovery\n  Restart the service."),
        TextChunk(source_id, 5, 5, "Verify status."),
    ]


def test_chunk_splits_long_paragraph_without_losing_lines():
    source_id = "runbook"
    lines = (TextLine(source_id, number, str(number)) for number in range(10, 15))

    assert chunk_plain_text(lines, max_lines=2) == [
        TextChunk(source_id, 10, 11, "10\n11"),
        TextChunk(source_id, 12, 13, "12\n13"),
        TextChunk(source_id, 14, 14, "14"),
    ]


def test_chunk_splits_when_source_changes_or_line_numbers_have_a_gap():
    lines = [
        TextLine("first", 1, "First source"),
        TextLine("second", 2, "Second source"),
        TextLine("second", 4, "After a gap"),
    ]

    assert chunk_plain_text(lines) == [
        TextChunk("first", 1, 1, "First source"),
        TextChunk("second", 2, 2, "Second source"),
        TextChunk("second", 4, 4, "After a gap"),
    ]


def test_chunk_returns_no_chunks_for_empty_or_whitespace_only_input():
    assert chunk_plain_text([]) == []
    assert chunk_plain_text([TextLine("runbook", 1, " \t")]) == []


def test_chunk_rejects_nonpositive_line_limit():
    with pytest.raises(ValueError, match="max_lines"):
        chunk_plain_text([], max_lines=0)


def test_extract_markdown_preserves_block_ranges_and_source_text(tmp_path):
    path = tmp_path / "download.md"
    source_id = "runbooks/maintenance.md"
    source_lines = [
        "# Maintenance",
        "",
        "Vérify the **service**.",
        "Check its status.",
        "",
        "- First step",
        "  - Nested step",
        "",
        "```text",
        "# This is code",
        "",
        "  still code",
        "```",
        "",
        "Done.",
    ]
    path.write_bytes(BOM_UTF8 + "\r\n".join(source_lines).encode("utf-8"))

    assert extract_markdown(path, source_id=source_id) == [
        TextChunk(source_id, 1, 1, "# Maintenance"),
        TextChunk(source_id, 3, 4, "Vérify the **service**.\nCheck its status."),
        TextChunk(source_id, 6, 8, "- First step\n  - Nested step\n"),
        TextChunk(source_id, 9, 13, "```text\n# This is code\n\n  still code\n```"),
        TextChunk(source_id, 15, 15, "Done."),
    ]


def test_extract_markdown_preserves_blank_final_line_in_unclosed_fence(tmp_path):
    path = tmp_path / "runbook.md"
    path.write_text("```text\noutput\n\n", encoding="utf-8")

    assert extract_markdown(path, source_id="runbook") == [
        TextChunk("runbook", 1, 3, "```text\noutput\n"),
    ]


def test_extract_markdown_returns_no_chunks_for_blank_document(tmp_path):
    path = tmp_path / "runbook.md"
    path.write_text("\n \t\n", encoding="utf-8")

    assert extract_markdown(path, source_id="runbook") == []


def test_extract_pdf_preserves_page_numbers_across_blank_page():
    path = Path(__file__).with_name("fixtures") / "pdf-pagination.pdf"
    source_id = "runbooks/maintenance.pdf"

    pages = extract_pdf(path, source_id=source_id)
    citations = [
        (page.source_id, page.page_number, page.text.strip()) for page in pages
    ]

    assert citations == [
        (source_id, 1, "Restart the service."),
        (source_id, 3, "Verify the status."),
    ]


def test_extract_pdf_returns_no_pages_for_blank_document(tmp_path):
    path = tmp_path / "blank.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=300, height=160)
    writer.write(path)

    assert extract_pdf(path, source_id="blank") == []


def test_extract_pdf_rejects_malformed_file(tmp_path):
    path = tmp_path / "broken.pdf"
    path.write_bytes(b"not a PDF")

    with pytest.raises(PdfReadError):
        extract_pdf(path, source_id="broken")


def test_chunk_pdf_preserves_pages_across_splits():
    source_id = "runbooks/maintenance.pdf"
    pages = [
        PdfPage(source_id, 1, "Recovery\nRestart the service.\nCheck the log.\n"),
        PdfPage(source_id, 3, "Verify status.\n\nRecord the result.\n"),
    ]

    assert chunk_pdf_pages(pages, max_lines=2) == [
        PdfChunk(source_id, 1, "Recovery\nRestart the service."),
        PdfChunk(source_id, 1, "Check the log."),
        PdfChunk(source_id, 3, "Verify status."),
        PdfChunk(source_id, 3, "Record the result."),
    ]


def test_chunk_pdf_rejects_nonpositive_line_limit_without_pages():
    with pytest.raises(ValueError, match="max_lines"):
        chunk_pdf_pages([], max_lines=0)
