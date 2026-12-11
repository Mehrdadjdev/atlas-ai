from codecs import BOM_UTF8

import pytest

from app.ingestion import TextLine, extract_plain_text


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
