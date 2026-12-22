from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app import __version__


_DEFAULT_SECRET = "development-only-change-me"


class Settings(BaseSettings):
    app_name: str = "LMT - Libro Mastro Territori"
    environment: str = "development"
    development_sandbox: bool = False
    secret_key: str = _DEFAULT_SECRET
    tenant_credential_key: str | None = None
    database_url: str = "sqlite:///./data/mastro.db"
    multi_tenant_enabled: bool = False
    control_database_url: str = "sqlite:///./data/control.db"
    tenant_database_backend: str = "sqlite"
    tenant_database_admin_url: str | None = None
    tenant_database_url_template: str = "postgresql+psycopg://{db_user}:{db_password}@127.0.0.1:5432/{db_name}"
    tenant_temporary_password_hours: int = 24
    data_root: Path = Path("./data")
    overdue_months: int = 3
    session_https_only: bool = False
    session_max_age_seconds: int = 12 * 60 * 60
    auto_create_schema: bool = True
    allowed_hosts: str = "*"
    pin_private_hosts: str = ""
    pin_private_networks: str = ""
    public_base_url: str = ""
    public_hosts: str = ""
    trusted_proxy_ips: str = ""
    enforce_https: bool = False
    app_timezone: str = "Europe/Rome"
    update_check_seconds: int = 60
    card_congregation_name: str | None = None

    # Collegamenti cartografici esterni configurabili. Lasciare vuoti per nasconderli.
    my_maps_general_url: str | None = None
    my_maps_commercial_url: str | None = None

    # Integrazione locale con Generatore di Territori.
    generator_enabled: bool = False
    generator_python: str = "python"
    generator_script: Path = Path("./integrations/generatore_territori/engine/territori_migliorato_v13.py")
    generator_private_root: Path = Path("/private/generator")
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

    # Importazione sicura dei cataloghi territoriali.
    catalog_xlsx_max_bytes: int = 100 * 1024 * 1024
    catalog_html_max_bytes: int = 100 * 1024 * 1024
    catalog_media_file_max_bytes: int = 500 * 1024 * 1024
    catalog_session_max_bytes: int = 1536 * 1024 * 1024
    catalog_single_media_max_bytes: int = 25 * 1024 * 1024
    catalog_zip_extracted_max_bytes: int = 1024 * 1024 * 1024
    catalog_max_files: int = 1000
    catalog_antivirus_command: str | None = None
    catalog_antivirus_required: bool = False
    # Nelle installazioni con dati reali i link anonimi sono opt-in.
    public_share_links_enabled: bool = False
    share_link_default_hours: int = 24
    share_link_max_hours: int = 24 * 30

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @property
    def app_version(self) -> str:
        return __version__


    @field_validator("my_maps_general_url", "my_maps_commercial_url", mode="before")
    @classmethod
    def validate_my_maps_url(cls, value):
        if value is None or not str(value).strip():
            return None
        clean = str(value).strip()
        parsed = urlparse(clean)
        hostname = (parsed.hostname or "").casefold()
        if parsed.scheme != "https" or not (hostname == "google.com" or hostname.endswith(".google.com")):
            raise ValueError("I collegamenti My Maps devono essere URL HTTPS su un dominio google.com")
        return clean

    @property
    def allowed_host_list(self) -> list[str]:
        values = [item.strip() for item in self.allowed_hosts.split(",") if item.strip()]
        return values or ["*"]


