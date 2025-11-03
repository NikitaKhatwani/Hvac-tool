"""Rename quantity columns with unit-qualified names

Revision ID: 0006
Revises: 0005
Create Date: 2025-11-10

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Rename columns to include SI units."""
    op.alter_column("zone_results", "peak_heat", new_column_name="peak_heat_w")
    op.alter_column("zone_results", "peak_cool", new_column_name="peak_cool_w")
    op.alter_column(
        "zone_results",
        "eui",
        new_column_name="eui_kwh_per_m2_per_year",
    )

    op.alter_column("weather_files", "latitude", new_column_name="latitude_deg")
    op.alter_column("weather_files", "longitude", new_column_name="longitude_deg")
    op.alter_column("weather_files", "elevation", new_column_name="elevation_m")

    bind = op.get_bind()

    runs = sa.table("runs", sa.column("id"), sa.column("params", sa.JSON))

    run_rows = bind.execute(sa.select(runs.c.id, runs.c.params)).fetchall()
    for run_id, params in run_rows:
        if not isinstance(params, dict):
            continue

        updated = False
        rename_map = {
            "floor_area": "floor_area_m2",
            "orientation": "orientation_deg",
            "wall_u_value": "wall_u_value_w_per_m2_k",
            "roof_u_value": "roof_u_value_w_per_m2_k",
            "window_u_value": "window_u_value_w_per_m2_k",
        }

        for old_key, new_key in rename_map.items():
            if old_key in params and new_key not in params:
                params[new_key] = params.pop(old_key)
                updated = True

        if "ventilation_rate" in params and "ventilation_rate_m3_per_s_per_person" not in params:
            ventilation_lps = params.pop("ventilation_rate")
            try:
                ventilation_m3ps = float(ventilation_lps) / 1000.0
            except (TypeError, ValueError):
                params["ventilation_rate"] = ventilation_lps
            else:
                params["ventilation_rate_m3_per_s_per_person"] = ventilation_m3ps
            updated = True

        if updated:
            bind.execute(sa.update(runs).where(runs.c.id == run_id).values(params=params))

    weather_files = sa.table("weather_files", sa.column("id"), sa.column("epw_metadata", sa.JSON))

    weather_rows = bind.execute(
        sa.select(weather_files.c.id, weather_files.c.epw_metadata)
    ).fetchall()
    for weather_id, metadata in weather_rows:
        if not isinstance(metadata, dict):
            continue

        updated = False
        rename_map = {
            "latitude": "latitude_deg",
            "longitude": "longitude_deg",
            "elevation": "elevation_m",
        }
        for old_key, new_key in rename_map.items():
            if old_key in metadata and new_key not in metadata:
                metadata[new_key] = metadata.pop(old_key)
                updated = True

        if updated:
            bind.execute(
                sa.update(weather_files)
                .where(weather_files.c.id == weather_id)
                .values(epw_metadata=metadata)
            )


def downgrade() -> None:
    """Revert the column renames."""
    op.alter_column("zone_results", "peak_heat_w", new_column_name="peak_heat")
    op.alter_column("zone_results", "peak_cool_w", new_column_name="peak_cool")
    op.alter_column(
        "zone_results",
        "eui_kwh_per_m2_per_year",
        new_column_name="eui",
    )

    op.alter_column("weather_files", "latitude_deg", new_column_name="latitude")
    op.alter_column("weather_files", "longitude_deg", new_column_name="longitude")
    op.alter_column("weather_files", "elevation_m", new_column_name="elevation")

    bind = op.get_bind()

    runs = sa.table("runs", sa.column("id"), sa.column("params", sa.JSON))
    run_rows = bind.execute(sa.select(runs.c.id, runs.c.params)).fetchall()
    for run_id, params in run_rows:
        if not isinstance(params, dict):
            continue

        updated = False
        rename_map = {
            "floor_area_m2": "floor_area",
            "orientation_deg": "orientation",
            "wall_u_value_w_per_m2_k": "wall_u_value",
            "roof_u_value_w_per_m2_k": "roof_u_value",
            "window_u_value_w_per_m2_k": "window_u_value",
        }

        for old_key, new_key in rename_map.items():
            if old_key in params and new_key not in params:
                params[new_key] = params.pop(old_key)
                updated = True

        if "ventilation_rate_m3_per_s_per_person" in params and "ventilation_rate" not in params:
            rate_m3ps = params.pop("ventilation_rate_m3_per_s_per_person")
            try:
                ventilation_lps = float(rate_m3ps) * 1000.0
            except (TypeError, ValueError):
                ventilation_lps = rate_m3ps
            params["ventilation_rate"] = ventilation_lps
            updated = True

        if updated:
            bind.execute(sa.update(runs).where(runs.c.id == run_id).values(params=params))

    weather_files = sa.table("weather_files", sa.column("id"), sa.column("epw_metadata", sa.JSON))
    weather_rows = bind.execute(
        sa.select(weather_files.c.id, weather_files.c.epw_metadata)
    ).fetchall()
    for weather_id, metadata in weather_rows:
        if not isinstance(metadata, dict):
            continue

        updated = False
        rename_map = {
            "latitude_deg": "latitude",
            "longitude_deg": "longitude",
            "elevation_m": "elevation",
        }
        for old_key, new_key in rename_map.items():
            if old_key in metadata and new_key not in metadata:
                metadata[new_key] = metadata.pop(old_key)
                updated = True

        if updated:
            bind.execute(
                sa.update(weather_files)
                .where(weather_files.c.id == weather_id)
                .values(epw_metadata=metadata)
            )
