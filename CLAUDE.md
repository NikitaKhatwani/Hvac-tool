# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Production-ready **uv workspace monorepo** for building energy simulation using EnergyPlus, FastAPI, Celery, and Streamlit. The platform allows users to submit parametric building simulations, track execution via Celery workers, and visualize results through an interactive Streamlit dashboard.

## Technology Stack

- **Python 3.11+** with uv workspaces
- **FastAPI** for REST API
- **Celery** with Redis for async task queue
- **SQLModel + Alembic** for Postgres ORM/migrations
- **Streamlit** for interactive UI
- **EnergyPlus** for building energy simulation (optional - falls back to mock simulations)
- **Docker Compose** for local orchestration

## Architecture

### Workspace Structure

This is a uv workspace monorepo with independently buildable services:

```tree
libs/core/       - Shared domain models, DB, config, logging, telemetry
apps/api/        - FastAPI REST API (includes weather file management)
apps/worker/     - Celery background worker
apps/simulator/  - EnergyPlus orchestration library
apps/ui/         - Streamlit dashboard
migrations/      - Alembic database migrations
tests/           - Integrated test suite
```

All services depend on `libs/core` for shared domain models and configuration.

### Data Flow

1. **User Request** → UI (Streamlit) or API directly
2. **API** → Creates `Run` record in Postgres (status: `pending`)
3. **API** → Submits `simulate_energyplus` task to Celery via Redis
4. **Worker** → Picks up task, updates Run status to `running`
5. **Simulator** → Renders IDF from Jinja2 template, resolves weather file, invokes EnergyPlus
6. **Worker** → Parses results, stores `Artifact` and `ZoneResult` records, updates Run status to `completed`
7. **UI** → Polls API for Run status, displays results when complete

### Database Models

**Run** (`libs/core/core/models.py:16-31`)

- Simulation execution record with params, status, metrics
- Status values: `pending`, `running`, `completed`, `failed`
- Stores JSON params (building geometry, envelope, HVAC) and metrics

**ZoneResult** (`libs/core/core/models.py:55-101`)

- Per-zone thermal performance with peak loads, EUI, and demand bins
- Foreign key to Run
- Zone types: `core`, `perimeter`, `building` (whole-building aggregate)
- **Peak Load Types**:
  - `design_peak_heat_w` / `design_peak_cool_w`: Non-coincident peaks from HVAC sizing (for equipment selection)
  - `coincident_peak_heat_w` / `coincident_peak_cool_w`: Concurrent peaks from timeseries analysis (actual peak demand)
- **Why Two Peak Types?**
  - **Design peaks** (non-coincident): Sum of individual zone maximum loads, used for sizing zone-level equipment. Occurs at different times for each zone.
  - **Coincident peaks** (concurrent): Maximum of summed zone loads at each timestep, represents actual building-wide peak. Lower than sum of design peaks due to diversity factor (typically 10-20% reduction).
  - For individual zones, both values are the same (single zone peak). For whole-building, coincident is the accurate value for central plant sizing.

**Artifact** (`libs/core/core/models.py:48-61`)

- Stored files (IDF, outputs, SQL databases)
- Foreign key to Run
- Kinds: `idf`, `output`, `sql`

**WeatherFile** (`libs/core/core/models.py:63-85`)

- EPW weather files with location metadata
- Can be referenced by UUID or WMO station code
- Stores file path (relative to `artifacts_base_path`), SHA256, metadata

### Key Components

**Simulator** (`apps/simulator/simulator/`)

- `templating.py` - Renders IDF from Jinja2 templates with user params
- `runners.py` - EnergyPlus invocation, timeout handling, mock simulation fallback
- `parsing.py` - Parses EnergyPlus SQL/CSV outputs for metrics
- `resolve_weather_file()` (`runners.py:28-67`) - Resolves weather file ID to path

**Peak Load Calculation** (`apps/simulator/simulator/parsing.py`)

The simulator calculates two types of peak loads to serve different purposes:

1. **Design Peaks** (Non-Coincident) - `design_peak_heat_w`, `design_peak_cool_w`
   - Source: EnergyPlus `HVACSizingSummary` table (HVAC sizing calculations)
   - Methodology: Individual zone maximum loads from sizing calculations
   - For whole-building: Sum of all zone design peaks
   - **Use Case**: Equipment sizing for zone-level systems (terminal units, VAV boxes, etc.)
   - **Characteristic**: Overestimates whole-building load because zone peaks occur at different times

