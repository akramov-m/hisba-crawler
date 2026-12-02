"""products.model: product model (e.g. "Galaxy S24"), used to match products across sites

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("products", sa.Column("model", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("products", "model")
