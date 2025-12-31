# EnergyPlus Simulation Platform

[![CI](https://github.com/samueld/amazon-cap/actions/workflows/ci.yml/badge.svg)](https://github.com/samueld/amazon-cap/actions/workflows/ci.yml)

Production-ready monorepo for building energy simulation using EnergyPlus, FastAPI, Celery, and Streamlit.

## Architecture

This is a **uv workspace monorepo** with independently buildable/deployable services:

```bash
.
├── apps/
│   ├── api/         # FastAPI REST API
│   ├── worker/      # Celery background worker
│   ├── simulator/   # EnergyPlus orchestration library
│   └── ui/          # Streamlit dashboard
├── libs/
│   └── core/        # Shared domain models, DB, config
├── migrations/      # Alembic database migrations
└── tests/           # Integrated test suite
```

## Tech Stack

- **Python 3.11+** with uv workspaces
- **FastAPI** for REST API
- **Celery** with Redis for async task queue
- **SQLModel + Alembic** for Postgres ORM/migrations
- **Streamlit** for interactive UI
- **EnergyPlus** for building energy simulation
- **pydantic/pydantic-settings** for configuration
- **Docker Compose** for local orchestration

## Quick Start

### Prerequisites

- Python 3.11+
- [uv](https://github.com/astral-sh/uv) package manager
- [Git LFS](https://git-lfs.com/) (for IDF template files)
- Docker & Docker Compose
- EnergyPlus 25.1+ (for actual simulation runs)

### Setup

```bash
# Clone and pull LFS files
git clone <repo-url>
cd amazon-cap
git lfs pull

# Install dependencies
make install

# Start infrastructure (Postgres, Redis)
make up

# Run migrations
make migrate

# Seed sample data
make seed

# Start all services in development mode
make dev
```

Access:
- API: http://localhost:8000
- API Docs: http://localhost:8000/docs
- UI: http://localhost:8501

## Development

### Workspace Structure

All services are uv workspace members defined in root `pyproject.toml`:

```toml
[tool.uv.workspace]
members = [
    "libs/core",
    "apps/api",
    "apps/worker",
    "apps/simulator",
    "apps/ui",
]
```

Each service has its own `pyproject.toml` and can be built independently:

```bash
cd apps/api
uv sync
uv run uvicorn app.main:app
```

### Common Tasks

```bash
make install     # Install all dependencies
make dev         # Run services in dev mode
make up          # Start Docker infra only
make down        # Stop all containers
make lint        # Run ruff linter
make format      # Auto-format code
make type        # Run pyright type checking
make test        # Run pytest suite
make migrate     # Run Alembic migrations
make seed        # Seed sample data
make run-sim     # Run example simulation
make clean       # Clean build artifacts
```

### Service Details

#### `libs/core` - Shared Library

Domain models, DTOs, database sessions, telemetry, logging.

```python
from core.models import Run, ZoneResult, Artifact
from core.db import get_session
from core.config import Settings
```

#### `apps/api` - FastAPI Service

REST API with dependency injection, JWT auth stub, background task submission.

**Endpoints:**
- `POST /runs` - Submit simulation job
- `GET /runs/{id}` - Get run status/results
- `GET /runs` - List all runs
- `GET /zones` - Query zone results
- `GET /artifacts/{id}/idf` - Download IDF file
- `GET /healthz` - Health check

**Authentication:**
- Enable JWT authentication by setting `AUTH_ENABLED=true` (or `auth_enabled = true` in the relevant env file).
- Tokens must be signed with `jwt_secret` and include `sub`, `exp`, optional `roles` (e.g. `admin`), and `tenant` claims.
- Non-admin users are scoped to their tenant for run-related resources (runs, artifacts, timeseries); administrators bypass scoping.
- Weather files are deduplicated globally by SHA-256, while per-tenant associations capture which teams uploaded or rely on each file so multiple tenants can share the same asset without interfering with one another.

#### `apps/worker` - Celery Worker

Background task processor with beat scheduler.

**Tasks:**
- `simulate_energyplus(run_id, params)` - Execute simulation
- Stores lineage: params, artifacts, metrics, exit codes

#### `apps/simulator` - EnergyPlus Orchestrator

CLI and library for IDF templating, E+ invocation, result parsing.

```bash
simulator run --params params.json --out ./artifacts/runs/run-123/
```

**Features:**
- Jinja2 IDF templating from base files
- EnergyPlus wrapper with timeout/error handling
- SQL/CSV parsing for zone metrics
- Artifact packaging (IDF, outputs, SQL)
- Error taxonomy

#### `apps/ui` - Streamlit Dashboard

Interactive parameter exploration and results visualization.

**Pages:**
- Design Space: 10 sliders for building parameters
- Results: Design vs coincident peaks, EUI, demand bins (per zone and whole building)
- Runs History: Download artifacts, view status

## Data Model

### Run
Simulation execution record with params, status, metrics.

```python
class Run(SQLModel, table=True):
    id: UUID
    status: str  # pending, running, completed, failed
    created_at: datetime
    user: str | None
    params: dict  # JSON
    metrics: dict | None  # JSON
```

### ZoneResult
Per-zone thermal performance metrics with design and coincident peaks.

```python
class ZoneResult(SQLModel, table=True):
    run_id: UUID
    zone_type: str  # core, perimeter, building
    # Design peaks (non-coincident, from HVAC sizing)
    design_peak_heat_w: float  # W - individual zone max
    design_peak_cool_w: float  # W - individual zone max
    # Coincident peaks (concurrent, from timeseries)
    coincident_peak_heat_w: float  # W - actual concurrent peak
    coincident_peak_cool_w: float  # W - actual concurrent peak
    eui_kwh_per_m2_per_year: float  # kWh/m²/yr
    demand_bins: dict  # JSON histogram
    monthly_eflh: dict  # JSON monthly equivalent full load hours
```

**Peak Types:**
- **Design peaks**: Non-coincident peaks from HVAC sizing (for equipment selection)
- **Coincident peaks**: Concurrent peaks from timeseries (actual building-wide demand)
- For individual zones, both are the same
- For whole building, coincident < design due to diversity factor (10-20% lower)

### Artifact
Stored files (IDF, outputs, SQL databases).

```python
class Artifact(SQLModel, table=True):
    run_id: UUID
    kind: str  # idf, output, sql
    path: str
    sha256: str
```

## Configuration

Each service uses `pydantic-settings` to read from environment:

```bash
# .env.local
DATABASE_URL=postgresql://user:pass@localhost:5432/energyplus
REDIS_URL=redis://localhost:6379/0
API_CORS_ORIGINS=http://localhost:8501
JWT_SECRET=your-secret-key
ENERGYPLUS_INSTALL_DIR=/Applications/EnergyPlus-25-1-0
ENERGYPLUS_EXECUTABLE=energyplus
```

Sensible defaults for local development; override for production.

### EnergyPlus Python Bindings

The EnergyPlus installer ships Python bindings in a `Python/` subdirectory inside the installation root.

We dynamically add this path to `sys.path` using `settings.energyplus_install_dir` (env `ENERGYPLUS_INSTALL_DIR`).

Ensure your installation dir contains:

```
$ENERGYPLUS_INSTALL_DIR/
    energyplus            # executable
    Python/               # pyenergyplus bindings
        pyenergyplus/
            api.py
```

If bindings cannot be imported, the task will raise `EnergyPlusImportError` with guidance. Set the env var appropriately in Docker Compose or deployment manifests.



## Testing

```bash
# Run all tests
make test

# Run with coverage
pytest --cov=apps --cov=libs

# Run specific suite
pytest tests/test_api/
pytest tests/test_simulator/
```

**Test types:**
- Unit tests for routers, tasks, parsers
- Integration tests via Testcontainers (Postgres/Redis)
- Fixture-based simulation runs

## Security

- JWT auth scaffolding (off by default for PoC)
- CORS limited to UI origin
- SQL injection protection via SQLModel
- Input validation via Pydantic
- No secrets in code (use env vars)

## Operations

### Health Checks

All services expose `/healthz`:

```bash
curl http://localhost:8000/healthz
# {"status": "healthy", "db": "connected", "redis": "connected"}
```

### Logging

Structured JSON logs to stdout via `structlog`:

```json
{"event": "simulation_started", "run_id": "123", "timestamp": "2025-10-29T...", "level": "info"}
```

### Observability

OpenTelemetry SDK integrated (disabled by default):

```python
from core.telemetry import init_telemetry
init_telemetry(service_name="api", otlp_endpoint="http://localhost:4317")
```

## Deployment

### Docker Compose (Local/Staging)

```bash
docker-compose up --build
```

Includes:
- Postgres 16
- Redis 7
- API (Uvicorn)
- Worker (Celery)
- UI (Streamlit)

### Production (Future)

- Kubernetes manifests in `infra/k8s/`
- Helm charts for service deployment
- Horizontal scaling for API/worker
- Managed Postgres (RDS/Cloud SQL)
- Managed Redis (ElastiCache/Memorystore)

## CI/CD

GitHub Actions workflow (`.github/workflows/ci.yml`):

```yaml
matrix: [lint, type, test]
- lint: ruff check
- type: pyright
- test: pytest + coverage
- build: docker images
```

## Contributing

1. Create feature branch
2. Install pre-commit hooks: `pre-commit install`
3. Make changes (auto-format on commit)
4. Run tests: `make test`
5. Submit PR

## License

MIT
