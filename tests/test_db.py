import pytest
from pydantic import ValidationError

from app.db import DatabaseSettings, create_database_engine


def test_engine_loads_postgres_settings_from_dotenv(tmp_path, monkeypatch):
    for field in ("HOST", "PORT", "USER", "DB", "PASSWORD"):
        monkeypatch.delenv(f"POSTGRES_{field}", raising=False)

    password = "example+@:/?%"
    env_file = tmp_path / ".env"
    env_file.write_text(
        "POSTGRES_HOST=localhost\n"
        "POSTGRES_PORT=5433\n"
        "POSTGRES_USER=test_user\n"
        "POSTGRES_DB=test_db\n"
        f"POSTGRES_PASSWORD={password}\n"
        "UNRELATED_SETTING=ignored\n",
        encoding="utf-8",
    )

    engine = create_database_engine(DatabaseSettings(_env_file=env_file))

    assert engine.url.drivername == "postgresql+psycopg"
    assert engine.url.host == "localhost"
    assert engine.url.port == 5433
    assert engine.url.username == "test_user"
    assert engine.url.database == "test_db"
    assert engine.url.password == password
    assert password not in str(engine.url)


@pytest.mark.parametrize("password", [None, ""])
def test_database_password_is_required(monkeypatch, password):
    if password is None:
        monkeypatch.delenv("POSTGRES_PASSWORD", raising=False)
    else:
        monkeypatch.setenv("POSTGRES_PASSWORD", password)

    with pytest.raises(ValidationError, match="password"):
        DatabaseSettings(_env_file=None)
