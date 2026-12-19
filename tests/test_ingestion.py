from codecs import BOM_UTF8
from itertools import pairwise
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
    extract_markdown_sections,
    extract_pdf,
    extract_plain_text,
    searchable_text,
)
from app.token_budget import TOKEN_LIMIT, count_tokens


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


SENTENCE = (
    "The relay keeps a copy of every accepted message until the consumer confirms it."
)


def assert_fits_and_covers(chunks, first_line, last_line):
    assert all(count_tokens(chunk.text) <= TOKEN_LIMIT for chunk in chunks)
    assert chunks[0].start_line == first_line
    assert chunks[-1].end_line == last_line
    for previous, following in pairwise(chunks):
        assert following.start_line == previous.end_line + 1


def test_chunk_divides_a_group_the_embedding_model_cannot_read_whole():
    lines = [TextLine("guide", number, SENTENCE) for number in range(1, 21)]

    chunks = chunk_plain_text(lines)

    assert [(chunk.start_line, chunk.end_line) for chunk in chunks] == [
        (1, 10),
        (11, 20),
    ]
    assert chunks[0].text == "\n".join([SENTENCE] * 10)
    assert_fits_and_covers(chunks, 1, 20)


def test_chunk_cuts_one_long_line_between_sentences_and_cites_that_line():
    lines = [
        TextLine("guide", 1, "Intro."),
        TextLine("guide", 2, " ".join([SENTENCE] * 22)),
        TextLine("guide", 3, "Outro."),
    ]

    chunks = chunk_plain_text(lines)

    assert chunks == [
        TextChunk("guide", 1, 1, "Intro."),
        TextChunk("guide", 2, 2, " ".join([SENTENCE] * 11)),
        TextChunk("guide", 2, 2, " ".join([SENTENCE] * 11)),
        TextChunk("guide", 3, 3, "Outro."),
    ]


def test_extract_markdown_divides_a_long_table_at_row_ends(tmp_path):
    path = tmp_path / "codes.md"
    rows = [
        f"| E{number:03} | The relay rejected request type {number}. |"
        for number in range(60)
    ]
    path.write_text(
        "# Codes\n\n| Code | Meaning |\n| --- | --- |\n" + "\n".join(rows) + "\n",
        encoding="utf-8",
    )

    heading, *table = extract_markdown(path, source_id="codes.md")

    assert heading == TextChunk("codes.md", 1, 1, "# Codes")
    assert len(table) > 1
    assert_fits_and_covers(table, 3, 64)
    assert "\n".join(chunk.text for chunk in table).splitlines()[2:] == rows


def test_extract_markdown_divides_a_long_code_block_without_blank_edges(tmp_path):
    path = tmp_path / "commands.md"
    commands = [
        f"relayctl queue inspect --shard {number} --verbose" if number % 5 else ""
        for number in range(1, 81)
    ]
    path.write_text("```sh\n" + "\n".join(commands) + "\n```\n", encoding="utf-8")

    chunks = extract_markdown(path, source_id="commands.md")

    assert len(chunks) > 1
    assert all(count_tokens(chunk.text) <= TOKEN_LIMIT for chunk in chunks)
    assert all(chunk.text == chunk.text.strip("\n") for chunk in chunks)
    assert all(
        chunk.text.count("\n") == chunk.end_line - chunk.start_line for chunk in chunks
    )
    assert [line for chunk in chunks for line in chunk.text.splitlines() if line] == [
        "```sh",
        *[command for command in commands if command],
        "```",
    ]


def test_chunk_pdf_divides_a_page_the_embedding_model_cannot_read_whole():
    page = PdfPage("manual.pdf", 4, "\n".join([SENTENCE] * 20))

    chunks = chunk_pdf_pages([page])

    assert chunks == [
        PdfChunk("manual.pdf", 4, "\n".join([SENTENCE] * 10)),
        PdfChunk("manual.pdf", 4, "\n".join([SENTENCE] * 10)),
    ]


