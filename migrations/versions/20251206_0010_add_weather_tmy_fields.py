"""Add tmy_type and tmy_years columns to weather_files.

Revision ID: 0010
Revises: 0009
Create Date: 2025-12-06
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add tmy_type and tmy_years columns with indexes."""
    op.add_column("weather_files", sa.Column("tmy_type", sa.String(), nullable=True))
    op.add_column("weather_files", sa.Column("tmy_years", sa.String(), nullable=True))
    op.create_index("ix_weather_files_tmy_type", "weather_files", ["tmy_type"])
    op.create_index("ix_weather_files_tmy_years", "weather_files", ["tmy_years"])


def downgrade() -> None:
    """Remove tmy_type and tmy_years columns."""
    op.drop_index("ix_weather_files_tmy_years", table_name="weather_files")
    op.drop_index("ix_weather_files_tmy_type", table_name="weather_files")
    op.drop_column("weather_files", "tmy_years")
    op.drop_column("weather_files", "tmy_type")
