from __future__ import annotations

from urllib.parse import urlparse

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import TenantConfiguration
from app.services.audit import record_audit


def _validate_google_url(value: str | None) -> str | None:
    if value is None or not value.strip():
        return None
    clean = value.strip()
    parsed = urlparse(clean)
    hostname = (parsed.hostname or "").casefold()
    if parsed.scheme != "https" or not (hostname == "google.com" or hostname.endswith(".google.com")):
        raise ValueError("Il collegamento My Maps deve essere HTTPS su un dominio google.com")
    return clean


def get_tenant_configuration(db: Session, *, create: bool = False) -> TenantConfiguration | None:
    row = db.get(TenantConfiguration, "default")
    if row is None and create:
        row = TenantConfiguration(id="default")
        db.add(row)
        db.flush()
    return row


def effective_map_links(db: Session) -> tuple[str | None, str | None]:
    settings = get_settings()
    if not settings.multi_tenant_enabled:
        return settings.my_maps_general_url, settings.my_maps_commercial_url
    row = get_tenant_configuration(db)
    return (
        row.my_maps_general_url if row else None,
        row.my_maps_commercial_url if row else None,
    )


def effective_overdue_months(db: Session) -> int:
    settings = get_settings()
    if not settings.multi_tenant_enabled:
        return settings.overdue_months
    row = get_tenant_configuration(db)
    return row.overdue_months if row and row.overdue_months is not None else settings.overdue_months


def update_tenant_configuration(
    db: Session,
    *,
    actor_user_id: str | None,
    my_maps_general_url: str | None,
    my_maps_commercial_url: str | None,
    overdue_months: int | None,
) -> TenantConfiguration:
    if overdue_months is not None and not 1 <= overdue_months <= 24:
        raise ValueError("I mesi di ritardo devono essere compresi tra 1 e 24")
    row = get_tenant_configuration(db, create=True)
    assert row is not None
    previous = {
        "my_maps_general_url": row.my_maps_general_url,
        "my_maps_commercial_url": row.my_maps_commercial_url,
        "overdue_months": row.overdue_months,
    }
    row.my_maps_general_url = _validate_google_url(my_maps_general_url)
    row.my_maps_commercial_url = _validate_google_url(my_maps_commercial_url)
    row.overdue_months = overdue_months
    row.updated_by_user_id = actor_user_id
    record_audit(
        db,
        actor_user_id=actor_user_id,
        action="tenant.configuration_updated",
        entity_type="tenant_configuration",
        entity_id=row.id,
        payload={
            "before": previous,
            "after": {
                "my_maps_general_url": row.my_maps_general_url,
                "my_maps_commercial_url": row.my_maps_commercial_url,
                "overdue_months": row.overdue_months,
            },
        },
    )
    db.commit()
    db.refresh(row)
    return row
