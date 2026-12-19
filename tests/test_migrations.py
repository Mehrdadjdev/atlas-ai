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


def test_keyword_revision_generates_index_and_passage_search_terms():
    output = StringIO()
    config = Config(
        toml_file=Path(__file__).resolve().parents[1] / "pyproject.toml",
        output_buffer=output,
    )

    command.upgrade(config, "00230cb919cd:1a6ae0b0b87f", sql=True)

    sql = output.getvalue()
    assert "GENERATED ALWAYS AS (to_tsvector('pg_catalog.english', text)) STORED" in sql
    assert "USING gin (search_terms)" in sql


def test_section_revision_rebuilds_search_terms_with_the_section():
    output = StringIO()
    config = Config(
        toml_file=Path(__file__).resolve().parents[1] / "pyproject.toml",
        output_buffer=output,
    )

    command.upgrade(config, "48ab5979ac24:c3d94f7a21be", sql=True)

    sql = output.getvalue()
    assert "ADD COLUMN section TEXT" in sql
    assert "DROP COLUMN search_terms" in sql
    assert "coalesce(section, '') || ' ' || text" in sql
    assert "USING gin (search_terms)" in sql
