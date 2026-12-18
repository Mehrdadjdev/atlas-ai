from functools import cache

from fastapi import Request
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL, Engine, create_engine, text


class DatabaseSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="POSTGRES_", env_file=".env", extra="ignore"
    )

    host: str = "127.0.0.1"
    port: int = 5432
    user: str = "atlas_ai"
    db: str = "atlas_ai"
    password: SecretStr = Field(min_length=1)


def create_database_engine(settings: DatabaseSettings) -> Engine:
    url = URL.create(
        "postgresql+psycopg",
        username=settings.user,
        password=settings.password.get_secret_value(),
        host=settings.host,
        port=settings.port,
        database=settings.db,
    )
    return create_engine(url)


@cache
def workspace_engine(database: str | None = None) -> Engine:
    settings = DatabaseSettings()
    if database:
        settings = settings.model_copy(update={"db": database})
    return create_database_engine(settings)


def get_database_engine(request: Request) -> Engine:
    grant = request.state.grant
    return workspace_engine(grant.database if grant else None)


def main() -> None:
    engine = create_database_engine(DatabaseSettings())
    try:
        with engine.connect() as connection:
            result = connection.execute(text("SELECT 1")).scalar_one()
        print(f"PostgreSQL SELECT 1 returned {result}")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
