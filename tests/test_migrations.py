from io import StringIO
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config


@pytest.mark.parametrize(
    ("migrate", "target", "statement"),
    [
        (command.upgrade, "97b54cfccc34", "CREATE EXTENSION vector;"),
        (command.downgrade, "97b54cfccc34:base", "DROP EXTENSION vector RESTRICT;"),
    ],
)
def test_vector_revision_generates_sql_without_database_password(
    monkeypatch, migrate, target, statement
):
    monkeypatch.setenv("POSTGRES_PASSWORD", "")
    output = StringIO()
    config = Config(
        toml_file=Path(__file__).resolve().parents[1] / "pyproject.toml",
        output_buffer=output,
    )

    migrate(config, target, sql=True)

    assert statement in output.getvalue()


def test_document_storage_revision_creates_fixed_size_vector_column():
    output = StringIO()
    config = Config(
        toml_file=Path(__file__).resolve().parents[1] / "pyproject.toml",
        output_buffer=output,
    )

    command.upgrade(config, "97b54cfccc34:00230cb919cd", sql=True)

    sql = output.getvalue()
    assert "CREATE TABLE documents" in sql
    assert "CREATE TABLE document_chunks" in sql
    assert "embedding VECTOR(384) NOT NULL" in sql
    assert "ck_document_chunks_citation" in sql
