.PHONY: help install dev up down migrate seed lint format type test clean run-sim run-api run-worker run-ui

# Create .env from .env.example if it doesn't exist
$(shell test -f .env || cp .env.example .env)

# Load environment variables from .env file
include .env
export $(shell cut -d= -f1 .env)

help:
	@echo "EnergyPlus Platform - Available targets:"
	@echo "  install     - Install all dependencies with uv"
	@echo "  dev         - Run all services in development mode"
	@echo "  up          - Start Docker infrastructure (Postgres, Redis)"
	@echo "  down        - Stop all Docker containers"
	@echo "  migrate     - Run Alembic database migrations"
	@echo "  seed        - Seed sample data"
	@echo "  lint        - Run ruff linter"
	@echo "  format      - Auto-format code with ruff"
	@echo "  type        - Run pyright type checking"
	@echo "  test        - Run pytest suite"
	@echo "  clean       - Clean build artifacts"
	@echo "  run-sim     - Run example simulation"

install:
	@echo "Installing dependencies with uv..."
	uv sync --all-packages
	@echo "Creating artifacts directory..."
	mkdir -p artifacts
	@echo "Installing pre-commit hooks..."
	uv run pre-commit install

dev:
	@echo "Starting services in development mode..."
	docker-compose up postgres redis -d
	@echo "Waiting for services to be ready..."
	@sleep 3
	@echo "Starting API, Worker, and UI... with artifacts mounted at ${ARTIFACTS_BASE_PATH}"
	@trap 'kill 0' SIGINT; \
	$(MAKE) run-api & \
	$(MAKE) run-worker & \
	$(MAKE) run-ui & \
	wait

# Per-service targets invoked via $(MAKE) so each is a separate make process
run-api:
	@cd apps/api && uv run uvicorn app.main:app --reload --port 8001

run-worker:
	@cd apps/worker && uv run celery -A worker.celery_app worker --loglevel=info

run-ui:
	@cd apps/ui && uv run streamlit run ui/main.py --server.port=8501

up:
	@echo "Starting Docker infrastructure..."
	docker-compose up -d postgres redis
	@echo "Waiting for Postgres to be ready..."
	@sleep 3

down:
	@echo "Stopping all Docker containers..."
	docker-compose down

migrate:
	@echo "Running Alembic migrations..."
	uv run alembic -c migrations/alembic.ini upgrade head

seed:
	@echo "Seeding sample data..."
	uv run python -m scripts.seed_weather

lint:
	@echo "Running ruff linter..."
	uv run ruff check .

format:
	@echo "Formatting code with ruff..."
	uv run ruff check --fix .
	uv run ruff format .

type:
	@echo "Running pyright type checking..."
	uv run pyright

test:
	@echo "Running pytest suite..."
	uv run pytest

clean:
	@echo "Cleaning build artifacts..."
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .pytest_cache -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .pyright -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .ruff_cache -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete
	rm -rf htmlcov/ .coverage

run-sim:
	@echo "Running example simulation..."
	uv run python -m simulator run \
		--params examples/sample_params.json \
		--out ./artifacts/runs/example-run
