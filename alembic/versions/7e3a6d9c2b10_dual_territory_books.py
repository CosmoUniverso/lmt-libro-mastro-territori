"""dual territory books and map links

Revision ID: 7e3a6d9c2b10
Revises: c3f5b1a7d942
Create Date: 2026-07-26
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "7e3a6d9c2b10"
down_revision: Union[str, None] = "c3f5b1a7d942"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "territories",
        sa.Column(
            "book",
            sa.Enum("ordinary", "commercial", name="territorybook", native_enum=False),
            nullable=False,
            server_default="ordinary",
        ),
    )
    op.drop_index("ix_territories_number", table_name="territories")
    op.create_index("ix_territories_number", "territories", ["number"], unique=False)
    op.create_index("ix_territories_book", "territories", ["book"], unique=False)
    op.create_index("uq_territories_book_number", "territories", ["book", "number"], unique=True)
    with op.batch_alter_table("territory_addresses") as batch_op:
        batch_op.drop_constraint("uq_generation_address_source_key", type_="unique")
        batch_op.create_unique_constraint(
            "uq_generation_address_source_key",
            ["generation_run_id", "territory_id", "source_key"],
        )


def downgrade() -> None:
    # Il downgrade è consentito soltanto se non esistono numeri o indirizzi incompatibili.
    with op.batch_alter_table("territory_addresses") as batch_op:
        batch_op.drop_constraint("uq_generation_address_source_key", type_="unique")
        batch_op.create_unique_constraint(
            "uq_generation_address_source_key",
            ["generation_run_id", "source_key"],
        )
    op.drop_index("uq_territories_book_number", table_name="territories")
    op.drop_index("ix_territories_book", table_name="territories")
    op.drop_index("ix_territories_number", table_name="territories")
    op.create_index("ix_territories_number", "territories", ["number"], unique=True)
    op.drop_column("territories", "book")
