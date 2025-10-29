"""Add weather_files table

Revision ID: 0002
Revises: 0001
Create Date: 2025-10-29

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create weather_files table."""
    op.create_table(
        "weather_files",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("location_name", sa.String(), nullable=False),
        sa.Column("city", sa.String(), nullable=False),
        sa.Column("state", sa.String(), nullable=True),
        sa.Column("country", sa.String(), nullable=False),
        sa.Column("climate_zone", sa.String(), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("elevation", sa.Float(), nullable=True),
        sa.Column("wmo_station", sa.String(), nullable=True),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("file_path", sa.String(), nullable=False),
        sa.Column("sha256", sa.String(), nullable=False),
        sa.Column("file_size_bytes", sa.Integer(), nullable=False),
        sa.Column("epw_metadata", postgresql.JSON(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_weather_files_location_name", "weather_files", ["location_name"])
    op.create_index("ix_weather_files_city", "weather_files", ["city"])
    op.create_index("ix_weather_files_country", "weather_files", ["country"])
    op.create_index("ix_weather_files_climate_zone", "weather_files", ["climate_zone"])
    op.create_index("ix_weather_files_wmo_station", "weather_files", ["wmo_station"])
    op.create_index("ix_weather_files_sha256", "weather_files", ["sha256"])
    op.create_index("ix_weather_files_created_at", "weather_files", ["created_at"])


def downgrade() -> None:
    """Drop weather_files table."""
    op.drop_index("ix_weather_files_created_at", table_name="weather_files")
    op.drop_index("ix_weather_files_sha256", table_name="weather_files")
    op.drop_index("ix_weather_files_wmo_station", table_name="weather_files")
    op.drop_index("ix_weather_files_climate_zone", table_name="weather_files")
    op.drop_index("ix_weather_files_country", table_name="weather_files")
    op.drop_index("ix_weather_files_city", table_name="weather_files")
    op.drop_index("ix_weather_files_location_name", table_name="weather_files")
    op.drop_table("weather_files")
