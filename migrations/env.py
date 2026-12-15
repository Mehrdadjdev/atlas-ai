from alembic import context

from app.db import DatabaseSettings, create_database_engine
from app.document_store import metadata
from app.history import history_metadata

target_metadata = [metadata, history_metadata]


def run_migrations_offline() -> None:
    context.configure(
        dialect_name="postgresql", literal_binds=True, target_metadata=target_metadata
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = create_database_engine(DatabaseSettings())
    try:
        with engine.connect() as connection:
            context.configure(connection=connection, target_metadata=target_metadata)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
