from __future__ import annotations

from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth import require_general_api_user
from app.control_db import get_control_db
from app.control_models import GlobalUser
from app.services.congregations import (
    congregation_health,
    list_congregations,
    provision_congregation,
    reset_congregation_admin_password,
    set_congregation_status,
)

router = APIRouter(prefix="/api/v1/general", tags=["general-admin"])


class CongregationCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    slug: str = Field(min_length=1, max_length=60)
    admin_username: str = Field(default="admin", min_length=1, max_length=80)
    admin_email: str | None = None


class CongregationStatusUpdate(BaseModel):
    active: bool


def _payload(row) -> dict:
    return {
        "id": row.id,
        "name": row.name,
        "slug": row.slug,
        "status": row.status.value,
        "database_name": row.database_name,
        "schema_version": row.schema_version,
        "created_at": row.created_at,
        "provisioned_at": row.provisioned_at,
        "last_health_at": row.last_health_at,
        "error_message": row.error_message,
    }


@router.get(
    "/congregations",
    summary="Elenca le congregazioni",
    openapi_extra={"x-required-roles": ["general_admin"]},
)
def congregations_list(
    control: Session = Depends(get_control_db),
    user: GlobalUser = Depends(require_general_api_user),
) -> list[dict]:
    return [_payload(row) for row in list_congregations(control)]


@router.post(
    "/congregations",
    summary="Crea una congregazione isolata",
    openapi_extra={"x-required-roles": ["general_admin"]},
    status_code=201,
)
def congregations_create(
    payload: CongregationCreate,
    control: Session = Depends(get_control_db),
    user: GlobalUser = Depends(require_general_api_user),
) -> dict:
    try:
        row, admin, temporary_password = provision_congregation(
            control,
            name=payload.name,
            slug=payload.slug,
            actor_user_id=user.id,
            admin_username=payload.admin_username,
            admin_email=payload.admin_email,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail={"code": "congregation_conflict", "message": str(exc)}) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail={"code": "provisioning_failed", "message": str(exc)}) from exc
    return {
        "congregation": _payload(row),
        "initial_admin": {
            "username": admin.username,
            "temporary_password": temporary_password,
            "must_change_password": True,
        },
    }


@router.get(
    "/congregations/{congregation_id}",
    summary="Dettaglio congregazione",
    openapi_extra={"x-required-roles": ["general_admin"]},
)
def congregation_get(
    congregation_id: str,
    control: Session = Depends(get_control_db),
    user: GlobalUser = Depends(require_general_api_user),
) -> dict:
    from app.control_models import Congregation

    row = control.get(Congregation, congregation_id)
    if not row:
        raise HTTPException(status_code=404, detail={"code": "congregation_not_found", "message": "Congregazione non trovata"})
    return _payload(row)


@router.post(
    "/congregations/{congregation_id}/status",
    summary="Attiva o sospende una congregazione",
    openapi_extra={"x-required-roles": ["general_admin"]},
)
def congregation_status(
    congregation_id: str,
    payload: CongregationStatusUpdate,
    control: Session = Depends(get_control_db),
    user: GlobalUser = Depends(require_general_api_user),
) -> dict:
    try:
        row = set_congregation_status(
            control, congregation_id=congregation_id, active=payload.active, actor_user_id=user.id
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail={"code": "congregation_not_found", "message": str(exc)}) from exc
    return _payload(row)


@router.post(
    "/congregations/{congregation_id}/health",
    summary="Verifica il database della congregazione",
    openapi_extra={"x-required-roles": ["general_admin"]},
)
def congregation_health_endpoint(
    congregation_id: str,
    control: Session = Depends(get_control_db),
    user: GlobalUser = Depends(require_general_api_user),
) -> dict:
    try:
        return congregation_health(control, congregation_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail={"code": "congregation_not_found", "message": str(exc)}) from exc


@router.post(
    "/congregations/{congregation_id}/admins/{global_user_id}/reset",
    summary="Genera una nuova password temporanea per un amministratore locale",
    openapi_extra={"x-required-roles": ["general_admin"]},
)
def congregation_admin_reset(
    congregation_id: str,
    global_user_id: str,
    control: Session = Depends(get_control_db),
    user: GlobalUser = Depends(require_general_api_user),
) -> dict:
    try:
        row, admin, temporary_password = reset_congregation_admin_password(
            control,
            congregation_id=congregation_id,
            global_user_id=global_user_id,
            actor_user_id=user.id,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=404,
            detail={"code": "congregation_admin_not_found", "message": str(exc)},
        ) from exc
    return {
        "congregation": _payload(row),
        "admin": {
            "id": admin.id,
            "username": admin.username,
            "temporary_password": temporary_password,
            "must_change_password": True,
        },
    }

