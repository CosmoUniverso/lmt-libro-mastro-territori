from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "LMT - Libro Mastro Territori"
    app_version: str = "0.4.0"
    environment: str = "development"
    secret_key: str = "development-only-change-me"
    database_url: str = "sqlite:///./data/mastro.db"
    data_root: Path = Path("./data")
    overdue_months: int = 3
    session_https_only: bool = False
    auto_create_schema: bool = True

    # Integrazione locale con Generatore di Territori.
    generator_enabled: bool = False
    generator_python: str = "python"
    generator_script: Path = Path("./integrations/generatore_territori/engine/territori_migliorato_v13.py")
    generator_input: Path | None = None
    generator_sheet: str = "Master indirizzi"
    generator_config: Path | None = None
    generator_graph: Path | None = None
    generator_seed_cache: Path | None = None
    generator_walking_cache: Path | None = None
    generator_city: str = "Milano"
    generator_country: str = "Italia"
    generator_allow_suspicious: bool = False
    generator_timeout_seconds: int = 1800
    generator_auto_mode: str = "bootstrap_reset"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


@lru_cache

def get_settings() -> Settings:
    settings = Settings()
    settings.data_root.mkdir(parents=True, exist_ok=True)
    for name in ("documents", "exports", "generator_runs", "backups"):
        (settings.data_root / name).mkdir(parents=True, exist_ok=True)
    return settings