2. **Coincident Peaks** (Concurrent) - `coincident_peak_heat_w`, `coincident_peak_cool_w`
   - Source: Hourly timeseries data from EnergyPlus SQL output (`ReportData` table)
   - Methodology:
     - Query all zone heating/cooling loads for each timestep
     - Sum loads across all zones at each timestep
     - Find maximum across all timesteps = coincident peak
   - Function: `calculate_coincident_peaks()` (`parsing.py:112-244`)
   - **Use Case**: Central plant sizing (chillers, boilers), accurate operational peak demand
   - **Characteristic**: Accurate concurrent peak, typically 10-20% lower than sum of design peaks

**Key Implementation Notes:**
- Individual zones: `design_peak == coincident_peak` (single zone has one peak)
- Whole building: `coincident_peak < design_peak` (diversity factor applies)
- Data migration: Use `scripts/reprocess_peaks.py` to recalculate peaks for existing runs

**Worker Tasks** (`apps/worker/worker/tasks.py`)

- `simulate_energyplus` (`tasks.py:33-94`) - Main simulation task
- `cleanup_old_runs` (`tasks.py:144-177`) - Periodic cleanup of old runs (30+ days)
- Uses `DBTask` base class for session management

**API Routers** (`apps/api/app/routers/`)

- `runs.py` - POST /runs (submit), GET /runs/{id}, GET /runs (list)
- `zones.py` - GET /zones (query zone results)
- `artifacts.py` - GET /artifacts/{id}/idf (download)
- `health.py` - GET /healthz (health check)
- `weather.py` - Weather file CRUD endpoints (search, upload, download, design days)

**Weather Module** (`apps/api/app/weather/`)

- `parser.py` - EPW file parsing for metadata extraction
- `ddy_parser.py` - DDY file parsing for design day data
- `storage.py` - Weather file storage management

## Development Commands

### Setup

```bash
make install      # Install all dependencies with uv sync --all-packages
make up           # Start Docker infra (Postgres, Redis)
make migrate      # Run Alembic migrations (cd migrations && alembic upgrade head)
make seed         # Seed sample weather data (python -m scripts.seed_weather)
```

### Running Services

```bash
make dev          # Run API, Worker, UI concurrently
# OR run individually:
cd apps/api && uv run uvicorn app.main:app --reload --port 8000
cd apps/worker && uv run celery -A worker.celery_app worker --loglevel=info
cd apps/ui && uv run streamlit run ui/main.py --server.port 8501
```

### Testing & Quality

```bash
make test         # Run pytest suite (pytest --cov=apps --cov=libs)
make lint         # Run ruff linter (uv run ruff check .)
make format       # Auto-format code (uv run ruff check --fix . && ruff format .)
make type         # Run pyright type checking (uv run pyright)
```

### Testing CI/CD Workflows Locally

```bash
act push -j lint        # Test lint job locally
act push -j type-check  # Test type-check job locally
act push -j test --matrix energyplus:without  # Test without EnergyPlus
act push                # Test all CI jobs
```

See [docs/WORKFLOW_TESTING.md](docs/WORKFLOW_TESTING.md) for comprehensive workflow testing guide.

### Running Individual Tests

```bash
uv run pytest tests/test_api/          # Test API endpoints
uv run pytest tests/test_simulator/     # Test simulator
uv run pytest tests/test_api/test_runs.py::test_create_run  # Single test
```

### Migrations

```bash
cd migrations
uv run alembic revision --autogenerate -m "description"  # Create migration
uv run alembic upgrade head                               # Apply migrations
uv run alembic downgrade -1                               # Rollback one revision
```

### Data Migration for Peak Recalculation

After deploying the coincident peak calculation changes, reprocess existing runs:

```bash
# Dry run to see what would be updated
uv run python scripts/reprocess_peaks.py --dry-run

# Reprocess all runs with SQL artifacts
uv run python scripts/reprocess_peaks.py

# Reprocess a specific run by ID
uv run python scripts/reprocess_peaks.py --run-id <UUID>
```

This script:
- Queries all runs with SQL artifacts available
- Recalculates coincident peaks from timeseries data
- Updates `zone_results` table with both design and coincident peaks
- Preserves old summed values as `design_peak` for reference
- Skips runs where SQL files are missing

