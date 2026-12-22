from __future__ import annotations

from app import operation_models  # noqa: F401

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
    canceled = "canceled"


class TerritoryBook(str, enum.Enum):
    ordinary = "ordinary"
    commercial = "commercial"


class GenerationStatus(str, enum.Enum):
    running = "running"
    completed = "completed"
    failed = "failed"
    skipped = "skipped"


class GenerationMode(str, enum.Enum):
    bootstrap_reset = "bootstrap_reset"
    incremental = "incremental"


class CatalogRevisionStatus(str, enum.Enum):
    staging = "staging"
    validated = "validated"
    published = "published"
    failed = "failed"
    canceled = "canceled"
    superseded = "superseded"
    rolled_back = "rolled_back"


class CatalogSourceType(str, enum.Enum):
    imported = "imported"
    generated = "generated"
    manual = "manual"


class CatalogImportMode(str, enum.Enum):
    initial = "initial"
    update = "update"


class TerritoryAssetKind(str, enum.Enum):
    image_front = "image_front"
    image_back = "image_back"
    pdf = "pdf"
    table = "table"
    map = "map"
    source_workbook = "source_workbook"
    source_map = "source_map"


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
    can_manage_movements: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"), nullable=False)
    can_manage_people: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"), nullable=False)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    temporary_password_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    roles: Mapped[list[Role]] = relationship(secondary=user_roles, back_populates="users")
    api_tokens: Mapped[list[ApiToken]] = relationship(back_populates="user", cascade="all, delete-orphan")

    @property
    def territory_light(self) -> bool:
        return self.has_role("territory_light")

    @property
    def can_operate_desk(self) -> bool:
        return self.has_role("admin", "operator", "territory_department", "territory_light")

    @property
    def manages_movements(self) -> bool:
        return not self.territory_light and (
            self.has_role("admin") or (self.has_role("operator") and self.can_manage_movements))

    @property
    def manages_people(self) -> bool:
        return not self.territory_light and (
            self.has_role("admin") or (self.has_role("operator") and self.can_manage_people))

    def has_role(self, *names: str) -> bool:
        owned = {role.name for role in self.roles}
        if "congregation_admin" in owned:
            owned.add("admin")
        if "admin" in owned:
            owned.add("congregation_admin")
        return bool(owned.intersection(names))


