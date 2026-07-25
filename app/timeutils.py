from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from app.config import get_settings


def local_timezone() -> ZoneInfo:
    return ZoneInfo(get_settings().app_timezone)


def ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def parse_local_datetime(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=local_timezone())
    return parsed.astimezone(timezone.utc)


def to_local(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return ensure_utc(value).astimezone(local_timezone())


def format_local(value: datetime | None, format_string: str = "%d/%m/%Y %H:%M") -> str:
    local = to_local(value)
    return local.strftime(format_string) if local else ""


def local_input_now() -> str:
    return datetime.now(local_timezone()).strftime("%Y-%m-%dT%H:%M")
