"""Weather file API endpoints with tenant associations."""

import tempfile
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import UUID4
from sqlmodel import Session, col, func, or_, select
from sqlmodel.sql.expression import SelectOfScalar

from app.weather.ddy_parser import DDYParseError, get_design_days_by_type
from app.weather.parser import EPWParseError, parse_epw_metadata, validate_epw_file
from app.weather.storage import compute_sha256, get_ddy_path_for_epw, store_custom_weather_file
from core.auth import InvalidTokenError, UserClaims, verify_token
from core.config import Settings, get_settings
from core.db import get_session
from core.dto import DesignDayDefaults, DesignDayInfo, DesignDaysResponse
from core.logging import get_logger
from core.models import WeatherFile, WeatherFileAccess

router = APIRouter()
logger = get_logger(__name__)

DBSession = Annotated[Session, Depends(get_session)]
security = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(security)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> UserClaims | None:
    """Resolve current user from bearer token if auth is enabled."""
    if not settings.auth_enabled:
        return None

    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )

    try:
        return verify_token(credentials.credentials, settings=settings)
    except InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication credentials",
        ) from exc


CurrentUser = Annotated[UserClaims | None, Depends(get_current_user)]


def _apply_weather_scope(
    query: SelectOfScalar[WeatherFile], user: UserClaims | None, settings: Settings
) -> SelectOfScalar[WeatherFile]:
    """Restrict weather queries to seeded files or tenant-associated uploads."""
    if not settings.auth_enabled or user is None or user.is_admin():
        return query

    tenant = user.tenant_scope
    if tenant is None:
        # Without tenant context, fall back to seeded files only
        return query.where(WeatherFile.source == "seeded")

    access_subquery = select(WeatherFileAccess.weather_file_id).where(
        WeatherFileAccess.tenant == tenant
    )
    return query.where(
        or_(
            WeatherFile.source == "seeded",
            col(WeatherFile.id).in_(access_subquery),
        )
    )


def _grant_access(
    db: Session, weather: WeatherFile, user: UserClaims | None, settings: Settings
) -> None:
    """Ensure the current tenant is associated with the weather file."""
    if not settings.auth_enabled or user is None or user.is_admin():
        return

    tenant = user.tenant_scope
    if tenant is None:
        return

    exists_query = select(WeatherFileAccess).where(
        WeatherFileAccess.weather_file_id == weather.id,
        WeatherFileAccess.tenant == tenant,
    )
    if db.exec(exists_query).first() is not None:
        return

    db.add(WeatherFileAccess(weather_file_id=weather.id, tenant=tenant))
    db.commit()


def _ensure_weather_access(
    db: Session,
    weather: WeatherFile,
    user: UserClaims | None,
    settings: Settings,
) -> None:
    """Verify that the user can access the weather file."""
    if not settings.auth_enabled or user is None or user.is_admin():
        return

    if weather.source == "seeded":
        return

    tenant = user.tenant_scope
    if tenant is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized")

    association = db.exec(
        select(WeatherFileAccess).where(
            WeatherFileAccess.weather_file_id == weather.id,
            WeatherFileAccess.tenant == tenant,
        )
    ).first()
    if association is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized")


@router.get("/search", response_model=list[WeatherFile])
async def search_weather_files(
    db: DBSession,
    user: CurrentUser,
    q: str | None = None,
    climate_zone: str | None = None,
    country: str | None = None,
    tmy_type: str | None = None,
    skip: int = 0,
    limit: int = 100,
) -> list[WeatherFile]:
    """Search weather files honoring tenant associations."""
    settings = get_settings()
    query = select(WeatherFile)
    query = _apply_weather_scope(query, user, settings)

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

    if climate_zone:
        query = query.where(WeatherFile.climate_zone == climate_zone)
    if country:
        query = query.where(col(WeatherFile.country).ilike(f"%{country}%"))
    if tmy_type:
        query = query.where(WeatherFile.tmy_type == tmy_type)

    query = query.order_by(WeatherFile.location_name).offset(skip).limit(limit)

    results = db.exec(query).all()
    logger.info(
        "weather_search",
        query=q,
        climate_zone=climate_zone,
        country=country,
        tmy_type=tmy_type,
        results_count=len(results),
    )
    return list(results)


@router.get("/stats")
async def get_weather_stats(db: DBSession, user: CurrentUser) -> dict[str, Any]:
    """Return statistics for the caller's accessible weather files."""
    settings = get_settings()
    scoped = _apply_weather_scope(select(WeatherFile), user, settings).subquery()

    total_count = db.exec(select(func.count(scoped.c.id))).one()
    seeded_count = db.exec(select(func.count(scoped.c.id)).where(scoped.c.source == "seeded")).one()
    custom_count = db.exec(
        select(func.count(scoped.c.id)).where(scoped.c.source == "uploaded")
    ).one()

    return {
        "total_files": total_count,
        "seeded_files": seeded_count,
        "custom_files": custom_count,
    }