class TenantConfiguration(Base):
    __tablename__ = "tenant_configuration"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: "default")
    my_maps_general_url: Mapped[str | None] = mapped_column(String(1000))
    my_maps_commercial_url: Mapped[str | None] = mapped_column(String(1000))
    overdue_months: Mapped[int | None] = mapped_column(Integer)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)
    updated_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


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
    __table_args__ = (
        UniqueConstraint("normalized_name"),
        Index("ix_territory_zones_normalized_name", "normalized_name", unique=True),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(120), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    territories: Mapped[list[Territory]] = relationship(back_populates="zone")


class Territory(Base):
    __tablename__ = "territories"
    __table_args__ = (
        Index("uq_territories_book_number", "book", "number", unique=True),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    number: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    book: Mapped[TerritoryBook] = mapped_column(
        Enum(TerritoryBook, native_enum=False), default=TerritoryBook.ordinary, nullable=False, index=True
    )
    zone_id: Mapped[str] = mapped_column(ForeignKey("territory_zones.id", ondelete="RESTRICT"), nullable=False, index=True)
    title: Mapped[str | None] = mapped_column(String(200))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_special: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    manual_overrides: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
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
    catalog_revision_id: Mapped[str | None] = mapped_column(
        ForeignKey("catalog_revisions.id", ondelete="SET NULL"), index=True
    )
    start_latitude: Mapped[float | None] = mapped_column(Float)
    start_longitude: Mapped[float | None] = mapped_column(Float)
    start_address: Mapped[str | None] = mapped_column(String(500))
    start_source: Mapped[str | None] = mapped_column(String(50))
    map_center_latitude: Mapped[float | None] = mapped_column(Float)
    map_center_longitude: Mapped[float | None] = mapped_column(Float)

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
    revision_snapshots: Mapped[list[TerritoryRevision]] = relationship(
        back_populates="territory", cascade="all, delete-orphan"
    )
    assets: Mapped[list[TerritoryAsset]] = relationship(back_populates="territory", cascade="all, delete-orphan")
    share_links: Mapped[list[TerritoryShareLink]] = relationship(
        back_populates="territory", cascade="all, delete-orphan"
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
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"), nullable=False)


class Assignment(Base):
    __tablename__ = "assignments"
    __table_args__ = (
        Index("uq_open_assignment_per_territory", "territory_id", unique=True,
              postgresql_where=text("status = 'open'"), sqlite_where=text("status = 'open'")),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    territory_id: Mapped[str] = mapped_column(ForeignKey("territories.id", ondelete="RESTRICT"), nullable=False)
    person_id: Mapped[str] = mapped_column(ForeignKey("people.id", ondelete="RESTRICT"), nullable=False)
    campaign_id: Mapped[str | None] = mapped_column(ForeignKey("campaigns.id", ondelete="SET NULL"))
    checked_out_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    canceled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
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

    @property
    def recorded_copies(self) -> list["AssignmentCopy"]:
        return [
            link for link in self.copies
            if link.voided_at is None or link.voided_at == self.canceled_at
        ]


class OperatorLayout(Base):
    __tablename__ = "operator_layouts"

    role: Mapped[str] = mapped_column(String(40), primary_key=True)
    configuration: Mapped[dict] = mapped_column(JSON, nullable=False)


class AssignmentCopy(Base):
    __tablename__ = "assignment_copies"
    __table_args__ = (
        UniqueConstraint("assignment_id", "copy_id", name="uq_assignment_copy_pair"),
        Index(
            "uq_open_assignment_per_copy",
            "copy_id",
            unique=True,
            postgresql_where=text("returned_at IS NULL AND voided_at IS NULL"),
            sqlite_where=text("returned_at IS NULL AND voided_at IS NULL"),
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    assignment_id: Mapped[str] = mapped_column(ForeignKey("assignments.id", ondelete="CASCADE"), nullable=False)
    copy_id: Mapped[str] = mapped_column(ForeignKey("territory_copies.id", ondelete="RESTRICT"), nullable=False)
    checked_out_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    returned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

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
        UniqueConstraint("generation_run_id", "territory_id", "source_key", name="uq_generation_address_source_key"),
        UniqueConstraint("territory_id", "sequence", name="uq_territory_address_sequence"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    territory_id: Mapped[str] = mapped_column(ForeignKey("territories.id", ondelete="CASCADE"), nullable=False, index=True)
    generation_run_id: Mapped[str | None] = mapped_column(
        ForeignKey("generation_runs.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    catalog_revision_id: Mapped[str | None] = mapped_column(
        ForeignKey("catalog_revisions.id", ondelete="SET NULL"), index=True
    )
    source_key: Mapped[str] = mapped_column(String(64), nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    zone: Mapped[str | None] = mapped_column(String(200))
    street: Mapped[str | None] = mapped_column(String(300))
    civic: Mapped[str | None] = mapped_column(String(100))
    full_address: Mapped[str] = mapped_column(String(500), nullable=False, index=True)
    families: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    has_porter: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    geocoding: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    territory: Mapped[Territory] = relationship(back_populates="addresses")
    generation_run: Mapped[GenerationRun | None] = relationship()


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
    catalog_revision_id: Mapped[str | None] = mapped_column(
        ForeignKey("catalog_revisions.id", ondelete="SET NULL"), index=True
    )

    territory: Mapped[Territory] = relationship(back_populates="documents")
    generation_run: Mapped[GenerationRun | None] = relationship()


class CatalogRevision(Base):
    __tablename__ = "catalog_revisions"
    __table_args__ = (
        Index(
            "uq_catalog_published_book",
            "book",
            unique=True,
            postgresql_where=text("status = 'published'"),
            sqlite_where=text("status = 'published'"),
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    book: Mapped[TerritoryBook] = mapped_column(Enum(TerritoryBook, native_enum=False), nullable=False, index=True)
    label: Mapped[str] = mapped_column(String(200), nullable=False)
    source_type: Mapped[CatalogSourceType] = mapped_column(
        Enum(CatalogSourceType, native_enum=False), default=CatalogSourceType.imported, nullable=False
    )
    import_mode: Mapped[CatalogImportMode] = mapped_column(
        Enum(CatalogImportMode, native_enum=False), default=CatalogImportMode.initial, nullable=False
    )
    status: Mapped[CatalogRevisionStatus] = mapped_column(
        Enum(CatalogRevisionStatus, native_enum=False), default=CatalogRevisionStatus.staging, nullable=False, index=True
    )
    parent_revision_id: Mapped[str | None] = mapped_column(
        ForeignKey("catalog_revisions.id", ondelete="SET NULL"), index=True
    )
    source_generation_run_id: Mapped[str | None] = mapped_column(
        ForeignKey("generation_runs.id", ondelete="SET NULL"), index=True
    )
    staging_dir: Mapped[str] = mapped_column(String(1000), nullable=False)
    published_dir: Mapped[str | None] = mapped_column(String(1000))
    workbook_path: Mapped[str | None] = mapped_column(String(1000))
    source_map_path: Mapped[str | None] = mapped_column(String(1000))
    global_map_path: Mapped[str | None] = mapped_column(String(1000))
    media_archive_path: Mapped[str | None] = mapped_column(String(1000))
    backup_path: Mapped[str | None] = mapped_column(String(1000))
    workbook_sha256: Mapped[str | None] = mapped_column(String(64))
    map_sha256: Mapped[str | None] = mapped_column(String(64))
    media_archive_sha256: Mapped[str | None] = mapped_column(String(64))
    territory_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    address_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    family_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    blocking_error_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    warning_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    validation_report: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    diff_report: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    published_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    territory_snapshots: Mapped[list[TerritoryRevision]] = relationship(
        back_populates="catalog_revision", cascade="all, delete-orphan"
    )
    assets: Mapped[list[TerritoryAsset]] = relationship(back_populates="catalog_revision", cascade="all, delete-orphan")


class TerritoryRevision(Base):
    __tablename__ = "territory_revisions"
    __table_args__ = (
        UniqueConstraint("catalog_revision_id", "book", "number", name="uq_revision_book_number"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    catalog_revision_id: Mapped[str] = mapped_column(
        ForeignKey("catalog_revisions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    territory_id: Mapped[str | None] = mapped_column(
        ForeignKey("territories.id", ondelete="SET NULL"), index=True
    )
    book: Mapped[TerritoryBook] = mapped_column(Enum(TerritoryBook, native_enum=False), nullable=False)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str | None] = mapped_column(String(200))
    zone_name: Mapped[str | None] = mapped_column(String(120))
    family_count: Mapped[int] = mapped_column(Integer, nullable=False)
    address_count: Mapped[int] = mapped_column(Integer, nullable=False)
    quality: Mapped[str | None] = mapped_column(String(100))
    source_status: Mapped[str | None] = mapped_column(String(100))
    route_km: Mapped[float | None] = mapped_column(Float)
    walking_diameter_km: Mapped[float | None] = mapped_column(Float)
    start_latitude: Mapped[float | None] = mapped_column(Float)
    start_longitude: Mapped[float | None] = mapped_column(Float)
    start_address: Mapped[str | None] = mapped_column(String(500))
    snapshot: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    catalog_revision: Mapped[CatalogRevision] = relationship(back_populates="territory_snapshots")
    territory: Mapped[Territory | None] = relationship(back_populates="revision_snapshots")


class TerritoryAsset(Base):
    __tablename__ = "territory_assets"
    __table_args__ = (
        UniqueConstraint(
            "catalog_revision_id", "territory_number", "kind", "version",
            name="uq_revision_territory_asset_kind_version",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    catalog_revision_id: Mapped[str] = mapped_column(
        ForeignKey("catalog_revisions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    territory_id: Mapped[str | None] = mapped_column(
        ForeignKey("territories.id", ondelete="CASCADE"), index=True
    )
    territory_number: Mapped[int | None] = mapped_column(Integer, index=True)
    kind: Mapped[TerritoryAssetKind] = mapped_column(Enum(TerritoryAssetKind, native_enum=False), nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    original_name: Mapped[str | None] = mapped_column(String(500))
    storage_path: Mapped[str] = mapped_column(String(1000), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(150), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    is_published: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    download_allowed: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    created_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    catalog_revision: Mapped[CatalogRevision] = relationship(back_populates="assets")
    territory: Mapped[Territory | None] = relationship(back_populates="assets")


class TerritoryShareLink(Base):
    __tablename__ = "territory_share_links"
    __table_args__ = (
        UniqueConstraint("token_hash"),
        Index("ix_territory_share_links_token_hash", "token_hash", unique=True),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    territory_id: Mapped[str] = mapped_column(ForeignKey("territories.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    token_prefix: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    content_mode: Mapped[str] = mapped_column(String(30), default="image", nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    max_accesses: Mapped[int | None] = mapped_column(Integer)
    access_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    download_allowed: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    include_addresses: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    created_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    territory: Mapped[Territory] = relationship(back_populates="share_links")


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


class LegacyV2ImportedRow(Base):
    """Tracciamento immutabile degli identificatori origine per import ripetibili."""
    __tablename__ = "legacy_v2_imported_rows"
    __table_args__ = (
        UniqueConstraint("source_system", "source_row_id", name="uq_legacy_v2_source_row"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    source_system: Mapped[str] = mapped_column(String(80), nullable=False)
    source_row_id: Mapped[str] = mapped_column(String(36), nullable=False)
    source_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    source_baseline_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    source_copy_kind: Mapped[str] = mapped_column(String(12), nullable=False)
    assignment_id: Mapped[str] = mapped_column(
        ForeignKey("assignments.id", ondelete="RESTRICT"), nullable=False, unique=True
    )
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    manually_edited: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class LegacyV2SuppressedRow(Base):
    """Riga V2 rimossa intenzionalmente: impedisce la reimportazione silenziosa."""
    __tablename__ = "legacy_v2_suppressed_rows"
    __table_args__ = (UniqueConstraint("source_system", "source_row_id", name="uq_legacy_v2_suppressed_source"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    source_system: Mapped[str] = mapped_column(String(80), nullable=False)
    source_row_id: Mapped[str] = mapped_column(String(36), nullable=False)
    deleted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    actor_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
