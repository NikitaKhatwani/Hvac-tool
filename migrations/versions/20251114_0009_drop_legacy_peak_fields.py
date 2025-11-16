"""Drop legacy peak_heat_w and peak_cool_w fields

Revision ID: 0009
Revises: 0008
Create Date: 2025-11-14

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Drop legacy peak_heat_w and peak_cool_w columns from zone_results.

    These fields have been replaced with explicit design_peak and coincident_peak fields.
    """
    op.drop_column("zone_results", "peak_heat_w")
    op.drop_column("zone_results", "peak_cool_w")


def downgrade() -> None:
    """Restore legacy peak fields (populated from coincident values)."""
    op.add_column(
        "zone_results",
        sa.Column("peak_heat_w", sa.Float(), nullable=False, server_default="0.0"),
    )
    op.add_column(
        "zone_results",
        sa.Column("peak_cool_w", sa.Float(), nullable=False, server_default="0.0"),
    )

    # Restore values from design_peak fields (original non-coincident methodology)
    op.execute("""
        UPDATE zone_results
        SET peak_heat_w = design_peak_heat_w,
            peak_cool_w = design_peak_cool_w
    """)
