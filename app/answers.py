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
    def select_evidence(self, question: str, passages: list[str]) -> EvidenceDraft: ...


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
    passages = [
        hit.chunk
        for hit in retrieve_reranked(engine, query=question, limit=ANSWER_PASSAGE_LIMIT)
    ]
    return answer_from_passages(selector, question=question, passages=passages)


def answer_from_passages(
    selector: EvidenceSelector, *, question: str, passages: list[PdfChunk | TextChunk]
) -> Answer:
    if not passages:
        return Answer("abstained", None, [])

    draft = selector.select_evidence(question, [passage.text for passage in passages])
    citations = []
    seen = set()
    for selected in draft.evidence:
        if selected.passage > len(passages):
            return Answer("abstained", None, [])
        chunk = passages[selected.passage - 1]
        if selected.quote not in chunk.text:
            return Answer("abstained", None, [])
        key = (selected.passage, selected.quote)
        if key not in seen:
            seen.add(key)
            citations.append(AnswerCitation(len(citations) + 1, selected.quote, chunk))

    if not citations:
        return Answer("abstained", None, [])

    answer = "\n\n".join(
        f"{citation.quote} [{citation.number}]" for citation in citations
    )
    return Answer("answered", answer, citations)
