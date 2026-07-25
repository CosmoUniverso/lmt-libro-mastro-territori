import pytest

from app.config import Settings, validate_runtime_settings


def test_pilot_rejects_default_secret():
    settings = Settings(
        environment="pilot",
        secret_key="development-only-change-me",
        database_url="postgresql+psycopg://user:password@db/database",
    )
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        validate_runtime_settings(settings)


def test_pilot_rejects_sqlite():
    settings = Settings(
        environment="pilot",
        secret_key="x" * 48,
        database_url="sqlite:///./data/test.db",
    )
    with pytest.raises(RuntimeError, match="PostgreSQL"):
        validate_runtime_settings(settings)


def test_pilot_accepts_strong_local_postgresql_configuration():
    settings = Settings(
        environment="pilot",
        secret_key="x" * 48,
        database_url="postgresql+psycopg://user:password@db/database",
        app_timezone="Europe/Rome",
    )
    validate_runtime_settings(settings)
