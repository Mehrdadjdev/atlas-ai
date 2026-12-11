from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class TextLine:
    source_id: str
    line_number: int
    text: str


def extract_plain_text(path: Path, *, source_id: str) -> list[TextLine]:
    """Read UTF-8 text with its original one-based line locations."""
    if not source_id.strip():
        raise ValueError("source_id must contain a document identifier")

    with path.open(encoding="utf-8-sig", newline=None) as document:
        return [
            TextLine(source_id, line_number, line.removesuffix("\n"))
            for line_number, line in enumerate(document, start=1)
        ]
