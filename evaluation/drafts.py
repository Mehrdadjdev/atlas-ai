"""Record what the evidence model proposed, before Atlas verifies the quotes.

One quote that is not in its passage turns the whole answer into an abstention, and a
report then shows only the abstention. The recorder keeps every raw draft, so a report
can count rejected quotes and say how each one differs from the passage.
"""

import re
from collections import Counter

from app.answers import EvidenceDraft, _passage_wording

ACCEPTED = ("verbatim", "whitespace")


def _only(pattern: str, text: str) -> str:
    return "".join(re.findall(pattern, text)).casefold()


def compare(quote: str, number: int, passages: list[str]) -> str:
    """Name how a proposed quote relates to the passage it points at.

    The first two results pass verification. The others are rejected: the passage
    number is out of range, the quote sits in another passage, it differs only in
    punctuation or case, only in its digits, or in its wording.
    """
    if number > len(passages):
        return "no-passage"
    text = passages[number - 1]
    if quote in text:
        return "verbatim"
    if _passage_wording(quote, text) is not None:
        return "whitespace"
    if any(_passage_wording(quote, other) is not None for other in passages):
        return "other-passage"
    if _only(r"[^\W_]", quote) in _only(r"[^\W_]", text):
        return "punctuation"
    letters = _only(r"[^\W\d_]", quote)
    if letters and letters in _only(r"[^\W\d_]", text):
        return "digits"
    return "wording"


class RecordingSelector:
    """Pass calls through to an evidence selector and keep each draft it returns."""

    def __init__(self, inner, *, hide_sections: bool = False):
        self.inner = inner
        self.hide_sections = hide_sections
        self.calls: list[dict] = []

    def __getattr__(self, name: str):
        return getattr(self.inner, name)

    def select_evidence(
        self, question: str, passages: list[str], sections: list[str | None]
    ) -> EvidenceDraft:
        if self.hide_sections:
            sections = [None] * len(passages)
        draft = self.inner.select_evidence(question, passages, sections)
        self.calls.append(
            {
                "sections_shown": any(sections),
                "quotes": [
                    {
                        "passage": selected.passage,
                        "quote": selected.quote,
                        "match": compare(selected.quote, selected.passage, passages),
                    }
                    for selected in draft.evidence
                ],
            }
        )
        return draft

    def take(self) -> list[dict]:
        """Return the drafts recorded since the last call and start a new list."""
        calls, self.calls = self.calls, []
        return calls


def summarize_drafts(rows: list[dict]) -> dict:
    """Count rejected quotes and the answerable questions that lost their answer to one."""
    quotes = [
        quote for row in rows for call in row["drafts"] for quote in call["quotes"]
    ]
    rejected = [quote["match"] for quote in quotes if quote["match"] not in ACCEPTED]
    lost = [
        row
        for row in rows
        if row["expected_status"] == "answered"
        and row["response"]["status"] == "abstained"
        and any(
            quote["match"] not in ACCEPTED
            for call in row["drafts"]
            for quote in call["quotes"]
        )
    ]
    return {
        "quotes_proposed": len(quotes),
        "quotes_rejected": len(rejected),
        "rejected_by_kind": dict(sorted(Counter(rejected).items())),
        "answers_lost_to_rejected_quote": [row["id"] for row in lost],
        "answers_lost_to_digits": [
            row["id"]
            for row in lost
            if any(
                quote["match"] == "digits"
                for call in row["drafts"]
                for quote in call["quotes"]
            )
        ],
    }
