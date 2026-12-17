# Proposal

## Why

The repository currently contains only product and architecture documentation; there is no runnable code or local infrastructure. Every future capability would otherwise start by inventing its own project structure, service configuration, and payload types. Setting up the foundation now gives a single, reproducible starting point where the FastAPI backend runs from the repository root and the Next.js frontend lives in its own `frontend/` folder, so later changes focus on product behavior instead of scaffolding.

## What Changes

- Establish a flat repository layout: the Python/FastAPI backend lives at the repository root, and the Next.js/TypeScript frontend lives in a `frontend/` subfolder. There is no pnpm workspace, monorepo tooling, or shared workspace package.
- Scaffold the Next.js App Router application in `frontend/` with TypeScript, Tailwind CSS, shadcn/ui conventions, its own `package.json` installed with npm, and a minimal application shell placeholder.
- Scaffold the FastAPI application at the repository root with typed settings validation, structured logging, and versioned health/readiness endpoints under `/api/v1`.
- Add local infrastructure via Docker Compose: PostgreSQL with the `pgvector` extension, Neo4j, and Redis, with persistent volumes and health checks.
- Add environment configuration templates and validation for both apps (root `.env.example` for the backend, `frontend/.env.example` for the web app).
- Define cross-service payload shapes locally on each side for now; no shared contracts package is introduced by this change.
- Add root developer tooling and commands for install, lint, format, typecheck, test, and local service orchestration, plus a setup/run guide.
- Add a minimal CI check that validates frontend and backend lint/typecheck/test commands.

## Capabilities

### New Capabilities

- `platform-foundation`: How the repository is structured and how the local development environment is defined, started, and verified, including service topology, health/readiness endpoints, configuration validation, and standard developer commands.

### Modified Capabilities

None. No existing capability specifications currently exist.

## Impact

- **New code:** `frontend/` (Next.js), a root-level backend package (`app/`) with `pyproject.toml` and `tests/`, root `docker-compose.yml`, and `infra/` initialization scripts.
- **Dependencies:** Next.js, React, TypeScript, Tailwind CSS, shadcn/ui (npm); Python, FastAPI, Pydantic, `uv`; PostgreSQL + pgvector, Neo4j, Redis Docker images.
- **Configuration:** New root and `frontend/` `.env.example` files and validated settings objects; no secrets committed to the repository.
- **Developer workflow:** New root commands and a setup guide become the standard way to run the project locally.
- **Systems:** Local Docker services and their ports must be documented and consistent for all contributors and CI.
- **Follow-on work:** Agent orchestration, ingestion, retrieval, product UI pages, and a shared contracts package (only if later justified) are intentionally out of scope.
