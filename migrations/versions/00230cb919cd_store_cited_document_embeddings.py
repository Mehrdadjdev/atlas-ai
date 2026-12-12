"""Store cited document embeddings.

Revision ID: 00230cb919cd
Revises: 97b54cfccc34
Create Date: 2026-12-12 18:07:26.193287
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import VECTOR

revision: str = "00230cb919cd"
down_revision: str | Sequence[str] | None = "97b54cfccc34"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create document and passage tables."""
    op.create_table(
        "documents",
        sa.Column("source_id", sa.Text(), primary_key=True),
        sa.Column("embedding_model", sa.Text(), nullable=False),
        sa.Column("embedding_revision", sa.Text(), nullable=False),
    )
    op.create_table(
        "document_chunks",
        sa.Column(
            "source_id",
            sa.Text(),
            sa.ForeignKey("documents.source_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("position", sa.Integer(), primary_key=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("start_line", sa.Integer()),
        sa.Column("end_line", sa.Integer()),
        sa.Column("page_number", sa.Integer()),
        sa.Column("embedding", VECTOR(384), nullable=False),
        sa.CheckConstraint("position >= 0", name="ck_document_chunks_position"),
        sa.CheckConstraint(
            "(page_number IS NOT NULL AND page_number >= 1 "
            "AND start_line IS NULL AND end_line IS NULL) OR "
            "(page_number IS NULL AND start_line IS NOT NULL AND end_line IS NOT NULL "
            "AND start_line >= 1 AND end_line >= start_line)",
            name="ck_document_chunks_citation",
        ),
    )


def downgrade() -> None:
    """Drop the passage and document tables."""
    op.drop_table("document_chunks")
    op.drop_table("documents")
