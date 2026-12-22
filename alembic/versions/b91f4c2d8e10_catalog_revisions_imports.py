"""catalog revisions, secure imports, assets and share links

Revision ID: b91f4c2d8e10
Revises: 7e3a6d9c2b10
Create Date: 2026-07-27
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "b91f4c2d8e10"
down_revision: Union[str, None] = "7e3a6d9c2b10"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

territory_book = sa.Enum("ordinary", "commercial", name="territorybook", native_enum=False)
catalog_source = sa.Enum("imported", "generated", "manual", name="catalogsourcetype", native_enum=False)
catalog_mode = sa.Enum("initial", "update", name="catalogimportmode", native_enum=False)
catalog_status = sa.Enum(
    "staging", "validated", "published", "failed", "canceled", "superseded", "rolled_back",
    name="catalogrevisionstatus", native_enum=False,
)
asset_kind = sa.Enum(
    "image_front", "image_back", "pdf", "table", "map", "source_workbook", "source_map",
    name="territoryassetkind", native_enum=False,
)


def upgrade() -> None:
    op.create_table(
        "catalog_revisions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("book", territory_book, nullable=False),
        sa.Column("label", sa.String(200), nullable=False),
        sa.Column("source_type", catalog_source, nullable=False, server_default="imported"),
        sa.Column("import_mode", catalog_mode, nullable=False, server_default="initial"),
        sa.Column("status", catalog_status, nullable=False, server_default="staging"),
        sa.Column("parent_revision_id", sa.String(36), sa.ForeignKey("catalog_revisions.id", ondelete="SET NULL")),
        sa.Column("source_generation_run_id", sa.String(36), sa.ForeignKey("generation_runs.id", ondelete="SET NULL")),
        sa.Column("staging_dir", sa.String(1000), nullable=False),
        sa.Column("published_dir", sa.String(1000)),
        sa.Column("workbook_path", sa.String(1000)),
        sa.Column("source_map_path", sa.String(1000)),
        sa.Column("global_map_path", sa.String(1000)),
        sa.Column("media_archive_path", sa.String(1000)),
        sa.Column("backup_path", sa.String(1000)),
        sa.Column("workbook_sha256", sa.String(64)),
        sa.Column("map_sha256", sa.String(64)),
        sa.Column("media_archive_sha256", sa.String(64)),
        sa.Column("territory_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("address_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("family_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("blocking_error_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("warning_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("validation_report", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("diff_report", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("validated_at", sa.DateTime(timezone=True)),
        sa.Column("published_at", sa.DateTime(timezone=True)),
        sa.Column("created_by_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("published_by_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")),
    )
    op.create_index("ix_catalog_revisions_book", "catalog_revisions", ["book"])
    op.create_index("ix_catalog_revisions_status", "catalog_revisions", ["status"])
    op.create_index("ix_catalog_revisions_parent_revision_id", "catalog_revisions", ["parent_revision_id"])
    op.create_index("ix_catalog_revisions_source_generation_run_id", "catalog_revisions", ["source_generation_run_id"])
    op.create_index(
        "uq_catalog_published_book", "catalog_revisions", ["book"], unique=True,
        postgresql_where=sa.text("status = 'published'"), sqlite_where=sa.text("status = 'published'"),
    )

    with op.batch_alter_table("territories") as batch:
        batch.add_column(sa.Column("catalog_revision_id", sa.String(36)))
        batch.add_column(sa.Column("is_special", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch.add_column(sa.Column("manual_overrides", sa.JSON(), nullable=False, server_default=sa.text("'{}'")))
        batch.add_column(sa.Column("start_latitude", sa.Float()))
        batch.add_column(sa.Column("start_longitude", sa.Float()))
        batch.add_column(sa.Column("start_address", sa.String(500)))
        batch.add_column(sa.Column("start_source", sa.String(50)))
        batch.add_column(sa.Column("map_center_latitude", sa.Float()))
        batch.add_column(sa.Column("map_center_longitude", sa.Float()))
        batch.create_foreign_key("fk_territories_catalog_revision", "catalog_revisions", ["catalog_revision_id"], ["id"], ondelete="SET NULL")
        batch.create_index("ix_territories_catalog_revision_id", ["catalog_revision_id"])

    with op.batch_alter_table("territory_addresses") as batch:
        batch.alter_column("generation_run_id", existing_type=sa.String(36), nullable=True)
        batch.add_column(sa.Column("catalog_revision_id", sa.String(36)))
        batch.create_foreign_key("fk_territory_addresses_catalog_revision", "catalog_revisions", ["catalog_revision_id"], ["id"], ondelete="SET NULL")
        batch.create_index("ix_territory_addresses_catalog_revision_id", ["catalog_revision_id"])

    with op.batch_alter_table("territory_document_versions") as batch:
        batch.add_column(sa.Column("catalog_revision_id", sa.String(36)))
        batch.create_foreign_key("fk_territory_documents_catalog_revision", "catalog_revisions", ["catalog_revision_id"], ["id"], ondelete="SET NULL")
        batch.create_index("ix_territory_document_versions_catalog_revision_id", ["catalog_revision_id"])

    op.create_table(
        "territory_revisions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("catalog_revision_id", sa.String(36), sa.ForeignKey("catalog_revisions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("territory_id", sa.String(36), sa.ForeignKey("territories.id", ondelete="SET NULL")),
        sa.Column("book", territory_book, nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(200)),
        sa.Column("zone_name", sa.String(120)),
        sa.Column("family_count", sa.Integer(), nullable=False),
        sa.Column("address_count", sa.Integer(), nullable=False),
        sa.Column("quality", sa.String(100)),
        sa.Column("source_status", sa.String(100)),
        sa.Column("route_km", sa.Float()),
        sa.Column("walking_diameter_km", sa.Float()),
        sa.Column("start_latitude", sa.Float()),
        sa.Column("start_longitude", sa.Float()),
        sa.Column("start_address", sa.String(500)),
        sa.Column("snapshot", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("catalog_revision_id", "book", "number", name="uq_revision_book_number"),
    )
    op.create_index("ix_territory_revisions_catalog_revision_id", "territory_revisions", ["catalog_revision_id"])
    op.create_index("ix_territory_revisions_territory_id", "territory_revisions", ["territory_id"])

    op.create_table(
        "territory_assets",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("catalog_revision_id", sa.String(36), sa.ForeignKey("catalog_revisions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("territory_id", sa.String(36), sa.ForeignKey("territories.id", ondelete="CASCADE")),
        sa.Column("territory_number", sa.Integer()),
        sa.Column("kind", asset_kind, nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("original_name", sa.String(500)),
        sa.Column("storage_path", sa.String(1000), nullable=False),
        sa.Column("mime_type", sa.String(150), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("is_published", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("download_allowed", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.UniqueConstraint(
            "catalog_revision_id", "territory_number", "kind", "version",
            name="uq_revision_territory_asset_kind_version",
        ),
    )
    op.create_index("ix_territory_assets_catalog_revision_id", "territory_assets", ["catalog_revision_id"])
    op.create_index("ix_territory_assets_territory_id", "territory_assets", ["territory_id"])
    op.create_index("ix_territory_assets_territory_number", "territory_assets", ["territory_number"])
    op.create_index("ix_territory_assets_sha256", "territory_assets", ["sha256"])

    op.create_table(
        "territory_share_links",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("territory_id", sa.String(36), sa.ForeignKey("territories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("token_prefix", sa.String(16), nullable=False),
        sa.Column("content_mode", sa.String(30), nullable=False, server_default="image"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.Column("max_accesses", sa.Integer()),
        sa.Column("access_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("download_allowed", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("include_addresses", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")),
    )
    op.create_index("ix_territory_share_links_territory_id", "territory_share_links", ["territory_id"])
    op.create_index("ix_territory_share_links_token_hash", "territory_share_links", ["token_hash"], unique=True)
    op.create_index("ix_territory_share_links_token_prefix", "territory_share_links", ["token_prefix"])
    op.create_index("ix_territory_share_links_expires_at", "territory_share_links", ["expires_at"])


def downgrade() -> None:
    op.drop_table("territory_share_links")
    op.drop_table("territory_assets")
    op.drop_table("territory_revisions")
    with op.batch_alter_table("territory_document_versions") as batch:
        batch.drop_index("ix_territory_document_versions_catalog_revision_id")
        batch.drop_constraint("fk_territory_documents_catalog_revision", type_="foreignkey")
        batch.drop_column("catalog_revision_id")
    with op.batch_alter_table("territory_addresses") as batch:
        batch.drop_index("ix_territory_addresses_catalog_revision_id")
        batch.drop_constraint("fk_territory_addresses_catalog_revision", type_="foreignkey")
        batch.drop_column("catalog_revision_id")
        batch.alter_column("generation_run_id", existing_type=sa.String(36), nullable=False)
    with op.batch_alter_table("territories") as batch:
        batch.drop_index("ix_territories_catalog_revision_id")
        batch.drop_constraint("fk_territories_catalog_revision", type_="foreignkey")
        for name in (
            "map_center_longitude", "map_center_latitude", "start_source", "start_address",
            "start_longitude", "start_latitude", "manual_overrides", "is_special", "catalog_revision_id",
        ):
            batch.drop_column(name)
    op.drop_table("catalog_revisions")
