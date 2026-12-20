"""Divide a passage into numbered units that an evidence model can point at.

A model that copies a quote can change it on the way: "400 days" came back as
"40:00 days", and verification then rejected a correct answer. A model that returns
unit numbers copies nothing. Atlas cuts each quote out of the passage itself.

A unit is one sentence of prose, or one list item, table row, heading or line of code.
Prose may be wrapped across lines, so a sentence can span a line break.
"""

import re

_FENCE = re.compile(r"\s*(?:```|~~~)")
_STRUCTURE = re.compile(r"\s*(?:[-*+]\s|\d+[.)]\s|\||#|>)")
_TABLE_RULE = re.compile(r"\s*\|?(?:\s*:?-+:?\s*\|)+\s*:?-*:?\s*$")
_SENTENCE_END = re.compile(r"[.!?][\"')\]]?(\s+)(?=[\"'`(\[]?[A-Z0-9])")


def split_units(text: str) -> list[tuple[int, int]]:
    """Return the start and end of each unit, in order and without overlap."""
    spans: list[tuple[int, int]] = []
    prose: tuple[int, int] | None = None
    fenced = False
    offset = 0

    def close_prose() -> None:
        nonlocal prose
        if prose is not None:
            spans.extend(_sentences(text, *prose))
            prose = None

    for line in text.splitlines(keepends=True):
        start, offset = offset, offset + len(line)
        body = line.strip()
        first = start + len(line) - len(line.lstrip())
        last = first + len(body)
        fence = _FENCE.match(line) is not None
        if fence or fenced or not body or _STRUCTURE.match(line):
            close_prose()
            if fence:
                fenced = not fenced
            elif body and not (not fenced and _TABLE_RULE.match(line)):
                spans.append((first, last))
        else:
            prose = (prose[0] if prose else first, last)
    close_prose()
    return spans


def _sentences(text: str, start: int, end: int) -> list[tuple[int, int]]:
    spans = []
    for gap in _SENTENCE_END.finditer(text, start, end):
        spans.append((start, gap.start(1)))
        start = gap.end(1)
    spans.append((start, end))
    return spans