@router.post("/upload", response_model=WeatherFile, status_code=status.HTTP_201_CREATED)
async def upload_weather_file(
    db: DBSession,
    user: CurrentUser,
    file: Annotated[UploadFile, File(...)],
) -> WeatherFile:
    """Upload an EPW file, deduplicating by hash and tracking tenant association."""
    settings = get_settings()

    if not file.filename or not file.filename.endswith(".epw"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid file type. Must be .epw file.",
        )

    if settings.auth_enabled and user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required to upload weather files",
        )

    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".epw") as tmp_file:
            content = await file.read()
            tmp_file.write(content)
            tmp_path = Path(tmp_file.name)

        if not validate_epw_file(tmp_path):
            tmp_path.unlink()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid EPW file format",
            )

        metadata = parse_epw_metadata(tmp_path)
        sha256 = compute_sha256(tmp_path)
        existing = db.exec(select(WeatherFile).where(WeatherFile.sha256 == sha256)).first()

        if existing:
            tmp_path.unlink()
            _grant_access(db, existing, user, settings)
            logger.info("duplicate_weather_file", weather_id=str(existing.id), sha256=sha256)
            return existing

        weather = WeatherFile(
            location_name=metadata["location_name"],
            city=metadata["city"],
            state=metadata.get("state"),
            country=metadata["country"],
            climate_zone=metadata["climate_zone"],
            latitude_deg=metadata["latitude_deg"],
            longitude_deg=metadata["longitude_deg"],
            elevation_m=metadata.get("elevation_m"),
            wmo_station=metadata.get("wmo_station"),
            tmy_type=metadata.get("tmy_type"),
            tmy_years=metadata.get("tmy_years"),
            source="uploaded",
            file_path="",
            sha256=sha256,
            file_size_bytes=tmp_path.stat().st_size,
            epw_metadata=metadata,
        )

        stored_path = store_custom_weather_file(tmp_path, weather.id)
        weather.file_path = stored_path.relative_to(settings.artifacts_base_path).as_posix()

        db.add(weather)
        db.commit()
        db.refresh(weather)
        tmp_path.unlink()

        _grant_access(db, weather, user, settings)

        logger.info(
            "weather_file_uploaded", weather_id=str(weather.id), location=weather.location_name
        )
        return weather

    except EPWParseError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Failed to parse EPW file: {e}",
        ) from e
    except Exception as e:  # pragma: no cover - defensive
        logger.error("weather_upload_failed", error=str(e), exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to upload weather file",
        ) from e


@router.get("/climate-zones", response_model=list[str])
async def list_climate_zones(db: DBSession, user: CurrentUser) -> list[str]:
    """List distinct climate zones for accessible weather files."""
    settings = get_settings()
    scoped = _apply_weather_scope(select(WeatherFile), user, settings).subquery()
    query = select(scoped.c.climate_zone).distinct().order_by(scoped.c.climate_zone)
    zones = db.exec(query).all()
    return list(zones)


@router.get("/countries", response_model=list[str])
async def list_countries(db: DBSession, user: CurrentUser) -> list[str]:
    """List distinct countries for accessible weather files."""
    settings = get_settings()
    scoped = _apply_weather_scope(select(WeatherFile), user, settings).subquery()
    query = select(scoped.c.country).distinct().order_by(scoped.c.country)
    countries = db.exec(query).all()
    return list(countries)


@router.get("/{weather_id}", response_model=WeatherFile)
async def get_weather_file(weather_id: UUID4, db: DBSession, user: CurrentUser) -> WeatherFile:
    """Get metadata for a specific weather file if accessible."""
    settings = get_settings()
    weather = db.get(WeatherFile, weather_id)
    if not weather:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Weather file not found")

    _ensure_weather_access(db, weather, user, settings)
    return weather


@router.get("/{weather_id}/download")
async def download_weather_file(
    weather_id: UUID4, db: DBSession, user: CurrentUser
) -> FileResponse:
    """Download a weather file if the caller has access."""
    settings = get_settings()
    weather = db.get(WeatherFile, weather_id)
    if not weather:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Weather file not found")

    _ensure_weather_access(db, weather, user, settings)

    file_path = settings.artifacts_base_path / weather.file_path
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


@router.get("/{weather_id}/design-days", response_model=DesignDaysResponse)
async def get_design_days(
    weather_id: UUID4, db: DBSession, user: CurrentUser
) -> DesignDaysResponse:
    """
    Get available design days for a weather file.

    Returns design days grouped by type (heating/cooling) parsed from the
    corresponding DDY file. If no DDY file exists, returns empty lists.
    """
    settings = get_settings()
    weather = db.get(WeatherFile, weather_id)
    if not weather:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Weather file not found")

    _ensure_weather_access(db, weather, user, settings)

    epw_path = settings.artifacts_base_path / weather.file_path
    if not epw_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Weather file not found on disk",
        )

    # Get corresponding DDY file
    ddy_path = get_ddy_path_for_epw(epw_path)

    if not ddy_path:
        logger.warning("no_ddy_file", weather_id=str(weather_id), epw_path=str(epw_path))
        return DesignDaysResponse(
            heating=[],
            cooling=[],
            defaults=DesignDayDefaults(heating=[], cooling=[]),
        )

    try:
        design_days = get_design_days_by_type(ddy_path)

        # Convert dicts to Pydantic models
        heating_info = [DesignDayInfo(**dd) for dd in design_days["heating"]]
        cooling_info = [DesignDayInfo(**dd) for dd in design_days["cooling"]]

        logger.info(
            "design_days_retrieved",
            weather_id=str(weather_id),
            heating_count=len(heating_info),
            cooling_count=len(cooling_info),
        )

        return DesignDaysResponse(
            heating=heating_info,
            cooling=cooling_info,
            defaults=DesignDayDefaults(),
        )

    except DDYParseError as e:
        logger.error("ddy_parse_failed", weather_id=str(weather_id), error=str(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to parse design day file: {e}",
        ) from e
