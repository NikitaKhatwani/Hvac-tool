"""FastAPI application entrypoint."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routers import artifacts, health, runs, templates, timeseries, zones
from core.config import get_settings
from core.db import init_db
from core.logging import configure_logging, get_logger

# Import weather router if weather service is available
weather_available = False
try:
    from weather.routers import weather as weather_router

    weather_available = True
except ImportError:
    weather_router = None


logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Application lifespan manager."""
    # Startup
    configure_logging()
    logger.info("starting_api", version="0.1.0")
    init_db()
    logger.info("database_initialized")
    yield
    # Shutdown
    logger.info("shutting_down_api")


settings = get_settings()

app = FastAPI(
    title="EnergyPlus Simulation Platform",
    description="REST API for building energy simulation",
    version="0.1.0",
    lifespan=lifespan,
    root_path=settings.api_prefix,
)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.api_cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(health.router, tags=["health"])
app.include_router(runs.router, prefix="/runs", tags=["runs"])
app.include_router(zones.router, prefix="/zones", tags=["zones"])
app.include_router(artifacts.router, prefix="/artifacts", tags=["artifacts"])
app.include_router(timeseries.router, prefix="/timeseries", tags=["timeseries"])
app.include_router(templates.router, tags=["templates"])

# Include weather router if available
if weather_available and weather_router is not None:
    app.include_router(weather_router.router, prefix="/weather", tags=["weather"])
    logger.info("weather_router_enabled")


@app.get("/")
async def root() -> dict[str, str]:
    """Root endpoint."""
    return {"message": "EnergyPlus Simulation Platform API", "version": "0.1.0"}
