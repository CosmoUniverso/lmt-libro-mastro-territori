"""generator integration and private mesh maps

Revision ID: 84d2986f6f51
Revises: de09008b2848
Create Date: 2026-07-25 14:20:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "84d2986f6f51"
down_revision: Union[str, None] = "de09008b2848"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "generation_runs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column(
            "status",
            sa.Enum("running", "completed", "failed", "skipped", name="generationstatus", native_enum=False),
            nullable=False,
        ),
        sa.Column(
            "mode",
            sa.Enum("bootstrap_reset", "incremental", name="generationmode", native_enum=False),
            nullable=False,
        ),
        sa.Column("generator_version", sa.String(length=100), nullable=True),
        sa.Column("source_path", sa.String(length=1000), nullable=False),
        sa.Column("source_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("output_dir", sa.String(length=1000), nullable=True),
        sa.Column("workbook_path", sa.String(length=1000), nullable=True),
        sa.Column("global_map_path", sa.String(length=1000), nullable=True),
        sa.Column("log_path", sa.String(length=1000), nullable=True),
        sa.Column("report", sa.JSON(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_by_user_id", sa.String(length=36), nullable=True),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_generation_runs_source_fingerprint"), "generation_runs", ["source_fingerprint"], unique=False)
    op.create_index(op.f("ix_generation_runs_status"), "generation_runs", ["status"], unique=False)

    with op.batch_alter_table("territories") as batch_op:
        batch_op.add_column(sa.Column("source_generation_run_id", sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column("family_count", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("address_count", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("quality", sa.String(length=100), nullable=True))
        batch_op.add_column(sa.Column("source_status", sa.String(length=100), nullable=True))
        batch_op.add_column(sa.Column("route_km", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("walking_diameter_km", sa.Float(), nullable=True))
        batch_op.create_foreign_key(
            "fk_territories_source_generation_run_id_generation_runs",
            "generation_runs",
            ["source_generation_run_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_index(op.f("ix_territories_source_generation_run_id"), ["source_generation_run_id"], unique=False)

    with op.batch_alter_table("territory_document_versions") as batch_op:
        batch_op.add_column(sa.Column("generation_run_id", sa.String(length=36), nullable=True))
        batch_op.create_foreign_key(
            "fk_territory_document_versions_generation_run_id_generation_runs",
            "generation_runs",
            ["generation_run_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_index(
            op.f("ix_territory_document_versions_generation_run_id"),
            ["generation_run_id"],
            unique=False,
        )

    op.create_table(
        "territory_addresses",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("territory_id", sa.String(length=36), nullable=False),
        sa.Column("generation_run_id", sa.String(length=36), nullable=False),
        sa.Column("source_key", sa.String(length=64), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("zone", sa.String(length=200), nullable=True),
        sa.Column("street", sa.String(length=300), nullable=True),
        sa.Column("civic", sa.String(length=100), nullable=True),
        sa.Column("full_address", sa.String(length=500), nullable=False),
        sa.Column("families", sa.Integer(), nullable=False),
        sa.Column("has_porter", sa.Boolean(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("geocoding", sa.String(length=300), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["generation_run_id"], ["generation_runs.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["territory_id"], ["territories.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("generation_run_id", "source_key", name="uq_generation_address_source_key"),
        sa.UniqueConstraint("territory_id", "sequence", name="uq_territory_address_sequence"),
    )
    op.create_index(op.f("ix_territory_addresses_full_address"), "territory_addresses", ["full_address"], unique=False)
    op.create_index(op.f("ix_territory_addresses_generation_run_id"), "territory_addresses", ["generation_run_id"], unique=False)
    op.create_index(op.f("ix_territory_addresses_territory_id"), "territory_addresses", ["territory_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_territory_addresses_territory_id"), table_name="territory_addresses")
    op.drop_index(op.f("ix_territory_addresses_generation_run_id"), table_name="territory_addresses")
    op.drop_index(op.f("ix_territory_addresses_full_address"), table_name="territory_addresses")
    op.drop_table("territory_addresses")

    with op.batch_alter_table("territory_document_versions") as batch_op:
        batch_op.drop_index(op.f("ix_territory_document_versions_generation_run_id"))
        batch_op.drop_constraint(
            "fk_territory_document_versions_generation_run_id_generation_runs", type_="foreignkey"
        )
        batch_op.drop_column("generation_run_id")

    with op.batch_alter_table("territories") as batch_op:
        batch_op.drop_index(op.f("ix_territories_source_generation_run_id"))
        batch_op.drop_constraint("fk_territories_source_generation_run_id_generation_runs", type_="foreignkey")
        batch_op.drop_column("walking_diameter_km")
        batch_op.drop_column("route_km")
        batch_op.drop_column("source_status")
        batch_op.drop_column("quality")
        batch_op.drop_column("address_count")
        batch_op.drop_column("family_count")
        batch_op.drop_column("source_generation_run_id")

    op.drop_index(op.f("ix_generation_runs_status"), table_name="generation_runs")
    op.drop_index(op.f("ix_generation_runs_source_fingerprint"), table_name="generation_runs")
    op.drop_table("generation_runs")
