from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models import (
    Assignment,
    AssignmentStatus,
    Campaign,
    Person,
    Tag,
    Territory,
    TerritoryAddress,
    TerritoryBook,
    TerritoryZone,
)


@dataclass
class SearchResults:
    query: str
    book: str
    territories: list[Territory] = field(default_factory=list)
    addresses: list[TerritoryAddress] = field(default_factory=list)
    people: list[Person] = field(default_factory=list)
    assignments: list[Assignment] = field(default_factory=list)
    campaigns: list[Campaign] = field(default_factory=list)
    tags: list[Tag] = field(default_factory=list)

    @property
    def total(self) -> int:
        return sum(len(value) for value in (
            self.territories, self.addresses, self.people,
            self.assignments, self.campaigns, self.tags,
        ))


def _like(value: str) -> str:
    return f"%{value.strip().casefold()}%"


def global_search(
    db: Session,
    *,
    query: str,
    zone_id: str | None = None,
    status: str | None = None,
    book: str | TerritoryBook = TerritoryBook.ordinary,
    limit_per_group: int = 50,
    include_addresses: bool = True,
) -> SearchResults:
    selected_book = book if isinstance(book, TerritoryBook) else TerritoryBook(book)
    q = query.strip()
    if not q and not zone_id and not status:
        return SearchResults(query="", book=selected_book.value)
    pattern = _like(q) if q else None

    territory_stmt = (
        select(Territory)
        .join(Territory.zone)
        .options(selectinload(Territory.zone))
        .where(Territory.book == selected_book)
        .order_by(Territory.number)
        .limit(limit_per_group)
    )
    if zone_id:
        territory_stmt = territory_stmt.where(Territory.zone_id == zone_id)
    if pattern:
        territory_stmt = territory_stmt.where(or_(
            func.lower(cast(Territory.number, String)).like(pattern),
            func.lower(func.coalesce(Territory.title, "")).like(pattern),
            func.lower(func.coalesce(Territory.notes, "")).like(pattern),
            func.lower(TerritoryZone.name).like(pattern),
        ))

    address_stmt = (
        select(TerritoryAddress)
        .join(TerritoryAddress.territory)
        .options(selectinload(TerritoryAddress.territory).selectinload(Territory.zone))
        .where(Territory.book == selected_book)
        .order_by(Territory.number, TerritoryAddress.sequence)
        .limit(limit_per_group)
    )
    if zone_id:
        address_stmt = address_stmt.where(Territory.zone_id == zone_id)
    if pattern:
        address_stmt = address_stmt.where(or_(
            func.lower(func.coalesce(TerritoryAddress.full_address, "")).like(pattern),
            func.lower(func.coalesce(TerritoryAddress.street, "")).like(pattern),
            func.lower(func.coalesce(TerritoryAddress.civic, "")).like(pattern),
            func.lower(func.coalesce(TerritoryAddress.zone, "")).like(pattern),
            func.lower(cast(Territory.number, String)).like(pattern),
        ))

    people_stmt = select(Person).order_by(Person.display_name).limit(limit_per_group)
    if pattern:
        people_stmt = people_stmt.where(or_(
            func.lower(Person.display_name).like(pattern),
            func.lower(func.coalesce(Person.notes, "")).like(pattern),
        ))
    elif zone_id or status:
        people_stmt = people_stmt.where(False)

    assignment_stmt = (
        select(Assignment)
        .join(Assignment.territory)
        .join(Assignment.person)
        .outerjoin(Assignment.campaign)
        .options(
            selectinload(Assignment.territory).selectinload(Territory.zone),
            selectinload(Assignment.person),
            selectinload(Assignment.campaign),
            selectinload(Assignment.tags),
        )
        .where(Territory.book == selected_book)
        .order_by(Assignment.checked_out_at.desc())
        .limit(limit_per_group)
    )
    if zone_id:
        assignment_stmt = assignment_stmt.where(Territory.zone_id == zone_id)
    if status in {state.value for state in AssignmentStatus}:
        assignment_stmt = assignment_stmt.where(Assignment.status == AssignmentStatus(status))
    if pattern:
        assignment_stmt = assignment_stmt.where(or_(
            func.lower(Person.display_name).like(pattern),
            func.lower(cast(Territory.number, String)).like(pattern),
            func.lower(func.coalesce(Territory.title, "")).like(pattern),
            func.lower(func.coalesce(Assignment.notes, "")).like(pattern),
            func.lower(func.coalesce(Campaign.name, "")).like(pattern),
            Assignment.tags.any(func.lower(Tag.name).like(pattern)),
        ))

    campaigns_stmt = select(Campaign).order_by(Campaign.name).limit(limit_per_group)
    tags_stmt = select(Tag).order_by(Tag.name).limit(limit_per_group)
    if pattern:
        campaigns_stmt = campaigns_stmt.where(or_(
            func.lower(Campaign.name).like(pattern),
            func.lower(func.coalesce(Campaign.description, "")).like(pattern),
        ))
        tags_stmt = tags_stmt.where(func.lower(Tag.name).like(pattern))
    else:
        campaigns_stmt = campaigns_stmt.where(False)
        tags_stmt = tags_stmt.where(False)

    return SearchResults(
        query=q,
        book=selected_book.value,
        territories=list(db.scalars(territory_stmt).unique().all()),
        addresses=list(db.scalars(address_stmt).unique().all()) if include_addresses else [],
        people=list(db.scalars(people_stmt).unique().all()),
        assignments=list(db.scalars(assignment_stmt).unique().all()),
        campaigns=list(db.scalars(campaigns_stmt).unique().all()),
        tags=list(db.scalars(tags_stmt).unique().all()),
    )
