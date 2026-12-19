import re
from dataclasses import dataclass
from typing import Annotated, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import Engine

from app.ingestion import PdfChunk, TextChunk
from app.retrieval import retrieve_reranked

ANSWER_PASSAGE_LIMIT = 4


class EvidenceSelection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    passage: int = Field(ge=1, le=ANSWER_PASSAGE_LIMIT)
    quote: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)
    ]


class EvidenceDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    evidence: list[EvidenceSelection] = Field(max_length=ANSWER_PASSAGE_LIMIT)


class EvidenceSelector(Protocol):
    def select_evidence(
        self, question: str, passages: list[str], sections: list[str | None]
    ) -> EvidenceDraft: ...


@dataclass(frozen=True)
class AnswerCitation:
    number: int
    quote: str
    chunk: TextChunk | PdfChunk


@dataclass(frozen=True)
class Answer:
    status: Literal["answered", "abstained"]
    answer: str | None
    citations: list[AnswerCitation]


def answer_question(
    engine: Engine, selector: EvidenceSelector, *, question: str
) -> Answer:
    hits = retrieve_reranked(engine, query=question, limit=ANSWER_PASSAGE_LIMIT)
    return answer_from_passages(
        selector,
        question=question,
        passages=[hit.chunk for hit in hits],
        sections=[hit.section for hit in hits],
    )


def answer_from_passages(
    selector: EvidenceSelector,
    *,
    question: str,
    passages: list[PdfChunk | TextChunk],
    sections: list[str | None] | None = None,
) -> Answer:
    """Ask for quotes and keep an answer only when each one is in its passage.

    A section names the headings above a passage. The model reads it to tell which
    subject a passage is about. A quote is checked against the passage text alone.
    """
    if not passages:
        return Answer("abstained", None, [])

    draft = selector.select_evidence(
        question,
        [passage.text for passage in passages],
        sections or [None] * len(passages),
    )
    citations = []
    seen = set()
    for selected in draft.evidence:
        if selected.passage > len(passages):
            return Answer("abstained", None, [])
        chunk = passages[selected.passage - 1]
        quote = _passage_wording(selected.quote, chunk.text)
        if quote is None:
            return Answer("abstained", None, [])
        key = (selected.passage, quote)
        if key not in seen:
            seen.add(key)
            citations.append(AnswerCitation(len(citations) + 1, quote, chunk))

    if not citations:
        return Answer("abstained", None, [])

    answer = "\n\n".join(
        f"{citation.quote} [{citation.number}]" for citation in citations
    )
    return Answer("answered", answer, citations)


def _passage_wording(quote: str, text: str) -> str | None:
    """Return the quote as the passage words it, or None when the passage lacks it.

    A model often returns a sentence that wraps across lines with a space in place of
    the line break. Only whitespace may differ. The citation shows the passage's own
    characters, so it stays a verbatim extract.
    """
    if quote in text:
        return quote
    words = r"\s+".join(re.escape(word) for word in quote.split())
    match = re.search(words, text)
    return match.group() if match else None
