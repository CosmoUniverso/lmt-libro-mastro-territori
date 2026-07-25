"""territory zone tags and mandatory assignment

Revision ID: c3f5b1a7d942
Revises: 84d2986f6f51
Create Date: 2026-07-25 19:10:00
"""
from datetime import datetime, timezone
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c3f5b1a7d942"
down_revision: Union[str, None] = "84d2986f6f51"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_DEFAULTS = (
    ("00000000-0000-0000-0000-000000000001", "Zona da definire", "zona da definire"),
    ("00000000-0000-0000-0000-000000000002", "Zona Centro", "zona centro"),
    ("00000000-0000-0000-0000-000000000003", "Zona Barona", "zona barona"),
    ("00000000-0000-0000-0000-000000000004", "Zona Gratosoglio", "zona gratosoglio"),
)


def upgrade() -> None:
    op.create_table(
        "territory_zones",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("normalized_name", sa.String(length=120), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
        sa.UniqueConstraint("normalized_name"),
    )
    op.create_index("ix_territory_zones_normalized_name", "territory_zones", ["normalized_name"], unique=True)

    zones = sa.table(
        "territory_zones",
        sa.column("id", sa.String),
        sa.column("name", sa.String),
        sa.column("normalized_name", sa.String),
        sa.column("is_active", sa.Boolean),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )
    now = datetime.now(timezone.utc)
    op.bulk_insert(
        zones,
        [
            {
                "id": zone_id,
                "name": name,
                "normalized_name": normalized,
                "is_active": True,
                "created_at": now,
            }
            for zone_id, name, normalized in _DEFAULTS
        ],
    )

    with op.batch_alter_table("territories") as batch_op:
        batch_op.add_column(sa.Column("zone_id", sa.String(length=36), nullable=True))
        batch_op.create_foreign_key(
            "fk_territories_zone_id_territory_zones",
            "territory_zones",
            ["zone_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch_op.create_index("ix_territories_zone_id", ["zone_id"], unique=False)

    op.execute(
        sa.text("UPDATE territories SET zone_id = :zone_id WHERE zone_id IS NULL").bindparams(
            zone_id=_DEFAULTS[0][0]
        )
    )

    with op.batch_alter_table("territories") as batch_op:
        batch_op.alter_column("zone_id", existing_type=sa.String(length=36), nullable=False)


def downgrade() -> None:
    with op.batch_alter_table("territories") as batch_op:
        batch_op.drop_index("ix_territories_zone_id")
        batch_op.drop_constraint("fk_territories_zone_id_territory_zones", type_="foreignkey")
        batch_op.drop_column("zone_id")
    op.drop_index("ix_territory_zones_normalized_name", table_name="territory_zones")
    op.drop_table("territory_zones")
