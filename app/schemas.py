from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


CopyKindLiteral = Literal["physical", "digital"]
RoleNameLiteral = Literal["admin", "territory_department", "operator", "viewer"]
TerritoryBookLiteral = Literal["ordinary", "commercial"]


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


class MovementChangeRequest(BaseModel):
    action: Literal["correct", "cancel", "restore", "return_date", "undo_return"]
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")
    reason: str = Field(min_length=5, max_length=500)
    person_id: str = ""
    territory_id: str = ""
    copy_kinds: list[CopyKindLiteral] = Field(default_factory=list, max_length=2)
    copy_kind: CopyKindLiteral | None = None
    checked_out_on: str = ""
    returned_on: str = ""
    notes: str = Field(default="", max_length=4000)
    campaign_id: str = ""
    tag_ids: list[str] = Field(default_factory=list, max_length=50)
    confirm: bool = False


class TerritoryCreate(BaseModel):
    number: int = Field(gt=0)
    title: str | None = None
    book: TerritoryBookLiteral = "ordinary"


class TerritoryZoneCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class TerritoryZoneUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    active: bool | None = None


class TerritoryZoneAssignment(BaseModel):
    zone_id: str


class PersonCreate(BaseModel):
    display_name: str = Field(min_length=1, max_length=200)
    notes: str | None = Field(default=None, max_length=4000)
    confirm_homonym: bool = False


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


class CatalogRevisionCreate(BaseModel):
    book: TerritoryBookLiteral
    mode: Literal["initial", "update"] = "initial"
    label: str = Field(min_length=1, max_length=200)


class CatalogPublishRequest(BaseModel):
    confirmed: bool


class TerritoryNavigationUpdate(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    address: str | None = Field(default=None, max_length=500)


class TerritoryShareCreate(BaseModel):
    duration_hours: int = Field(default=24, ge=1, le=720)
    content_mode: Literal["image", "pdf", "link"] = "image"
    download_allowed: bool = True
    include_addresses: bool = False
    max_accesses: int | None = Field(default=None, ge=1, le=10000)


class ManualTerritoryCreate(BaseModel):
    number: int = Field(gt=0)
    book: TerritoryBookLiteral = "ordinary"
    zone_name: str = Field(min_length=1, max_length=120)
    title: str | None = Field(default=None, max_length=200)
    notes: str | None = None
    is_special: bool = True


class TerritoryMetadataUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    notes: str | None = None
    active: bool | None = None
    special: bool | None = None
    clear_title_override: bool = False
    clear_active_override: bool = False
    clear_special_override: bool = False


class TenantConfigurationUpdate(BaseModel):
    my_maps_general_url: str | None = Field(default=None, max_length=1000)
    my_maps_commercial_url: str | None = Field(default=None, max_length=1000)
    overdue_months: int | None = Field(default=None, ge=1, le=24)
