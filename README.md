# Knowledge Graph RAG Agent

A local-first Knowledge Graph RAG platform. The repository root is the Python/FastAPI backend; the Next.js frontend lives in `frontend/`.

## Layout

```
.
├── app/               # FastAPI backend package (runs from the repository root)
├── tests/             # Backend tests
├── frontend/          # Next.js App Router application (npm)
├── infra/             # PostgreSQL initialization and smoke scripts
├── docs/              # Product, UI, and architecture documentation
├── openspec/          # OpenSpec changes and capability specs
├── docker-compose.yml # PostgreSQL + pgvector, Neo4j, Redis
├── pyproject.toml     # Backend dependencies and tooling (uv)
└── Makefile           # Root developer commands
```

## Prerequisites

- Python 3.12+ and [uv](https://docs.astral.sh/uv/)
- Node.js 20+ and npm
- Docker with the Compose plugin

## Setup

```bash
cp .env.example .env
cp frontend/.env.example frontend/.env
make setup        # uv sync + npm install in frontend/
make infra-up     # start PostgreSQL, Neo4j, Redis
make dev          # run backend on :8000 and frontend on :3000
```

Verify the backend:

```bash
curl http://localhost:8000/api/v1/health/live
curl http://localhost:8000/api/v1/health/ready
```

Open http://localhost:3000 to see the application shell and backend connectivity.

## Commands

| Command | Purpose |
|---|---|
| `make setup` | Install backend (`uv sync`) and frontend (`npm install`) dependencies |
| `make dev` | Run the backend and frontend development servers |
| `make infra-up` | Start local Docker services |
| `make infra-down` | Stop local Docker services (volumes are preserved) |
| `make infra-smoke` | Check all services are healthy (`--persistence` to verify data survives a restart) |
| `make lint` | Run backend and frontend linters |
| `make typecheck` | Run backend and frontend type checkers |
| `make test` | Run backend and frontend test suites |
| `make build` | Build the frontend for production |

## Configuration

The backend reads configuration from the root `.env` (see `.env.example`). The frontend reads only `NEXT_PUBLIC_*` variables from `frontend/.env` (see `frontend/.env.example`).

Server secrets such as `POSTGRES_PASSWORD`, `NEO4J_PASSWORD`, `REDIS_URL`, and `OPENAI_API_KEY` must never be exposed to the browser. Only `NEXT_PUBLIC_API_BASE_URL` is client-visible.

## Service ports

| Service | Port |
|---|---|
| Frontend | 3000 |
| Backend | 8000 |
| PostgreSQL | 5433 |
| Neo4j HTTP | 7474 |
| Neo4j Bolt | 7687 |
| Redis | 6379 |

## Documentation

- `docs/features.md` — product capabilities
- `docs/ui-design.md` — UI/UX direction
- `docs/agent-context.md` — agent architecture and streaming
- `agent.md` — implementation workflow and boundaries