def test_markdown_passages_know_the_headings_they_sit_under(tmp_path):
    path = tmp_path / "gateway.md"
    path.write_text(
        "Preface.\n\n"
        "# Gateway\n\n"
        "Overview.\n\n"
        "## Sandbox tier\n\n"
        "The limit is 40 requests.\n\n"
        "### Bursts\n\n"
        "Rejected.\n\n"
        "## Production tier\n\n"
        "```sh\n# not a heading\n```\n\n"
        "Setext title\n============\n\n"
        "Closing.\n",
        encoding="utf-8",
    )

    chunks, sections = extract_markdown_sections(path, source_id="gateway.md")

    assert chunks == extract_markdown(path, source_id="gateway.md")
    assert list(zip([chunk.text for chunk in chunks], sections, strict=True)) == [
        ("Preface.", None),
        ("# Gateway", None),
        ("Overview.", "Gateway"),
        ("## Sandbox tier", "Gateway"),
        ("The limit is 40 requests.", "Gateway > Sandbox tier"),
        ("### Bursts", "Gateway > Sandbox tier"),
        ("Rejected.", "Gateway > Sandbox tier > Bursts"),
        ("## Production tier", "Gateway"),
        ("```sh\n# not a heading\n```", "Gateway > Production tier"),
        ("Setext title\n============", None),
        ("Closing.", "Setext title"),
    ]
    assert searchable_text("Rejected.", sections[6]) == (
        "Gateway > Sandbox tier > Bursts\nRejected."
    )
    assert searchable_text("Preface.", None) == "Preface."


def test_markdown_passage_keeps_its_boundaries_when_the_section_does_not_fit(tmp_path):
    path = tmp_path / "relay.md"
    title = "Relay retention rules for accepted messages, consumer confirmations, audits and exports"
    paragraph = "\n".join([SENTENCE] * 16)
    path.write_text(f"# Guide\n\n## {title}\n\n{paragraph}\n", encoding="utf-8")
    assert count_tokens(paragraph) <= TOKEN_LIMIT
    assert count_tokens(searchable_text(paragraph, title)) > TOKEN_LIMIT

    chunks, sections = extract_markdown_sections(path, source_id="relay.md")

    assert [chunk.text for chunk in chunks] == ["# Guide", f"## {title}", paragraph]
    assert sections == [None, "Guide", None]


def test_divided_markdown_block_leaves_room_for_its_section(tmp_path):
    path = tmp_path / "relay.md"
    path.write_text(
        "# Relay\n\n## Retention\n\n" + "\n".join([SENTENCE] * 40) + "\n",
        encoding="utf-8",
    )

    chunks, sections = extract_markdown_sections(path, source_id="relay.md")

    parts = list(zip(chunks, sections, strict=True))[2:]
    assert len(parts) == 3
    assert {section for _, section in parts} == {"Relay > Retention"}
    assert_fits_and_covers([chunk for chunk, _ in parts], 5, 44)
    assert all(
        count_tokens(searchable_text(chunk.text, section)) <= TOKEN_LIMIT
        for chunk, section in parts
    )


def test_long_heading_paths_fall_back_to_the_nearest_heading_or_nothing(tmp_path):
    path = tmp_path / "long.md"
    long_title = " ".join(["Retention"] * 63)
    very_long_title = " ".join(["Retention"] * 80)
    path.write_text(
        f"# {long_title}\n\n## Limits\n\nFirst.\n\n### {very_long_title}\n\nSecond.\n",
        encoding="utf-8",
    )

    chunks, sections = extract_markdown_sections(path, source_id="long.md")

    assert dict(zip([chunk.text for chunk in chunks], sections, strict=True)) == {
        f"# {long_title}": None,
        "## Limits": long_title,
        "First.": "Limits",
        f"### {very_long_title}": "Limits",
        "Second.": None,
    }
