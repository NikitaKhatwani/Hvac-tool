# VS Code Debugging Guide

This directory contains VS Code configurations for debugging the EnergyPlus platform services.

## Prerequisites

1. **Install Python extension**: `ms-python.python`
2. **Install Ruff extension**: `charliermarsh.ruff`
3. **Activate virtual environment**: Source the `.venv` in your terminal
4. **Start infrastructure**: Run `make up` to start Postgres and Redis

## Debug Configurations

### Individual Services

#### 1. Debug API (FastAPI)
- **Launch**: Press `F5` or select from debug dropdown
- **Breakpoints**: Set breakpoints in `apps/api/app/` files
- **Access**: API runs on http://localhost:8000
- **Hot reload**: Enabled (changes auto-reload)
- **Use case**: Debug API endpoints, request handling, database queries

#### 2. Debug Worker (Celery)
- **Launch**: Select "Debug Worker (Celery)" from debug dropdown
- **Breakpoints**: Set in `apps/worker/worker/tasks.py`
- **Note**: Uses `--pool=solo` for single-process debugging
- **Use case**: Debug task execution, simulation logic, error handling

#### 3. Debug UI (Streamlit)
- **Launch**: Select "Debug UI (Streamlit)" from debug dropdown
- **Breakpoints**: Set in `apps/ui/ui/pages/*.py`
- **Access**: UI runs on http://localhost:8501
- **Use case**: Debug UI interactions, API client calls, visualization

#### 4. Debug Simulator CLI
- **Launch**: Select "Debug Simulator CLI"
- **Breakpoints**: Set in `apps/simulator/simulator/` files
- **Use case**: Debug IDF generation, E+ invocation, result parsing
- **Output**: Check `artifacts/debug-run/` for results

### Testing

#### Debug Current Test File
- **Usage**: Open a test file and press `F5`
- **Breakpoints**: Set in test file or source code
- **Args**: `-v -s` (verbose, no capture)

#### Debug All Tests
- **Usage**: Select "Debug All Tests"
- **Runs**: Entire test suite in `tests/`

### Full Stack Debugging

#### Debug Full Stack (Compound)
- **Launch**: Select "Debug Full Stack (API + Worker + UI)"
- **Starts**: All three services simultaneously
- **Use case**: Debug inter-service communication, end-to-end flows
- **Note**: Requires infrastructure running (`make up`)

## Keyboard Shortcuts

- `F5` - Start debugging (current configuration)
- `Shift+F5` - Stop debugging
- `Ctrl+Shift+F5` - Restart debugging
- `F9` - Toggle breakpoint
- `F10` - Step over
- `F11` - Step into
- `Shift+F11` - Step out

## Tips

### Setting Breakpoints

```python
# Set breakpoints in VS Code by clicking left of line numbers
# Or add this in code for conditional debugging:
import debugpy
debugpy.breakpoint()  # Pauses execution here
```

### Debug Console

When paused at a breakpoint, use the Debug Console to:
```python
# Inspect variables
print(run.params)

# Execute code
result = db.query(Run).count()

# Import and test functions
from core.models import Run
```

### Environment Variables

Edit `.vscode/launch.json` to modify environment variables per configuration:
```json
"env": {
  "DATABASE_URL": "postgresql://...",
  "LOG_LEVEL": "DEBUG"
}
```

### Debugging Worker Tasks

The worker uses `--pool=solo` for debugging. This runs in a single process, which allows debugger to attach. In production, remove this flag for multiprocessing.

### Remote Debugging (Docker)

To debug services running in Docker:

1. Add to Dockerfile:
```dockerfile
RUN pip install debugpy
```

2. Modify entrypoint:
```dockerfile
CMD python -m debugpy --listen 0.0.0.0:5678 --wait-for-client -m uvicorn ...
```

3. Add port mapping in `docker-compose.yml`:
```yaml
ports:
  - "5678:5678"
```

4. Create "Attach to Docker" configuration in `launch.json`:
```json
{
  "name": "Attach to Docker API",
  "type": "debugpy",
  "request": "attach",
  "connect": {
    "host": "localhost",
    "port": 5678
  },
  "pathMappings": [
    {
      "localRoot": "${workspaceFolder}/apps/api",
      "remoteRoot": "/app/apps/api"
    }
  ]
}
```

## Troubleshooting

### "Module not found" errors
- Ensure `.venv` is activated: `source .venv/bin/activate`
- Run `uv sync --all-packages`
- Check `python.defaultInterpreterPath` in settings.json

### Breakpoints not hitting
- Verify `justMyCode: false` in launch.json
- Check that service is running in debug mode
- Ensure no syntax errors in code

### Database connection errors
- Run `make up` to start Postgres/Redis
- Check `DATABASE_URL` in launch.json env
- Verify services are healthy: `docker ps`

### Worker tasks not executing
- Ensure Redis is running
- Check Celery logs in Debug Console
- Verify task registration in `worker.celery_app`

### Hot reload not working
- FastAPI: `--reload` flag should be present in args
- Streamlit: Automatically detects file changes
- Worker: Restart manually after code changes

## VS Code Tasks

Use `Ctrl+Shift+P` → "Tasks: Run Task":

- **Start Infrastructure** - Starts Postgres & Redis
- **Stop Infrastructure** - Stops all containers
- **Run Migrations** - Applies Alembic migrations
- **Lint (Ruff)** - Runs linter
- **Format (Ruff)** - Auto-formats code
- **Type Check (pyright)** - Runs type checker
- **Run Tests** - Executes pytest suite

## Recommended Extensions

```json
{
  "recommendations": [
    "ms-python.python",
    "charliermarsh.ruff",
    "ms-python.vscode-pylance",
    "ms-python.debugpy",
    "tamasfe.even-better-toml",
    "redhat.vscode-yaml"
  ]
}
```

Save this to `.vscode/extensions.json` for automatic recommendations.
