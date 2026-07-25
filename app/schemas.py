from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


CopyKindLiteral = Literal["physical", "digital"]


class CheckoutRequest(BaseModel):
    territory_id: str
    person_id: str
    copy_kinds: list[CopyKindLiteral] = Field(min_length=1, max_length=2)
    checked_out_at: datetime
    notes: str | None = None
    campaign_id: str | None = None


class ReturnRequest(BaseModel):
    returned_at: datetime
    copy_kinds: list[CopyKindLiteral] | None = None


class TerritoryCreate(BaseModel):
    number: int = Field(gt=0)
    title: str | None = None


class PersonCreate(BaseModel):
    display_name: str = Field(min_length=1, max_length=200)
    notes: str | None = None


class GeneratorRunRequest(BaseModel):
    mode: Literal["bootstrap_reset", "incremental"] = "bootstrap_reset"
    if_changed: bool = True
    force: bool = False
