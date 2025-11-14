"""Add run_period_name and monthly_eflh to zone_results

Revision ID: 0007
Revises: 0006
Create Date: 2025-11-13

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add run_period_name and monthly_eflh columns to zone_results."""
    # Add run_period_name column with default 'Annual' for existing records
    op.add_column(
        "zone_results",
        sa.Column("run_period_name", sa.String(), nullable=False, server_default="Annual"),
    )

    # Add monthly_eflh column (JSON field)
    op.add_column(
        "zone_results",
        sa.Column(
            "monthly_eflh",
            postgresql.JSON(astext_type=sa.Text()),
            nullable=False,
            server_default="{}",
        ),
    )

    # Create index on run_period_name for efficient querying
    op.create_index("ix_zone_results_run_period_name", "zone_results", ["run_period_name"])


def downgrade() -> None:
    """Remove run_period_name and monthly_eflh columns from zone_results."""
    op.drop_index("ix_zone_results_run_period_name", table_name="zone_results")
    op.drop_column("zone_results", "monthly_eflh")
    op.drop_column("zone_results", "run_period_name")