### Cleanup

```bash
make clean        # Remove __pycache__, .pytest_cache, .pyright, htmlcov/
make down         # Stop all Docker containers
```

### Debugging

**Debug Timeseries Parsing**

Test and debug the `parse_timeseries_from_sql` function with any EnergyPlus SQL output:

```bash
# Use default SQL path (from most recent test run)
uv run python scripts/debug_parse_timeseries.py

# Specify custom SQL file
uv run python scripts/debug_parse_timeseries.py \
  --sql-path artifacts/runs/<run-id>/eplusout.sql

# Specify RunPeriod to analyze
uv run python scripts/debug_parse_timeseries.py \
  --sql-path artifacts/runs/<run-id>/eplusout.sql \
  --run-period "RUN PERIOD 1"
```

**VS Code Debug Configurations**

Launch configurations are available in `.vscode/launch.json`:

- **Debug parse_timeseries_from_sql** - Debug timeseries parsing with breakpoints
- **Debug API (FastAPI)** - Debug API server with hot reload
- **Debug Worker (Celery)** - Debug Celery worker with concurrency=1
- **Debug UI (Streamlit)** - Debug Streamlit dashboard
- **Debug Simulator CLI** - Debug standalone simulator
- **Debug Current Test File** - Debug currently open test file
- **Debug All Tests** - Debug entire test suite
- **Debug Alembic Migration** - Debug database migrations
- **Debug Full Stack** - Debug API + Worker + UI together

To use: Open Debug panel (⇧⌘D), select configuration, set breakpoints, press F5.

## Configuration

All services use `pydantic-settings` (`libs/core/core/config.py`) to read from environment:

**Key Settings:**

- `DATABASE_URL` - Postgres connection (default: `postgresql://postgres:postgres@localhost:5432/energyplus`)
- `REDIS_URL` - Redis connection (default: `redis://localhost:6379/0`)
- `artifacts_base_path` - Base path for artifacts (default: `./artifacts`, use absolute path for production)
- `energyplus_executable` - Path to EnergyPlus (default: `energyplus`)
- `simulation_timeout_seconds` - Timeout for EnergyPlus (default: `600`)
- `auth_enabled` - Enable JWT auth (default: `False`)
- `ui_simplified_mode` - Enable simplified UI mode for demos (default: `False`)

**Environment Configuration:**

Create a `.env` file in the **project root** to override defaults. The Makefile includes `.env` and exports all variables, making them available to all services started with `make dev`.

```bash
# Create .env in project root
cat > .env << EOF
UI_SIMPLIFIED_MODE=true
DATABASE_URL=postgresql://user:pass@localhost:5432/mydb
EOF

# Run services - all will pick up the environment variables
make dev
```

For Docker/production environments, use standard environment variable injection (docker-compose `env_file`, Kubernetes ConfigMaps, ECS task definitions, etc.).

## Code Quality Standards

### Type Checking

- **Strict pyright** enabled (`pyproject.toml:64-73`)
- All functions must have type annotations
- Use `from __future__ import annotations` for forward references
- Type checking mode set to "strict"

### Linting

- **Ruff** with extended rules (`pyproject.toml:36-57`)
- Enabled: pycodestyle, pyflakes, isort, pyupgrade, pep8-naming, flake8-bugbear, flake8-simplify
- Line length: 100 characters
- Known first-party: `["core", "app", "worker", "simulator", "ui"]`

### Testing

- **pytest** with async support (`pyproject.toml:84-99`)
- Coverage required for `apps/` and `libs/`
- Use fixtures from `tests/conftest.py` for DB/Redis setup
- Integration tests via Testcontainers

## Common Patterns

### Adding a New API Endpoint

1. Define router in `apps/api/app/routers/`
2. Add DTOs to `libs/core/core/dto.py` if needed
3. Include router in `apps/api/app/main.py`
4. Add tests in `tests/test_api/`

### Adding a New Celery Task

1. Define task in `apps/worker/worker/tasks.py` with `@app.task` decorator
2. Use `DBTask` base class if database access needed
3. Add retry logic with `tenacity` if appropriate
4. Test task execution in `tests/test_worker/` (if exists)

### Adding a New Simulation Parameter

