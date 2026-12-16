SHELL := /bin/bash
.DEFAULT_GOAL := help

.PHONY: help setup setup-backend setup-frontend migrate dev worker infra-up infra-down infra-logs infra-smoke lint lint-backend lint-frontend typecheck typecheck-backend typecheck-frontend test test-backend test-frontend test-integration build format

help: ## Show available commands
	@grep -E '^[a-zA-Z0-9_-]+:.*?## ' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-22s\033[0m %s\n", $$1, $$2}'

setup: setup-backend setup-frontend ## Install backend and frontend dependencies

setup-backend: ## Install backend dependencies with uv
	uv sync

setup-frontend: ## Install frontend dependencies with npm
	npm --prefix frontend install

migrate: ## Apply database migrations
	uv run alembic upgrade head

dev: ## Run backend, frontend, and ingestion worker development processes
	@echo "Backend: http://localhost:8000  Frontend: http://localhost:3000  Worker: celery"
	@uv run uvicorn app.asgi:app --reload --port 8000 & \
		backend=$$!; \
		npm --prefix frontend run dev & \
		frontend=$$!; \
		$(MAKE) worker & \
		worker=$$!; \
		trap 'kill $$backend $$frontend $$worker 2>/dev/null' EXIT INT TERM; \
		wait

worker: ## Run the Celery ingestion worker
	uv run celery -A app.worker:celery_app worker --loglevel=info

infra-up: ## Start local infrastructure
	docker compose up -d

infra-down: ## Stop local infrastructure (volumes preserved)
	docker compose down

infra-logs: ## Follow local infrastructure logs
	docker compose logs -f

infra-smoke: ## Check infrastructure health (ARGS=--persistence to verify restart persistence)
	bash infra/smoke.sh $(ARGS)

lint: lint-backend lint-frontend ## Lint backend and frontend

lint-backend: ## Lint backend
	uv run ruff check app tests

lint-frontend: ## Lint frontend
	npm --prefix frontend run lint

typecheck: typecheck-backend typecheck-frontend ## Type check backend and frontend

typecheck-backend: ## Type check backend
	uv run pyright

typecheck-frontend: ## Type check frontend
	npm --prefix frontend run typecheck

test: test-backend test-frontend ## Test backend and frontend

test-backend: ## Test backend
	uv run pytest

test-frontend: ## Test frontend
	npm --prefix frontend run test

test-integration: ## Run opt-in backend integration tests (requires infra-up)
	RUN_INTEGRATION_TESTS=1 uv run pytest tests/integration

build: ## Build frontend for production
	npm --prefix frontend run build

format: ## Format backend code
	uv run ruff format app tests
