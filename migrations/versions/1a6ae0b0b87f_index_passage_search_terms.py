"""Index passage search terms.

Revision ID: 1a6ae0b0b87f
Revises: 00230cb919cd
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import TSVECTOR

revision: str = "1a6ae0b0b87f"
down_revision: str | Sequence[str] | None = "00230cb919cd"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "document_chunks",
        sa.Column(
            "search_terms",
            TSVECTOR,
            sa.Computed("to_tsvector('pg_catalog.english', text)", persisted=True),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_document_chunks_search_terms",
        "document_chunks",
        ["search_terms"],
        postgresql_using="gin",
    )


def downgrade() -> None:
    op.drop_index("ix_document_chunks_search_terms", table_name="document_chunks")
    op.drop_column("document_chunks", "search_terms")
