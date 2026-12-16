# Knowledge Graph RAG Agent

A local-first Knowledge Graph RAG platform. The repository root is the Python/FastAPI backend; the Next.js frontend lives in `frontend/`.

## Layout

```
.
├── app/               # FastAPI backend package (runs from the repository root)
│   ├── jobs/          # Celery application and ingestion task
│   ├── pipeline/      # PDF extraction, OCR, chunking, embeddings, orchestration
│   ├── repositories/  # Database access
│   ├── storage/       # Local filesystem and Cloudflare R2 object storage
│   └── services/      # Ingestion job lifecycle
├── alembic/           # Database migrations
├── tests/             # Backend unit tests and opt-in integration tests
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
- [Tesseract OCR](https://github.com/tesseract-ocr/tesseract) for scanned PDF pages:
  - macOS: `brew install tesseract`
  - Debian/Ubuntu: `sudo apt-get install -y tesseract-ocr`

Without Tesseract, digital-text PDFs still ingest. Pages that need OCR are reported with an `ocr_unavailable` page error and the ingestion ends as `partially_completed` when other pages produced text, or `failed` when no page did.

## Setup

```bash
cp .env.example .env
cp frontend/.env.example frontend/.env
make setup        # uv sync + npm install in frontend/
make infra-up     # start PostgreSQL (pgvector), Neo4j, Redis
make migrate      # apply Alembic migrations
make dev          # run API on :8000, frontend on :3000, and the Celery worker
```

`make dev` starts all three development processes. You can also run each one separately:

```bash
uv run uvicorn app.asgi:app --reload --port 8000   # API
npm --prefix frontend run dev                      # frontend
make worker                                        # Celery ingestion worker
```

Verify the backend:

```bash
curl http://localhost:8000/api/v1/health/live
curl http://localhost:8000/api/v1/health/ready
```

Open http://localhost:3000/documents to upload a PDF and follow its ingestion status. You can also upload from the command line:

```bash
curl -F "file=@document.pdf" http://localhost:8000/api/v1/documents
```

Ingestion requires `OPENAI_API_KEY` for embeddings. Without it, an accepted document reaches the embedding stage and fails with `embedding_not_configured`; the stored original remains available for a later retry after configuring the key.

## Commands

| Command | Purpose |
|---|---|
| `make setup` | Install backend (`uv sync`) and frontend (`npm install`) dependencies |
| `make migrate` | Apply database migrations with Alembic |
| `make dev` | Run the API, frontend, and Celery worker development processes |
| `make worker` | Run the Celery ingestion worker |
| `make infra-up` | Start local Docker services |
| `make infra-down` | Stop local Docker services (volumes are preserved) |
| `make infra-smoke` | Check all services are healthy (`--persistence` to verify data survives a restart) |
| `make lint` | Run backend and frontend linters |
| `make typecheck` | Run backend and frontend type checkers |
| `make test` | Run backend and frontend unit test suites |
| `make test-integration` | Run opt-in backend integration tests against running PostgreSQL and Redis |
| `make build` | Build the frontend for production |

## Configuration

The backend reads configuration from the root `.env` (see `.env.example`). The frontend reads only `NEXT_PUBLIC_*` variables from `frontend/.env` (see `frontend/.env.example`).

New document-ingestion settings:

| Variable | Default | Purpose |
|---|---|---|
| `UPLOAD_MAX_BYTES` | `26214400` | Maximum upload size in bytes (25 MiB) |
| `UPLOAD_ALLOWED_EXTENSIONS` | `.pdf` | Comma-separated accepted extensions |
| `UPLOAD_ALLOWED_CONTENT_TYPES` | `application/pdf` | Comma-separated accepted content types |
| `STORAGE_BACKEND` | `local` | `local` filesystem or `r2` |
| `STORAGE_LOCAL_DIR` | `var/uploads` | Directory for stored originals when using local storage |
| `R2_ACCOUNT_ID` | unset | Required when `STORAGE_BACKEND=r2` |
| `R2_ACCESS_KEY_ID` | unset | Required when `STORAGE_BACKEND=r2` |
| `R2_SECRET_ACCESS_KEY` | unset | Required when `STORAGE_BACKEND=r2` |
| `R2_BUCKET` | unset | Required when `STORAGE_BACKEND=r2` |
| `CHUNK_MAX_CHARS` | `2000` | Maximum characters per embedded chunk |
| `CHUNK_OVERLAP_CHARS` | `200` | Overlap between consecutive chunks in a section |
| `OCR_MIN_TEXT_CHARS` | `50` | Text-layer threshold below which OCR is attempted |
| `EMBEDDING_MODEL` | `text-embedding-3-small` | OpenAI embedding model |
| `EMBEDDING_BATCH_SIZE` | `64` | Inputs sent per embedding request |
| `EMBEDDING_MAX_RETRIES` | `3` | Retries after a transient embedding provider failure |
| `INGESTION_STALE_SECONDS` | `300` | Age after which a non-terminal job can be taken over or retried |
| `INGESTION_TIMEOUT_SECONDS` | `3600` | Celery soft time limit for one ingestion task |
| `LOCAL_OWNER_ID` | `local-owner` | Placeholder document owner until authentication is added |

`REDIS_URL` is used as the Celery broker. `OPENAI_API_KEY` configures embeddings.

Server secrets such as `POSTGRES_PASSWORD`, `NEO4J_PASSWORD`, `REDIS_URL`, `R2_SECRET_ACCESS_KEY`, and `OPENAI_API_KEY` must never be exposed to the browser. Only `NEXT_PUBLIC_API_BASE_URL` is client-visible.

## Testing

Unit tests run without external services:

```bash
make test
```

Integration tests are opt-in and require PostgreSQL (with pgvector) and Redis:

```bash
make infra-up
make test-integration
```

They run migrations, pgvector round-trips, uniqueness and single-active-job constraints, claim/heartbeat/stale behavior, and clean-slate retries. CI provides PostgreSQL and Redis service containers and installs Tesseract.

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
- `openspec/changes/add-document-ingestion/` — document ingestion proposal, design, specs, and tasks
