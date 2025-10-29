# EnergyPlus Simulation Platform

Welcome to the EnergyPlus Simulation Platform documentation!

## Overview

This is a production-ready monorepo for building energy simulation using:

- **FastAPI** for REST API
- **Celery** for async background tasks
- **Streamlit** for interactive UI
- **EnergyPlus** for building simulation
- **PostgreSQL** for data persistence
- **Redis** for caching and task queue

## Key Features

- 🏗️ **Design Space Exploration** - Interactive parameter tuning
- 📊 **Results Visualization** - Peak loads, EUI, demand profiles
- ⚡ **Async Processing** - Background simulation execution
- 🔄 **Artifact Management** - IDF storage and download
- 🐳 **Docker Ready** - Full stack with docker-compose
- 🧪 **Test Coverage** - Unit and integration tests
- 📦 **uv Workspaces** - Modern Python packaging

## Quick Links

- [Installation Guide](getting-started/installation.md)
- [API Reference](api/rest.md)
- [Architecture Overview](architecture/overview.md)
- [Deployment Guide](deployment/docker-compose.md)

## Architecture

```
┌─────────────┐     ┌──────────┐     ┌────────────┐
│  Streamlit  │────▶│ FastAPI  │────▶│  Postgres  │
│     UI      │     │   API    │     │     DB     │
└─────────────┘     └──────────┘     └────────────┘
                          │
                          ▼
                    ┌──────────┐     ┌────────────┐
                    │  Redis   │────▶│   Celery   │
                    │  Broker  │     │   Worker   │
                    └──────────┘     └────────────┘
                                           │
                                           ▼
                                    ┌─────────────┐
                                    │ EnergyPlus  │
                                    │  Simulator  │
                                    └─────────────┘
```

## Getting Started

```bash
# Install dependencies
make install

# Start infrastructure
make up

# Run migrations
make migrate

# Start all services
make dev
```

Access the UI at http://localhost:8501

## Project Structure

```
.
├── apps/
│   ├── api/         # FastAPI REST API
│   ├── worker/      # Celery worker
│   ├── simulator/   # EnergyPlus orchestrator
│   └── ui/          # Streamlit dashboard
├── libs/
│   └── core/        # Shared models and utilities
├── migrations/      # Alembic database migrations
└── tests/           # Test suite
```

## Contributing

See [CONTRIBUTING.md](../CONTRIBUTING.md) for development guidelines.

## License

MIT License - see [LICENSE](../LICENSE) for details.
