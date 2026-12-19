"""Store passage sections and index them for keyword search.

Revision ID: c3d94f7a21be
Revises: 48ab5979ac24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import TSVECTOR

revision: str = "c3d94f7a21be"
down_revision: str | Sequence[str] | None = "48ab5979ac24"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SECTION_TERMS = (
    "to_tsvector('pg_catalog.english', coalesce(section, '') || ' ' || text)"
)
TEXT_TERMS = "to_tsvector('pg_catalog.english', text)"


def upgrade() -> None:
    op.add_column("document_chunks", sa.Column("section", sa.Text))
    _replace_search_terms(SECTION_TERMS)


def downgrade() -> None:
    _replace_search_terms(TEXT_TERMS)
    op.drop_column("document_chunks", "section")


def _replace_search_terms(expression: str) -> None:
    # A generated column's expression is replaced by rebuilding the column.
    op.drop_index("ix_document_chunks_search_terms", table_name="document_chunks")
    op.drop_column("document_chunks", "search_terms")
    op.add_column(
        "document_chunks",
        sa.Column(
            "search_terms",
            TSVECTOR,
            sa.Computed(expression, persisted=True),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_document_chunks_search_terms",
        "document_chunks",
        ["search_terms"],
        postgresql_using="gin",
    )
