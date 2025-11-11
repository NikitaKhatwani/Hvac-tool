.PHONY: help install dev up down migrate seed lint format type test clean run-sim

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
	@echo "  type        - Run mypy type checking"
	@echo "  test        - Run pytest suite"
	@echo "  clean       - Clean build artifacts"
	@echo "  run-sim     - Run example simulation"

install:
	@echo "Installing dependencies with uv..."
	uv sync --all-packages
	@echo "Installing pre-commit hooks..."
	uv run pre-commit install

dev:
	@echo "Starting services in development mode..."
	docker-compose up postgres redis -d
	@echo "Waiting for services to be ready..."
	@sleep 3
	@echo "Starting API, Worker, and UI..."
	@trap 'kill 0' SIGINT; \
	(cd apps/api && uv run uvicorn app.main:app --reload --port 8000) & \
	(cd apps/worker && uv run celery -A worker.celery_app worker --loglevel=info) & \
	(cd apps/ui && uv run streamlit run ui/main.py --server.port 8501) & \
	wait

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
	cd migrations && uv run alembic upgrade head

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
	@echo "Running mypy type checking..."
	uv run mypy apps/ libs/ infra/cdk/ --exclude 'infra/cdk/app.py' --exclude 'infra/cdk/cdk.out'

test:
	@echo "Running pytest suite..."
	uv run pytest

clean:
	@echo "Cleaning build artifacts..."
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .pytest_cache -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .mypy_cache -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .ruff_cache -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete
	rm -rf htmlcov/ .coverage

run-sim:
	@echo "Running example simulation..."
	uv run python -m simulator run \
		--params examples/sample_params.json \
		--out ./artifacts/runs/example-run
