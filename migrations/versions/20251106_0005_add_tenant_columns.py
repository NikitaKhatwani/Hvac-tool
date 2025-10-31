"""Add tenant scoping columns.

Revision ID: 0005
Revises: 0004
Create Date: 2025-11-06
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add tenant columns and indexes."""
    op.add_column("runs", sa.Column("tenant", sa.String(), nullable=True))
    op.create_index("ix_runs_tenant", "runs", ["tenant"])

    op.create_table(
        "weather_file_access",
        sa.Column("weather_file_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["weather_file_id"], ["weather_files.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("weather_file_id", "tenant"),
    )

    # Backfill existing runs with tenant = user for continuity
    op.execute("UPDATE runs SET tenant = user WHERE tenant IS NULL")


def downgrade() -> None:
    """Remove tenant columns and indexes."""
    op.drop_table("weather_file_access")
    op.drop_index("ix_runs_tenant", table_name="runs")
    op.drop_column("runs", "tenant")
