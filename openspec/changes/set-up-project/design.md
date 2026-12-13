# Design

## Context

The repository is a documentation-only greenfield with an established target stack in `docs/features.md`, `docs/ui-design.md`, and `docs/agent-context.md`. This design establishes the runnable skeleton those documents assume: a Next.js frontend, a FastAPI backend, and local PostgreSQL/Neo4j/Redis. See `proposal.md` for motivation and the change specs for required behavior.

Constraints carried from the project docs:

- Next.js owns routing/rendering; FastAPI owns the API boundary; LangGraph is not part of this change.
- The browser must not connect directly to PostgreSQL, Neo4j, Redis, or provider secrets.
- PostgreSQL with `pgvector` is the chosen vector store; Neo4j remains graph-only.
- Keep infrastructure proportional: no queues, auth provider, or deployment platform yet.

## Goals / Non-Goals

**Goals:**

- One-command local startup and a reproducible first-run path on macOS/Linux.
- Independent builds for frontend and backend, with no monorepo workspace tooling.
- Health/readiness endpoints that prove the three data services are reachable.
- Configuration that fails fast and never ships server secrets to the browser.
- CI that enforces lint, typecheck, and tests for both applications.

**Non-Goals:**

- Ingestion, retrieval, ontology, agent orchestration, chat streaming, or any product page beyond a shell.
- Database table/graph schemas for product data (only extension/connectivity setup).
- Authentication provider integration, multi-tenant workspaces, or deployment infrastructure.
- A shared contracts package; only a small local health-response shape is needed for the shell.

## Decisions

### Flat layout: backend at the repository root, frontend in `frontend/`

- The repository root is the Python backend project: `pyproject.toml`, `uv.lock`, the `app/` package, and `tests/` live at the root and are managed with `uv`. The backend runs from the repository root.
- The Next.js/TypeScript frontend lives in `frontend/` with its own `package.json` and lockfile, installed with `npm`. It is not a workspace package.
- There is no pnpm workspace, monorepo tool, or shared workspace package.
- Root commands are exposed through a `Makefile` that wraps `uv` and `npm`, so contributors use one entry point (`make setup`, `make dev`, `make lint`, `make typecheck`, `make test`, `make infra-up`, `make infra-down`).
- **Alternatives:** pnpm workspace monorepo (extra tooling and nesting the project does not need yet); separate `apps/*` directories (adds a layer above the backend, which the project wants runnable from root).
- **Why:** the simplest structure that keeps each ecosystem on its native package manager while allowing the backend to run directly from the repository root.

### No shared contracts package (for now)

- Cross-service payload shapes are not centralized in this change. The frontend keeps a small local TypeScript type for the health response it consumes, and the backend defines the same shape with Pydantic.
- The foundation health response is small and stable, so duplicating its shape on the client is acceptable until richer payloads exist.
- **Alternatives:** generate types from FastAPI's OpenAPI output (adds a build step before any product payloads exist); a shared JSON Schema package (matches the rejected monorepo structure and is not needed yet).
- **Why:** avoid premature tooling; introduce a shared contract when retrieval, streaming, or other richer payloads justify it.

### Backend structure and readiness checks

- The root backend uses an application factory (`create_app()`), `pydantic-settings` for validated configuration, and versioned routes under `/api/v1`.
- Endpoints: `/api/v1/health/live` (process only) and `/api/v1/health/ready` (checks PostgreSQL, Neo4j, Redis concurrently with short timeouts).
- Readiness uses lightweight clients (`asyncpg`, `neo4j` async driver, `redis.asyncio`) rather than adding an ORM now; product persistence models arrive with their own changes.
- Structured JSON logging via the standard library with request IDs.
- Health responses include the application version; no cross-service contract version is tracked yet.
- **Alternatives:** sync SQLAlchemy/psycopg now (no models to justify it); separate `/health` and `/ready` unversioned (spec calls for versioned endpoints).
- **Why:** readiness must reflect real dependency state, but the foundation should not prejudge the persistence layer.

### Frontend shell

- Next.js App Router with TypeScript, Tailwind CSS, and shadcn/ui initialized with the base tokens matching `docs/ui-design.md` (neutral surfaces, restrained accent), living in `frontend/`.
- The root route renders a minimal shell that fetches the backend health endpoint server-side (or via a route handler) and shows connectivity and application version without fabricated metrics.
- `@ai-sdk/react`, React Flow, and Recharts are not installed until a change needs them.
- **Alternatives:** build the sidebar/dashboard now (scope creep, would create placeholder data); static placeholder page (fails the connectivity scenario).
- **Why:** the shell proves the full request path while leaving UI architecture to later UI changes.

### Local infrastructure

- Docker Compose services: `pgvector/pgvector:pg16` (host 5433), `neo4j:5-community` (7474/7687), `redis:7-alpine` (6379), defined in the root `docker-compose.yml`.
- An init SQL script under `infra/` runs `CREATE EXTENSION IF NOT EXISTS vector;` on first database creation.
- Named volumes for all three services; health checks gate dependent startup; Neo4j memory limits set modestly for laptops.
- **Alternatives:** pgvector in a managed cloud instance (not local/reproducible); Neo4j embedded (not representative); Qdrant (user selected pgvector).
- **Why:** matches the chosen vector store and keeps the service count minimal.

### Configuration model

- Root `.env.example` documents backend values (database URLs, `OPENAI_API_KEY` placeholder, service credentials and ports); `frontend/.env.example` lists only `NEXT_PUBLIC_API_BASE_URL`.
- Backend settings validate required values at startup and fail with the missing variable name.
- Only `NEXT_PUBLIC_*` values may be read in client components; server secrets are never prefixed or imported there.
- **Alternatives:** a single env file shared by all processes (risk of leaking server values into the browser bundle); dotenv-free (worse onboarding).
- **Why:** the split makes the browser/server boundary explicit, matching `docs/agent-context.md`.

### CI

- GitHub Actions workflow with two jobs: web (in `frontend/`: `npm ci`, lint, typecheck, test, build) and api (at root: `uv sync`, ruff, mypy or pyright, pytest).
- Compose configuration is validated with `docker compose config` rather than starting services in CI.
- **Alternatives:** full integration job starting containers (slow and flaky before product code exists); no CI (contradicts the spec).
- **Why:** fast feedback now; integration tests arrive with features that need them.

## Risks / Trade-offs

- [pgvector image/extension mismatch] → pin the image tag, run the init script idempotently, and verify in readiness tests.
- [Neo4j memory pressure on laptops] → set heap/page-cache limits and document how to override them.
- [Contributors lack `uv`, `npm`, or Docker] → document prerequisites in the setup guide and fail commands with actionable messages.
- [Readiness checks slow or hang] → use short per-dependency timeouts and report each dependency independently.
- [Health response shape drifts between frontend and backend without a shared contract] → keep the health payload minimal and assert its shape in backend tests; introduce a shared contract when richer payloads appear.

## Migration Plan

1. Add root tooling and the frontend/backend folders, then scaffold both apps without product routes.
2. Add infrastructure and environment templates; verify health/readiness against running services.
3. Wire the frontend shell to the backend health endpoint, then enable CI.
4. Rollback: delete the frontend package, backend package, infrastructure, and tooling files; no existing product code or data is modified by this change.

## Open Questions

- Whether to introduce a shared contract package once retrieval/streaming payloads exist.
- Authentication provider and session model (deferred until authentication work).
- Deployment target and production infrastructure (deferred; design intentionally local-first).
- Exact vector index parameters in pgvector (deferred until embeddings and retrieval are specified).
