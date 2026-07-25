from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


_DEFAULT_SECRET = "development-only-change-me"


class Settings(BaseSettings):
    app_name: str = "LMT - Libro Mastro Territori"
    app_version: str = "0.5.0"
    environment: str = "development"
    secret_key: str = _DEFAULT_SECRET
    database_url: str = "sqlite:///./data/mastro.db"
    data_root: Path = Path("./data")
    overdue_months: int = 3
    session_https_only: bool = False
    session_max_age_seconds: int = 12 * 60 * 60
    auto_create_schema: bool = True
    allowed_hosts: str = "*"
    app_timezone: str = "Europe/Rome"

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

    @property
    def allowed_host_list(self) -> list[str]:
        values = [item.strip() for item in self.allowed_hosts.split(",") if item.strip()]
        return values or ["*"]


def validate_runtime_settings(settings: Settings) -> None:
    """Fail closed for server deployments while keeping local tests/dev simple."""

    environment = settings.environment.strip().casefold()
    if environment not in {"development", "test", "pilot", "production"}:
        raise RuntimeError(f"ENVIRONMENT non valido: {settings.environment}")

    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    try:
        ZoneInfo(settings.app_timezone)
    except ZoneInfoNotFoundError as exc:
        raise RuntimeError(f"APP_TIMEZONE non valida: {settings.app_timezone}") from exc

    if settings.overdue_months < 1 or settings.overdue_months > 24:
        raise RuntimeError("OVERDUE_MONTHS deve essere compreso tra 1 e 24")
    if settings.session_max_age_seconds < 900:
        raise RuntimeError("SESSION_MAX_AGE_SECONDS deve essere almeno 900")

    if environment in {"pilot", "production"}:
        if settings.secret_key == _DEFAULT_SECRET or len(settings.secret_key) < 32:
            raise RuntimeError("SECRET_KEY deve essere casuale e lunga almeno 32 caratteri")
        if settings.database_url.startswith("sqlite"):
            raise RuntimeError("Pilot e produzione richiedono PostgreSQL; SQLite è solo per sviluppo/test")


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.data_root.mkdir(parents=True, exist_ok=True)
    for name in ("documents", "exports", "generator_runs", "backups"):
        (settings.data_root / name).mkdir(parents=True, exist_ok=True)
    return settings