def validate_runtime_settings(settings: Settings) -> None:
    """Fail closed for server deployments while keeping local tests/dev simple."""

    from app.ingress import validate_ingress

    validate_ingress(settings)
    environment = settings.environment.strip().casefold()
    if environment not in {"development", "test", "pilot", "production"}:
        raise RuntimeError(f"ENVIRONMENT non valido: {settings.environment}")

    if settings.pin_private_hosts or settings.pin_private_networks:
        from app.private_pin import configured_private_networks

        hosts = {value.strip().casefold() for value in settings.pin_private_hosts.split(",") if value.strip()}
        allowed = {value.casefold() for value in settings.allowed_host_list}
        if not settings.session_https_only or not hosts or not hosts <= allowed or not configured_private_networks(settings):
            raise RuntimeError("Il PIN richiede HTTPS, host esatti ammessi e reti sorgente private")

    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    try:
        ZoneInfo(settings.app_timezone)
    except ZoneInfoNotFoundError as exc:
        raise RuntimeError(f"APP_TIMEZONE non valida: {settings.app_timezone}") from exc

    if settings.development_sandbox and (environment != "development" or settings.data_root != Path("data")
                                         or settings.tenant_database_backend != "sqlite"):
        raise RuntimeError("Configurazione sandbox ammessa solo nello sviluppo isolato")

    if settings.tenant_database_backend not in {"sqlite", "postgresql"}:
        raise RuntimeError("TENANT_DATABASE_BACKEND deve essere sqlite o postgresql")
    if settings.tenant_temporary_password_hours < 1 or settings.tenant_temporary_password_hours > 168:
        raise RuntimeError("TENANT_TEMPORARY_PASSWORD_HOURS deve essere compreso tra 1 e 168")
    if settings.multi_tenant_enabled and environment in {"pilot", "production"}:
        if settings.control_database_url.startswith("sqlite"):
            raise RuntimeError("In pilot/production il database di controllo deve essere PostgreSQL")
        if settings.tenant_database_backend != "postgresql":
            raise RuntimeError("In pilot/production i database congregazione devono essere PostgreSQL")
        if not settings.tenant_database_admin_url:
            raise RuntimeError("TENANT_DATABASE_ADMIN_URL è obbligatorio per il provisioning PostgreSQL")
        if not settings.tenant_credential_key or len(settings.tenant_credential_key) < 32:
            raise RuntimeError("TENANT_CREDENTIAL_KEY deve essere casuale e lunga almeno 32 caratteri")
    if settings.overdue_months < 1 or settings.overdue_months > 24:
        raise RuntimeError("OVERDUE_MONTHS deve essere compreso tra 1 e 24")
    if settings.session_max_age_seconds < 900:
        raise RuntimeError("SESSION_MAX_AGE_SECONDS deve essere almeno 900")
    catalog_limits = (
        settings.catalog_xlsx_max_bytes, settings.catalog_html_max_bytes,
        settings.catalog_media_file_max_bytes, settings.catalog_session_max_bytes,
        settings.catalog_single_media_max_bytes, settings.catalog_zip_extracted_max_bytes,
        settings.catalog_max_files,
    )
    if any(value <= 0 for value in catalog_limits):
        raise RuntimeError("I limiti di importazione catalogo devono essere positivi")
    if settings.catalog_single_media_max_bytes > settings.catalog_media_file_max_bytes:
        raise RuntimeError("Il limite del singolo media non può superare il limite upload media")
    if settings.catalog_session_max_bytes < max(
        settings.catalog_xlsx_max_bytes, settings.catalog_html_max_bytes, settings.catalog_media_file_max_bytes
    ):
        raise RuntimeError("Il limite totale sessione deve coprire almeno il file singolo più grande")
    if not (1 <= settings.share_link_default_hours <= settings.share_link_max_hours):
        raise RuntimeError("Durata predefinita link temporaneo non valida")

    if environment in {"pilot", "production"}:
        if settings.secret_key == _DEFAULT_SECRET or len(settings.secret_key) < 32:
            raise RuntimeError("SECRET_KEY deve essere casuale e lunga almeno 32 caratteri")
        if settings.database_url.startswith("sqlite"):
            raise RuntimeError("Pilot e produzione richiedono PostgreSQL; SQLite è solo per sviluppo/test")
        if not settings.session_https_only:
            raise RuntimeError("SESSION_HTTPS_ONLY=true è obbligatorio in pilot/production")
        if "*" in settings.allowed_host_list or not settings.allowed_host_list:
            raise RuntimeError("ALLOWED_HOSTS deve elencare esplicitamente i nomi/IP del server")
        if settings.auto_create_schema:
            raise RuntimeError("AUTO_CREATE_SCHEMA=false è obbligatorio: usare migrazioni Alembic")
        if settings.generator_enabled:
            raise RuntimeError("GENERATOR_ENABLED=false: LMT e Generatore restano separati")
        if settings.secret_key == settings.tenant_credential_key:
            raise RuntimeError("SECRET_KEY e TENANT_CREDENTIAL_KEY devono essere indipendenti")
        if settings.secret_key and len(set(settings.secret_key)) < 10:
            raise RuntimeError("SECRET_KEY non appare sufficientemente casuale")
        if settings.tenant_credential_key and len(set(settings.tenant_credential_key)) < 10:
            raise RuntimeError("TENANT_CREDENTIAL_KEY non appare sufficientemente casuale")


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.data_root.mkdir(parents=True, exist_ok=True)
    for name in ("documents", "exports", "generator_runs", "catalog_staging", "catalog_revisions", "backups", "control", "congregations"):
        (settings.data_root / name).mkdir(parents=True, exist_ok=True)
    return settings
