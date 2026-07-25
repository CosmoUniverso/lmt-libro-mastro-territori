from __future__ import annotations

import enum
import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Enum,
    ForeignKey,
    Float,
    Index,
    Integer,
    JSON,
    String,
    Table,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def uuid_str() -> str:
    return str(uuid.uuid4())


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class CopyKind(str, enum.Enum):
    physical = "physical"
    digital = "digital"


class AssignmentStatus(str, enum.Enum):
    open = "open"
    completed = "completed"


class GenerationStatus(str, enum.Enum):
    running = "running"
    completed = "completed"
    failed = "failed"
    skipped = "skipped"


class GenerationMode(str, enum.Enum):
    bootstrap_reset = "bootstrap_reset"
    incremental = "incremental"


user_roles = Table(
    "user_roles",
    Base.metadata,
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("role_id", ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True),
)

assignment_tags = Table(
    "assignment_tags",
    Base.metadata,
    Column("assignment_id", ForeignKey("assignments.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
)


class Role(Base):
    __tablename__ = "roles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(String(255))

    users: Mapped[list[User]] = relationship(secondary=user_roles, back_populates="roles")


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    username: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    email: Mapped[str | None] = mapped_column(String(255), unique=True)
    password_hash: Mapped[str] = mapped_column(String(512), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    roles: Mapped[list[Role]] = relationship(secondary=user_roles, back_populates="users")
    api_tokens: Mapped[list[ApiToken]] = relationship(back_populates="user", cascade="all, delete-orphan")

    def has_role(self, *names: str) -> bool:
        owned = {role.name for role in self.roles}
        return bool(owned.intersection(names))


class ApiToken(Base):
    __tablename__ = "api_tokens"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    prefix: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped[User] = relationship(back_populates="api_tokens")


class Person(Base):
    __tablename__ = "people"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    display_name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    normalized_name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class TerritoryZone(Base):
    __tablename__ = "territory_zones"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    territories: Mapped[list[Territory]] = relationship(back_populates="zone")


class Territory(Base):
    __tablename__ = "territories"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    number: Mapped[int] = mapped_column(Integer, unique=True, nullable=False, index=True)
    zone_id: Mapped[str] = mapped_column(ForeignKey("territory_zones.id", ondelete="RESTRICT"), nullable=False, index=True)
    title: Mapped[str | None] = mapped_column(String(200))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    source_generation_run_id: Mapped[str | None] = mapped_column(
        ForeignKey("generation_runs.id", ondelete="SET NULL"), index=True
    )
    family_count: Mapped[int | None] = mapped_column(Integer)
    address_count: Mapped[int | None] = mapped_column(Integer)
    quality: Mapped[str | None] = mapped_column(String(100))
    source_status: Mapped[str | None] = mapped_column(String(100))
    route_km: Mapped[float | None] = mapped_column(Float)
    walking_diameter_km: Mapped[float | None] = mapped_column(Float)

    source_generation_run: Mapped[GenerationRun | None] = relationship(back_populates="territories")
    zone: Mapped[TerritoryZone] = relationship(back_populates="territories")
    copies: Mapped[list[TerritoryCopy]] = relationship(back_populates="territory", cascade="all, delete-orphan")
    assignments: Mapped[list[Assignment]] = relationship(back_populates="territory")
    documents: Mapped[list[TerritoryDocumentVersion]] = relationship(
        back_populates="territory", cascade="all, delete-orphan"
    )
    addresses: Mapped[list[TerritoryAddress]] = relationship(
        back_populates="territory", cascade="all, delete-orphan", order_by="TerritoryAddress.sequence"
    )


class TerritoryCopy(Base):
    __tablename__ = "territory_copies"
    __table_args__ = (UniqueConstraint("territory_id", "kind", name="uq_territory_copy_kind"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    territory_id: Mapped[str] = mapped_column(ForeignKey("territories.id", ondelete="CASCADE"), nullable=False)
    kind: Mapped[CopyKind] = mapped_column(Enum(CopyKind, native_enum=False), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    territory: Mapped[Territory] = relationship(back_populates="copies")
    assignment_links: Mapped[list[AssignmentCopy]] = relationship(back_populates="copy")


class Campaign(Base):
    __tablename__ = "campaigns"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    name: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Tag(Base):
    __tablename__ = "tags"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)


class Assignment(Base):
    __tablename__ = "assignments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    territory_id: Mapped[str] = mapped_column(ForeignKey("territories.id", ondelete="RESTRICT"), nullable=False)
    person_id: Mapped[str] = mapped_column(ForeignKey("people.id", ondelete="RESTRICT"), nullable=False)
    campaign_id: Mapped[str | None] = mapped_column(ForeignKey("campaigns.id", ondelete="SET NULL"))
    checked_out_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    status: Mapped[AssignmentStatus] = mapped_column(
        Enum(AssignmentStatus, native_enum=False), default=AssignmentStatus.open, nullable=False
    )
    notes: Mapped[str | None] = mapped_column(Text)
    created_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    closed_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    territory: Mapped[Territory] = relationship(back_populates="assignments")
    person: Mapped[Person] = relationship()
    campaign: Mapped[Campaign | None] = relationship()
    copies: Mapped[list[AssignmentCopy]] = relationship(back_populates="assignment", cascade="all, delete-orphan")
    tags: Mapped[list[Tag]] = relationship(secondary=assignment_tags)


class AssignmentCopy(Base):
    __tablename__ = "assignment_copies"
    __table_args__ = (
        UniqueConstraint("assignment_id", "copy_id", name="uq_assignment_copy_pair"),
        Index(
            "uq_open_assignment_per_copy",
            "copy_id",
            unique=True,
            postgresql_where=text("returned_at IS NULL"),
            sqlite_where=text("returned_at IS NULL"),
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    assignment_id: Mapped[str] = mapped_column(ForeignKey("assignments.id", ondelete="CASCADE"), nullable=False)
    copy_id: Mapped[str] = mapped_column(ForeignKey("territory_copies.id", ondelete="RESTRICT"), nullable=False)
    checked_out_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    returned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)

    assignment: Mapped[Assignment] = relationship(back_populates="copies")
    copy: Mapped[TerritoryCopy] = relationship(back_populates="assignment_links")


class GenerationRun(Base):
    __tablename__ = "generation_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    status: Mapped[GenerationStatus] = mapped_column(
        Enum(GenerationStatus, native_enum=False), default=GenerationStatus.running, nullable=False, index=True
    )
    mode: Mapped[GenerationMode] = mapped_column(
        Enum(GenerationMode, native_enum=False), default=GenerationMode.bootstrap_reset, nullable=False
    )
    generator_version: Mapped[str | None] = mapped_column(String(100))
    source_path: Mapped[str] = mapped_column(String(1000), nullable=False)
    source_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    output_dir: Mapped[str | None] = mapped_column(String(1000))
    workbook_path: Mapped[str | None] = mapped_column(String(1000))
    global_map_path: Mapped[str | None] = mapped_column(String(1000))
    log_path: Mapped[str | None] = mapped_column(String(1000))
    report: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text)
    created_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    territories: Mapped[list[Territory]] = relationship(back_populates="source_generation_run")


class TerritoryAddress(Base):
    __tablename__ = "territory_addresses"
    __table_args__ = (
        UniqueConstraint("generation_run_id", "source_key", name="uq_generation_address_source_key"),
        UniqueConstraint("territory_id", "sequence", name="uq_territory_address_sequence"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    territory_id: Mapped[str] = mapped_column(ForeignKey("territories.id", ondelete="CASCADE"), nullable=False, index=True)
    generation_run_id: Mapped[str] = mapped_column(ForeignKey("generation_runs.id", ondelete="RESTRICT"), nullable=False, index=True)
    source_key: Mapped[str] = mapped_column(String(64), nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    zone: Mapped[str | None] = mapped_column(String(200))
    street: Mapped[str | None] = mapped_column(String(300))
    civic: Mapped[str | None] = mapped_column(String(100))
    full_address: Mapped[str] = mapped_column(String(500), nullable=False, index=True)
    families: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    has_porter: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    geocoding: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    territory: Mapped[Territory] = relationship(back_populates="addresses")
    generation_run: Mapped[GenerationRun] = relationship()


class TerritoryDocumentVersion(Base):
    __tablename__ = "territory_document_versions"
    __table_args__ = (UniqueConstraint("territory_id", "version", name="uq_territory_document_version"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    territory_id: Mapped[str] = mapped_column(ForeignKey("territories.id", ondelete="CASCADE"), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    map_path: Mapped[str | None] = mapped_column(String(500))
    table_path: Mapped[str | None] = mapped_column(String(500))
    combined_pdf_path: Mapped[str | None] = mapped_column(String(500))
    sha256: Mapped[str | None] = mapped_column(String(64))
    is_published: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    created_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    generation_run_id: Mapped[str | None] = mapped_column(
        ForeignKey("generation_runs.id", ondelete="SET NULL"), index=True
    )

    territory: Mapped[Territory] = relationship(back_populates="documents")
    generation_run: Mapped[GenerationRun | None] = relationship()


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    assignment_id: Mapped[str | None] = mapped_column(ForeignKey("assignments.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(100), nullable=False)
    message: Mapped[str] = mapped_column(String(500), nullable=False)
    dedupe_key: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    actor_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    entity_id: Mapped[str | None] = mapped_column(String(36), index=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
