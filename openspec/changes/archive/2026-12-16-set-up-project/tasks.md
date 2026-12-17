# Tasks

## 1. Repository layout and root tooling

- [x] 1.1 Create the layout with the backend at the repository root (`pyproject.toml`, `app/`, `tests/`) and the frontend in `frontend/`, plus a root `README.md`, and verify the structure and `git status` look correct
- [x] 1.2 Set up the `frontend/` Next.js project with its own `package.json` and lockfile installed via `npm`, and verify `npm install` succeeds from a clean checkout with no pnpm or workspace files
- [x] 1.3 Add the root `Makefile` entry points (`setup`, `dev`, `lint`, `typecheck`, `test`, `infra-up`, `infra-down`) that wrap `uv` (backend) and `npm` (frontend), and verify `make help` lists each target
- [x] 1.4 Add root ignore/config files (`.editorconfig`, `.gitignore` covering Python and Node artifacts, `.env` patterns) and verify no generated or secret files are tracked by `git status`

## 2. Local infrastructure

- [x] 2.1 Add the root `docker-compose.yml` with PostgreSQL (`pgvector/pgvector:pg16`), Neo4j, and Redis services, named volumes, health checks, and documented ports, and verify `docker compose config` validates
- [x] 2.2 Add the PostgreSQL initialization script under `infra/` enabling the `vector` extension and verify a fresh `make infra-up` followed by `\dx` shows the extension installed
- [x] 2.3 Set Neo4j memory limits and document overrides, and verify the Neo4j browser endpoint is reachable after startup
- [x] 2.4 Add an infrastructure smoke check (script or make target) verifying all three services report healthy and data survives `infra-down`/`infra-up`, and verify the check passes locally

## 3. Backend application

- [x] 3.1 Scaffold the root backend with `pyproject.toml`, `uv.lock`, and the `app` package using an application factory, and verify `uv sync` and app import succeed
- [x] 3.2 Implement validated settings with `pydantic-settings` and a root `.env.example`, and verify startup fails naming a missing required variable and succeeds with example values
- [x] 3.3 Implement `/api/v1/health/live` and `/api/v1/health/ready` with per-dependency timeouts and application-version reporting, and verify tests cover healthy, degraded, and unreachable dependency cases
- [x] 3.4 Implement the documented error shape and structured JSON logging with request IDs, and verify tests assert the error shape and that logs are valid JSON
- [x] 3.5 Add CORS configuration for the configured frontend origin, and verify tests confirm allowed and rejected origins
- [x] 3.6 Add backend lint, typecheck, and test commands (`ruff`, `pyright` or `mypy`, `pytest`) to `pyproject.toml`, and verify `make lint`, `make typecheck`, and `make test` pass for the API

## 4. Frontend application

- [x] 4.1 Scaffold `frontend/` with Next.js App Router, TypeScript, Tailwind CSS, and shadcn/ui base configuration, and verify `npm run build` succeeds
- [x] 4.2 Add the shared application shell with the neutral design tokens from `docs/ui-design.md`, and verify the root route renders with loading and error states
- [x] 4.3 Connect the shell to the backend `/api/v1/health/ready` endpoint using a small local response type and display connectivity plus application version, and verify tests cover reachable, unreachable, and unexpected-response states
- [x] 4.4 Ensure only `NEXT_PUBLIC_*` values are client-visible and add `frontend/.env.example`, and verify the production bundle contains no server secrets
- [x] 4.5 Add frontend lint, typecheck, and test commands, and verify `make lint`, `make typecheck`, and `make test` pass for the web app

## 5. CI and developer documentation

- [x] 5.1 Add the CI workflow with web and API jobs (web runs in `frontend/` with npm, API runs at root with uv), and verify the workflow config parses and the same commands pass locally
- [x] 5.2 Write the root setup guide covering prerequisites, environment files, service startup, app startup, health verification, and quality commands, and verify the steps work on a clean checkout
- [x] 5.3 Document the configuration boundary in the `frontend/` and root backend READMEs, and verify each documents every required variable and no secret values

## 6. Integration verification

- [x] 6.1 From a clean checkout, run `make setup`, `make infra-up`, and `make dev`, and verify the frontend root route reports backend connectivity with the expected application version
- [x] 6.2 Verify readiness degrades correctly by stopping one infrastructure service at a time and confirming the reported dependency matches
- [x] 6.3 Run every documented quality command from the root and verify each exits successfully

## Workflow follow-up

- Review the change, then apply it.
- Archive the change after implementation is verified.
