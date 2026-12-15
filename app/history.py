from dataclasses import asdict
from datetime import datetime

from pydantic import BaseModel
from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    Engine,
    Identity,
    MetaData,
    Table,
    Text,
    func,
    select,
)
from sqlalchemy.dialects.postgresql import JSONB

from app.answers import Answer

history_metadata = MetaData()
answer_history = Table(
    "answer_history",
    history_metadata,
    Column("id", BigInteger, Identity(), primary_key=True),
    Column("question", Text, nullable=False),
    Column("result", JSONB, nullable=False),
    Column(
        "created_at", DateTime(timezone=True), nullable=False, server_default=func.now()
    ),
)
summary_columns = (
    answer_history.c.id,
    answer_history.c.question,
    answer_history.c.created_at,
)


class HistorySummary(BaseModel):
    id: int
    question: str
    created_at: datetime


class HistoryEntry(HistorySummary):
    result: Answer


def save_answer(engine: Engine, question: str, result: Answer) -> HistoryEntry:
    statement = (
        answer_history.insert()
        .values(question=question, result=asdict(result))
        .returning(*summary_columns)
    )
    with engine.begin() as connection:
        row = connection.execute(statement).mappings().one()
    return HistoryEntry(**row, result=result)


def list_answers(
    engine: Engine, *, before: int | None, limit: int
) -> list[HistorySummary]:
    statement = (
        select(*summary_columns).order_by(answer_history.c.id.desc()).limit(limit)
    )
    if before is not None:
        statement = statement.where(answer_history.c.id < before)
    with engine.connect() as connection:
        return [
            HistorySummary(**row) for row in connection.execute(statement).mappings()
        ]


def read_answer(engine: Engine, entry_id: int) -> HistoryEntry | None:
    statement = select(answer_history).where(answer_history.c.id == entry_id)
    with engine.connect() as connection:
        row = connection.execute(statement).mappings().one_or_none()
    return HistoryEntry(**row) if row is not None else None