1. Update IDF template in `apps/simulator/templates/` with Jinja2 variable
2. Add param to `render_idf()` in `apps/simulator/simulator/templating.py`
3. Update UI sliders in `apps/ui/ui/pages/design_space.py`
4. Update mock simulation logic in `apps/simulator/simulator/runners.py:213-281`

### Working with Weather Files

1. Weather files stored in `weather/` (relative to `artifacts_base_path`)
2. Reference by UUID or WMO station code in params: `{"weather_file_id": "725300"}`
3. Resolved by `resolve_weather_file()` in `apps/simulator/simulator/runners.py:28-67`
4. Seed data with `make seed` or add via weather API endpoints

## Common Issues

### EnergyPlus Not Found

- Simulator falls back to mock simulation mode (`apps/simulator/simulator/runners.py:102-104`)
- Mock simulation generates realistic-looking results based on heuristics
- To use real EnergyPlus: Install EnergyPlus 25.1+ and set `ENERGYPLUS_EXECUTABLE` env var

### Database Connection Errors

- Ensure Postgres is running: `make up`
- Check connection in `DATABASE_URL` env var
- Verify migrations applied: `make migrate`

### Import Errors Between Services

- All services must import shared code via `libs/core`
- Use `from core.models import Run` NOT `from libs.core.models import Run`
- Worker imports simulator dynamically to avoid circular deps (`apps/worker/worker/tasks.py:54`)

## Deployment Notes

### Local Development

```bash
make dev  # Runs services with hot reload
```

### Docker Compose (Staging)

```bash
docker-compose up --build
```

- Includes all services: Postgres, Redis, API, Worker, UI
- Mounts volumes for hot reload
- Health checks configured

### Production (Future)

- Kubernetes manifests in `infra/k8s/` (not yet implemented)
- Use managed Postgres (RDS/Cloud SQL) and Redis (ElastiCache/Memorystore)
- Set `artifacts_base_path` to shared storage (EFS/Cloud Filestore)
- Enable OpenTelemetry for observability: `OTEL_ENABLED=true`

## CI/CD

GitHub Actions workflow (`.github/workflows/ci.yml`):

- Lint: `ruff check`
- Type: `pyright`
- Test: `pytest + coverage`
- Build: docker images

Pre-commit hooks (`.pre-commit-config.yaml`):

- Auto-formatting with ruff
- Type checking with pyright
- Install with: `uv run pre-commit install`

## IDF Template Parameterization

When processing a new IDF model file with Jinja2 parameters:

1. **Do NOT use automated scripts** - Each IDF has unique zone names/structure that breaks regex patterns
2. **Parameterize manually** with Claude's help, replacing hardcoded values with Jinja2 expressions for:
   - Envelope U-values (roof, wall) via `Material:NoMass` thermal resistance
   - Internal loads (lighting, equipment power density) via `Lights` and `ElectricEquipment`
   - Ventilation rates via `DesignSpecification:OutdoorAir`
   - Infiltration rates via `ZoneInfiltration:DesignFlowRate`
   - HVAC setpoints via `Schedule:Compact` (heating/cooling schedules)
   - SAT reset via `SetpointManager:Warmest`
3. **Verify validation requirements** - Check `validation.py` for required Output:Variable statements and add any missing objects to the IDF
4. **Update metadata** - Update `*_metadata.json` with zone mappings and default parameter values
5. **Test with EnergyPlus** - Run a simulation to verify the template renders and executes correctly
6. **Run template validation tests** - Run `uv run pytest tests/test_simulator/test_template_validation.py -v` to verify all parameters are correctly applied

### After Modifying IDF Templates or Parameters

**IMPORTANT**: After ANY changes to:
- IDF template files (`apps/simulator/simulator/idf_templates/*.idf`)
- Template metadata files (`*_metadata.json`)
- `SpaceTypeParams` DTO (`libs/core/core/dto.py`)
- `render_idf()` function (`apps/simulator/simulator/templating.py`)

You MUST run the template validation tests:

```bash
uv run pytest tests/test_simulator/test_template_validation.py -v
```

These tests verify:
1. All DTO parameters are declared in metadata (catches typos)
2. All metadata parameters are used in templates (catches dead params)
3. Values are applied to correct IDF objects (catches cross-space-type contamination)
4. Templates render without Jinja errors
