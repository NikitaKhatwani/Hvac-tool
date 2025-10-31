"""Drop Run.artifacts_path and add cascade delete for artifacts/zone results.

Revision ID: 0004
Revises: 0003
Create Date: 2025-11-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Apply schema changes."""
    # Remove obsolete artifacts_path column
    op.drop_column("runs", "artifacts_path")

    # Recreate foreign keys with ON DELETE CASCADE
    op.drop_constraint("artifacts_run_id_fkey", "artifacts", type_="foreignkey")
    op.create_foreign_key(
        None,
        "artifacts",
        "runs",
        ["run_id"],
        ["id"],
        ondelete="CASCADE",
    )

    op.drop_constraint("zone_results_run_id_fkey", "zone_results", type_="foreignkey")
    op.create_foreign_key(
        None,
        "zone_results",
        "runs",
        ["run_id"],
        ["id"],
        ondelete="CASCADE",
    )


def downgrade() -> None:
    """Revert schema changes."""
    # Restore foreign keys without cascade
    op.drop_constraint("zone_results_run_id_fkey", "zone_results", type_="foreignkey")
    op.create_foreign_key(
        None,
        "zone_results",
        "runs",
        ["run_id"],
        ["id"],
    )

    op.drop_constraint("artifacts_run_id_fkey", "artifacts", type_="foreignkey")
    op.create_foreign_key(
        None,
        "artifacts",
        "runs",
        ["run_id"],
        ["id"],
    )

    # Re-add artifacts_path column with empty default
    op.add_column(
        "runs",
        sa.Column("artifacts_path", sa.String(), nullable=False, server_default=""),
    )
    op.alter_column("runs", "artifacts_path", server_default=None)
