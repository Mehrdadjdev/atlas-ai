"""Enable the vector extension.

Revision ID: 97b54cfccc34
Revises: None
Create Date: 2026-12-11 22:04:28.633028
"""

from collections.abc import Sequence

from alembic import op

revision: str = "97b54cfccc34"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Enable pgvector in this database."""
    op.execute("CREATE EXTENSION vector")


def downgrade() -> None:
    """Remove pgvector only when nothing depends on it."""
    op.execute("DROP EXTENSION vector RESTRICT")
