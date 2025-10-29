"""Weather file API endpoints."""

import tempfile
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from pydantic import UUID4
from sqlmodel import Session, col, func, or_, select

from core.config import get_settings
from core.db import get_session
from core.logging import get_logger
from core.models import WeatherFile
from weather.parser import EPWParseError, parse_epw_metadata, validate_epw_file
from weather.storage import (
    compute_sha256,
    store_custom_weather_file,
)

router = APIRouter()
logger = get_logger(__name__)

DBSession = Annotated[Session, Depends(get_session)]


@router.get("/search", response_model=list[WeatherFile])
async def search_weather_files(
    db: DBSession,
    q: str | None = None,
    climate_zone: str | None = None,
    country: str | None = None,
    skip: int = 0,
    limit: int = 100,
) -> list[WeatherFile]:
    """
    Search weather files with filters.

    Args:
        q: Free text search (searches location_name, city, state)
        climate_zone: Filter by ASHRAE climate zone
        country: Filter by country
        skip: Pagination offset
        limit: Max results

    Returns:
        List of matching weather files
    """
    query = select(WeatherFile)

    # Free text search
    if q:
        search_term = f"%{q}%"
        query = query.where(
            or_(
                col(WeatherFile.location_name).ilike(search_term),
                col(WeatherFile.city).ilike(search_term),
                col(WeatherFile.state).ilike(search_term),
                col(WeatherFile.wmo_station).ilike(search_term),
            )
        )

    # Filter by climate zone
    if climate_zone:
        query = query.where(WeatherFile.climate_zone == climate_zone)

    # Filter by country
    if country:
        query = query.where(col(WeatherFile.country).ilike(f"%{country}%"))

    # Order by location name
    query = query.order_by(WeatherFile.location_name).offset(skip).limit(limit)

    results = db.exec(query).all()

    logger.info(
        "weather_search",
        query=q,
        climate_zone=climate_zone,
        country=country,
        results_count=len(results),
    )

    return list(results)


@router.get("/stats")
async def get_weather_stats(db: DBSession) -> dict[str, Any]:
    """Get statistics about weather file library."""
    total_count = db.exec(select(func.count(col(WeatherFile.id)))).one()
    seeded_count = db.exec(
        select(func.count(col(WeatherFile.id))).where(WeatherFile.source == "seeded")
    ).one()
    custom_count = db.exec(
        select(func.count(col(WeatherFile.id))).where(WeatherFile.source == "uploaded")
    ).one()

    return {
        "total_files": total_count,
        "seeded_files": seeded_count,
        "custom_files": custom_count,
    }


@router.post("/upload", response_model=WeatherFile, status_code=status.HTTP_201_CREATED)
async def upload_weather_file(
    db: DBSession,
    file: Annotated[UploadFile, File(...)],
) -> WeatherFile:
    """
    Upload custom EPW file.

    Args:
        file: EPW file upload

    Returns:
        Created weather file record
    """
    # Validate file extension
    if not file.filename or not file.filename.endswith(".epw"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid file type. Must be .epw file.",
        )

    try:
        # Save uploaded file to temporary location
        with tempfile.NamedTemporaryFile(delete=False, suffix=".epw") as tmp_file:
            content = await file.read()
            tmp_file.write(content)
            tmp_path = Path(tmp_file.name)

        # Validate EPW format
        if not validate_epw_file(tmp_path):
            tmp_path.unlink()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid EPW file format",
            )

        # Parse metadata
        metadata = parse_epw_metadata(tmp_path)

        # Check for duplicate (by SHA256)
        sha256 = compute_sha256(tmp_path)
        existing = db.exec(select(WeatherFile).where(WeatherFile.sha256 == sha256)).first()

        if existing:
            tmp_path.unlink()
            logger.info("duplicate_weather_file", weather_id=str(existing.id), sha256=sha256)
            return existing

        # Create weather file record
        weather = WeatherFile(
            location_name=metadata["location_name"],
            city=metadata["city"],
            state=metadata.get("state"),
            country=metadata["country"],
            climate_zone=metadata["climate_zone"],
            latitude=metadata["latitude"],
            longitude=metadata["longitude"],
            elevation=metadata.get("elevation"),
            wmo_station=metadata.get("wmo_station"),
            source="uploaded",
            file_path="",  # Will be set after storage
            sha256=sha256,
            file_size_bytes=tmp_path.stat().st_size,
            epw_metadata=metadata,
        )

        # Store file
        stored_path = store_custom_weather_file(tmp_path, weather.id)
        weather.file_path = str(stored_path)

        # Save to database
        db.add(weather)
        db.commit()
        db.refresh(weather)

        # Clean up temp file
        tmp_path.unlink()

        logger.info(
            "weather_file_uploaded", weather_id=str(weather.id), location=weather.location_name
        )

        return weather

    except EPWParseError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Failed to parse EPW file: {e}",
        ) from e

    except Exception as e:
        logger.error("weather_upload_failed", error=str(e), exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to upload weather file",
        ) from e


@router.get("/climate-zones", response_model=list[str])
async def list_climate_zones(db: DBSession) -> list[str]:
    """List all available ASHRAE climate zones."""
    query = select(WeatherFile.climate_zone).distinct().order_by(WeatherFile.climate_zone)
    zones = db.exec(query).all()
    return list(zones)


@router.get("/countries", response_model=list[str])
async def list_countries(db: DBSession) -> list[str]:
    """List all available countries."""
    query = select(WeatherFile.country).distinct().order_by(WeatherFile.country)
    countries = db.exec(query).all()
    return list(countries)


@router.get("/{weather_id}", response_model=dict[str, Any])
async def get_weather_file(weather_id: UUID4, db: DBSession) -> WeatherFile:
    """Get weather file metadata by ID."""
    weather = db.get(WeatherFile, weather_id)
    if not weather:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Weather file not found")
    return weather


@router.get("/{weather_id}/download")
async def download_weather_file(weather_id: UUID4, db: DBSession) -> FileResponse:
    """Download EPW file."""
    weather = db.get(WeatherFile, weather_id)
    if not weather:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Weather file not found")

    file_path = get_settings().artifacts_base_path / weather.file_path
    if not file_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Weather file not found on disk",
        )

    return FileResponse(
        path=str(file_path),
        filename=f"{weather.city}_{weather.wmo_station}.epw",
        media_type="text/plain",
    )
