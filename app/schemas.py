from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


CopyKindLiteral = Literal["physical", "digital"]
RoleNameLiteral = Literal["admin", "territory_department", "operator", "viewer"]


class CheckoutRequest(BaseModel):
    territory_id: str
    person_id: str
    copy_kinds: list[CopyKindLiteral] = Field(min_length=1, max_length=2)
    checked_out_at: datetime
    notes: str | None = None
    campaign_id: str | None = None
    tag_ids: list[str] = Field(default_factory=list, max_length=50)


class ReturnRequest(BaseModel):
    returned_at: datetime
    copy_kinds: list[CopyKindLiteral] | None = None


class TerritoryCreate(BaseModel):
    number: int = Field(gt=0)
    title: str | None = None


class TerritoryZoneCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class TerritoryZoneUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    active: bool | None = None


class TerritoryZoneAssignment(BaseModel):
    zone_id: str


class PersonCreate(BaseModel):
    display_name: str = Field(min_length=1, max_length=200)
    notes: str | None = None


class PersonStatusUpdate(BaseModel):
    active: bool


class CampaignCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None


class CampaignStatusUpdate(BaseModel):
    active: bool


class TagCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class UserCreate(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=10, max_length=256)
    email: str | None = Field(default=None, max_length=255)
    roles: list[RoleNameLiteral] = Field(default_factory=lambda: ["viewer"], min_length=1)


class UserRolesUpdate(BaseModel):
    roles: list[RoleNameLiteral] = Field(min_length=1)


class UserStatusUpdate(BaseModel):
    active: bool


class GeneratorRunRequest(BaseModel):
    mode: Literal["bootstrap_reset", "incremental"] = "bootstrap_reset"
    if_changed: bool = True
    force: bool = False
