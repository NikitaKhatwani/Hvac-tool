"""Add design and coincident peak fields to zone_results

Revision ID: 0008
Revises: 0007
Create Date: 2025-11-14

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add design and coincident peak columns to zone_results.

    This migration adds separate fields for:
    - design_peak: Non-coincident peaks from HVAC sizing (individual zone max)
    - coincident_peak: Concurrent peaks from timeseries (sum at each timestep, then max)

    For backward compatibility, existing peak_heat_w and peak_cool_w will be
    populated with coincident values going forward.
    """
    # Add design peak columns (non-coincident, from HVAC sizing)
    op.add_column(
        "zone_results",
        sa.Column("design_peak_heat_w", sa.Float(), nullable=False, server_default="0.0"),
    )
    op.add_column(
        "zone_results",
        sa.Column("design_peak_cool_w", sa.Float(), nullable=False, server_default="0.0"),
    )

    # Add coincident peak columns (concurrent, from timeseries analysis)
    op.add_column(
        "zone_results",
        sa.Column("coincident_peak_heat_w", sa.Float(), nullable=False, server_default="0.0"),
    )
    op.add_column(
        "zone_results",
        sa.Column("coincident_peak_cool_w", sa.Float(), nullable=False, server_default="0.0"),
    )

    # Copy existing peak values to design_peak fields (they were non-coincident)
    # and to coincident_peak fields (placeholder until reprocessing)
    op.execute("""
        UPDATE zone_results
        SET design_peak_heat_w = peak_heat_w,
            design_peak_cool_w = peak_cool_w,
            coincident_peak_heat_w = peak_heat_w,
            coincident_peak_cool_w = peak_cool_w
    """)


def downgrade() -> None:
    """Remove design and coincident peak columns from zone_results."""
    op.drop_column("zone_results", "coincident_peak_cool_w")
    op.drop_column("zone_results", "coincident_peak_heat_w")
    op.drop_column("zone_results", "design_peak_cool_w")
    op.drop_column("zone_results", "design_peak_heat_w")
