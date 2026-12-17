# Design

## Context

The platform is a runnable skeleton: FastAPI with an application factory, validated settings, health/readiness endpoints, structured JSON logging with request IDs, and a consistent error shape (`{"error": {"code", "message"}}`); a Next.js shell whose sidebar is a static label list; Docker Compose providing PostgreSQL with pgvector, Neo4j, and Redis; CI running lint/typecheck/test for both apps plus compose validation. Database access is limited to readiness checks over raw `asyncpg`/`neo4j`/`redis.asyncio` clients — there are no tables, migrations, ORM models, background jobs, or product endpoints yet.

Constraints carried from the project docs (see `agent.md`, `docs/agent-context.md`, `docs/ui-design.md`): FastAPI owns the API boundary; PostgreSQL owns application records; pgvector is the vector store; Redis is available for background coordination; Celery is the documented job tooling; the browser never touches data services or secrets; provenance must survive every derived artifact; logs must not contain document content or credentials; the Documents page follows the documented UI patterns; no fabricated data or placeholder metrics.

This change introduces the first product data model and the first background worker, so its decisions also set the pattern later capabilities will follow.

## Goals / Non-Goals

**Goals:**

- Upload, validate, and store PDFs with owner-attributed records, and dispatch processing reliably.
- A pipeline that produces page-accurate, heading-aware, provenance-complete chunks with pgvector embeddings.
- Ingestion state and progress that the API and the Documents page can query at any time, including after worker crashes.
- Retries that are safe by construction: at most one active attempt per document, derived data replaced atomically per attempt, duplicates impossible by database constraint.
- A developer workflow where `make dev` starts everything and tests run without external services except an opt-in integration suite.

**Non-Goals:**

- Entity/relationship extraction, ontology, entity resolution, or Neo4j writes (the pipeline defines the stage boundary where they will be inserted).
- Document management (search/sort/filter, detail view with chunks, delete) — 3.2.
- Authentication and real authorization policy — 3.18; a principal stub is used instead.
- Vector retrieval, similarity search, and the ANN index over embeddings — 3.7.
- Retrieval playground, observability UI, streaming, or evaluation.

## Decisions

### D1: Celery worker over Redis, PostgreSQL as the source of truth for job state

- A Celery worker (prefork) consumes tasks from the existing Redis service. The task carries only the job id; everything else (document, parameters, file location) is loaded from PostgreSQL and object storage.
- Job state lives in an `ingestion_jobs` table, not in Celery's result backend. Status queries never touch the broker, and a killed worker leaves a queryable, retryable state.
- The API enqueues after committing the document and job rows. If the broker publish fails, the endpoint compensates (delete the stored object and the rows) and returns 503 `queue_unavailable` — matching "dispatch failure leaves nothing behind".
- **Alternatives:** in-process asyncio background tasks or FastAPI `BackgroundTasks` (work dies with the API process; no redelivery); ARQ/RQ (a second tooling choice when Celery is the documented stack); LangGraph (agent orchestration, not a job queue).
- **Why:** durable dispatch across API/worker restarts with tooling the project already names, and a status model that does not depend on the broker.

### D2: Async SQLAlchemy 2 with Alembic; one async database layer for API and worker

- SQLAlchemy 2.0 async engine on asyncpg (already a dependency) with `async_sessionmaker`; Alembic manages schema; `pgvector.sqlalchemy.Vector` maps the embedding column.
- The Celery task body is sync (prefork worker) but runs the async pipeline via `asyncio.run`, constructing the engine and session factory per task run — async engines must not be shared across event loops.
- **Alternatives:** a sync engine with psycopg for the worker (second driver and URL scheme to maintain); sync endpoints in FastAPI (abandons the established async convention); auto-migrating on app startup (hides schema changes; instead `make migrate` is part of the documented startup).
- **Why:** one persistence idiom for API and worker, versioned schema from day one, and pgvector support without a bespoke adapter.

### D3: Data model

Four tables in a single Alembic migration:

- `documents` — `id` (uuid pk), `owner_id` (indexed text), `filename`, `content_type`, `size_bytes`, `checksum_sha256`, `storage_backend`, `storage_key`, `created_at`, `updated_at`.
- `ingestion_jobs` — `id` (uuid pk), `document_id` (fk, cascade), `attempt`, `state` (`queued`/`processing`/`completed`/`partially_completed`/`failed`, enforced by check constraint), `stage` (`extracting`/`chunking`/`embedding`, null until running), `pipeline_version`, `parameters` (jsonb snapshot of the settings used), `pages_total`, `pages_processed`, `chunks_created`, `page_errors` (jsonb list of `{page, code, message}`), `error_code`, `error_message`, `created_at`, `started_at`, `finished_at`, `updated_at` (progress heartbeat). A partial unique index on `(document_id)` where `state IN ('queued','processing')` guarantees at most one active attempt per document.
- `document_pages` — `id`, `document_id` (fk, cascade), `ingestion_job_id` (fk, cascade), `page_number`, `text`, `extraction_method` (`text`/`ocr`), `headings` (jsonb, ordered, may be empty), `char_count`. Unique on `(document_id, page_number)`.
- `chunks` — `id`, `document_id` (fk, cascade), `ingestion_job_id` (fk, cascade), `chunk_index`, `text`, `page_start`, `page_end`, `section_path` (jsonb list of headings in effect; empty when unknown), `source_filename`, `ingestion_version`, `char_count`, `embedding vector(1536)`, `embedding_model`, `created_at`. Unique on `(document_id, chunk_index)`.

No ANN index is created in this change; HNSW/IVFFlat parameters are a vector-retrieval decision (3.7) and its migration will add the index.

### D4: Idempotent attempts — single active job, clean slate per attempt

- **Claim:** the worker atomically transitions the job `queued → processing` (`UPDATE ... WHERE id = :id AND state = 'queued'`). Zero rows updated means already claimed or terminal — exit. A task redelivered after a crash finds the job `processing`; it takes over only when `updated_at` is older than `INGESTION_STALE_SECONDS`, otherwise it exits (the previous worker is assumed alive). This single stale rule also defines "interrupted" for the retry endpoint.
- **Clean slate:** within the claim transaction, the worker deletes the document's existing `chunks` and `document_pages`. Every attempt starts from an empty derived set, so `partially_completed → retry` and any re-run can never mix or duplicate data; the unique constraints make duplicates impossible at the database level.
- **Finish:** `completed` (every page has text, every chunk embedded), `partially_completed` (≥1 chunk but some pages failed), `failed` (no usable chunks or a fatal error) — on `failed` the attempt's derived rows are deleted, so failed attempts expose nothing.
- **Retry endpoint:** owner-scoped; allowed for `failed`, `partially_completed`, and stale non-terminal jobs (the stale job is first marked `failed` with `ingestion_interrupted` in the same transaction); rejects fresh active jobs with 409 `ingestion_in_progress` and `completed` documents with 409 `ingestion_completed`. Retrying a `completed` document is intentionally not offered: without swap-on-success semantics a failed reprocess would destroy good data. If "reprocess completed" is wanted later, revisit with stage-then-swap semantics.
- **Why:** the feature's hard requirement — reprocessing must not create uncontrolled duplicates — is enforced by transaction boundaries plus constraints, not by convention.

### D5: Object storage abstraction — local filesystem default, R2 optional

- An async `ObjectStorage` protocol (`put`, `get`, `delete`, `exists`) with backends selected by `STORAGE_BACKEND`:
  - `local` (default): files under `STORAGE_LOCAL_DIR` (default `var/uploads`, gitignored); keys are system-generated (`documents/<uuid>/original.pdf`), never user-supplied names.
  - `r2`: S3-compatible via boto3 (`R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET`); sync boto3 calls wrapped in `asyncio.to_thread`. Required R2 settings are validated at startup only when the backend is selected. Unit tests cover the contract with a stubbed client; real credentials are needed for an end-to-end check.
- **Alternatives:** R2 only (uploads impossible without credentials — breaks local-first); Postgres `bytea` (no object semantics, bloats the database); a MinIO container (another service before it is needed).
- **Why:** matches the documented stack (Cloudflare R2) while keeping local development and tests credential-free; swapping backends later touches only configuration.

### D6: Principal and upload permission (local-owner stub)

- A `Principal` value with an `id` is resolved by a FastAPI dependency; this change ships a resolver that returns a fixed principal from `LOCAL_OWNER_ID` (default `local-owner`). An `UploadPolicy.can_upload(principal)` check gates uploads (default: any resolved principal may upload); the forbidden path (403 `upload_forbidden`) is exercised in tests by overriding the policy dependency.
- All document queries filter by `owner_id`; another owner's document answers 404 rather than revealing existence.
- **Alternatives:** API-key middleware now (prejudges the 3.18 design); no owner column (would need a backfill migration and weakens isolation from day one).
- **Why:** the spec requires permission checks and ownership; the stub keeps the seam real — 3.18 replaces the resolver and policy without touching endpoints, tables, or queries.

### D7: Upload and status API

- `POST /api/v1/documents` (multipart field `file`): authorize first (dependency, before the body is read) → extension check → read the multipart part with a hard size cap (`request.form(max_part_size=...)`), mapping over-limit bodies to 413 `file_too_large` and malformed bodies to the existing `validation_error` → verify the PDF signature within the first bytes → compute sha256 → store via `ObjectStorage` → insert `documents` + `ingestion_jobs` (`queued`) in one transaction → enqueue → 201 with the document and its ingestion status. Order matters: type, then size, then signature — every rejection happens before anything is stored.
- `GET /api/v1/documents/upload-config` → `{ allowed_extensions, allowed_content_types, max_bytes }` so the frontend renders real limits instead of duplicating them.
- `GET /api/v1/documents?limit=&cursor=` → owner-scoped keyset-paginated list (id, filename, content type, size, upload time, ingestion state).
- `GET /api/v1/documents/{id}` → document metadata plus current ingestion status (state, stage, pages processed/total, chunk count, attempt, pipeline version, timestamps, error, page errors).
- `POST /api/v1/documents/{id}/ingestion/retry` → 202 with the refreshed status (D4 rules).
- Error codes on the existing error shape: `unsupported_file_type` (415), `file_too_large` (413), `upload_forbidden` (403), `not_found` (404), `ingestion_in_progress` (409), `ingestion_completed` (409), `queue_unavailable` (503).
- Response models are Pydantic schemas versioned under `/api/v1`; the frontend mirrors them with zod (D10).

### D8: Pipeline stages and their failure semantics

`extracting → chunking → embedding → finish`, updating `stage`, `pages_processed`, and `updated_at` (heartbeat) as it goes. A `PIPELINE_VERSION` constant (initially `"1"`) is stamped on the job and copied to every chunk's `ingestion_version`; the job also stores a `parameters` snapshot (chunk size/overlap, embedding model, OCR thresholds) so any chunk can be explained.

1. **Extracting** — open the stored original (`storage_unavailable` if missing/unreadable); open the PDF (`pdf_invalid` for corrupt files, `pdf_encrypted` for password-protected ones). Per page: take the text layer; when it is thinner than `OCR_MIN_TEXT_CHARS`, rasterize the page (pypdfium2 at ~200 dpi) and OCR it with pytesseract, recording `extraction_method = "ocr"`. Headings are detected from font metadata (lines whose font size exceeds a ratio of the body-text median); OCR pages get no headings. Tesseract missing → page error `ocr_unavailable`. Heartbeat after each page.
2. **Chunking** — pure function: pages feed a linear text stream; split at section boundaries first, then paragraph/line boundaries; `CHUNK_MAX_CHARS` (default 2000) and `CHUNK_OVERLAP_CHARS` (default 200) bound sizes; page ranges and `section_path` derive from offsets. Deterministic for identical input and settings. Character-based (not token-based) keeps it dependency-free and adequate at ~500 tokens per chunk; tiktoken is an alternative if token-exact limits are ever needed.
3. **Embedding** — an `EmbeddingClient` protocol with an OpenAI implementation (`AsyncOpenAI`, model `EMBEDDING_MODEL`, default `text-embedding-3-small`); batches of `EMBEDDING_BATCH_SIZE` (64); missing key → `embedding_not_configured`; transient failures retried up to `EMBEDDING_MAX_RETRIES` with exponential backoff, then `embedding_provider_error`; a returned dimension that is not 1536 → `embedding_dimension_mismatch` (the dimension is a code constant tied to the migration, not a setting).
4. **Finish** — state per D4; `INGESTION_TIMEOUT_SECONDS` (soft task time limit, default 3600) guards runaway jobs with `ingestion_timeout`.

**Extension point:** the pipeline is a sequence of stages over a shared per-job context; the future entity/relationship extraction stage (3.4) inserts after chunking and before or alongside embedding, without reworking the job lifecycle. No extraction code ships in this change.

### D9: New settings and prerequisites

`UPLOAD_MAX_BYTES` (25 MiB), `UPLOAD_ALLOWED_EXTENSIONS` (`.pdf`), `UPLOAD_ALLOWED_CONTENT_TYPES` (`application/pdf`), `STORAGE_BACKEND`, `STORAGE_LOCAL_DIR`, `R2_*`, `CHUNK_MAX_CHARS`, `CHUNK_OVERLAP_CHARS`, `OCR_MIN_TEXT_CHARS`, `EMBEDDING_MODEL`, `EMBEDDING_BATCH_SIZE`, `EMBEDDING_MAX_RETRIES`, `INGESTION_STALE_SECONDS` (300), `INGESTION_TIMEOUT_SECONDS` (3600), `LOCAL_OWNER_ID`. The broker reuses `REDIS_URL`. All are added to `.env.example` with comments; R2 credentials are required only when `STORAGE_BACKEND=r2`. Tesseract is a system prerequisite (`brew install tesseract` / `apt-get install tesseract-ocr`), documented in the README; its absence degrades to the `ocr_unavailable` path rather than breaking ingestion.

### D10: Frontend — Documents route

- `frontend/app/documents/page.tsx` renders the app shell with a client `DocumentsView`: page header (title, description, primary "Upload PDF" action), upload control showing the backend-reported types/size limit, client-side pre-validation (no request sent for invalid files), upload feedback, and a status list (name, type, upload date, state badge as text + icon, stage and pages progress, failure details with error code/message and affected pages, retry with confirmation explaining that extracted data will be replaced).
- `lib/api/documents.ts` contains typed fetch helpers and zod schemas mirroring the backend response models (document summary, ingestion status, upload config, error shape) — the Python/TypeScript contract `docs/agent-context.md` asks for.
- A `useDocuments` hook polls every 2 seconds while any document is `queued`/`processing`, stops otherwise, and refreshes immediately after upload/retry. No new data-fetching library for a single polling need (React Query/SWR rejected for now).
- The shell's sidebar becomes links for existing routes (`/`, `/documents`) with active-route highlighting; items without routes remain inert labels until their pages exist. Header title follows the route.
- Follows `docs/ui-design.md` patterns: status badges distinguishable without color, confirmation dialog, loading/empty/error states, keyboard-accessible controls. Tests (vitest, node environment like the existing suite) cover the zod parsing, error mapping, and the polling hook's start/stop logic with fake timers.

### D11: Testing strategy

- **Backend unit tests** (no services): `TestClient` with dependency overrides for storage, principal/policy, and the enqueuer; pipeline and chunking tested against in-memory fakes (`ObjectStorage`, `EmbeddingClient`, PDF/OCR fake fixtures); small committed PDF fixtures (digital-text and image-only) keep tests hermetic.
- **Backend integration tests** (`tests/integration/`, opt-in via `RUN_INTEGRATION_TESTS=1`): run Alembic migrations against the compose PostgreSQL and exercise the real behaviors — pgvector inserts, unique constraints, single-active-job index, claim/heartbeat/stale rules, clean-slate retries. `make test-integration` orchestrates. OCR tests run when Tesseract is installed.
- **CI:** the backend job gains service containers (pgvector/pg16, Redis) and Tesseract so the integration suite runs on every change; the web job is unchanged.
- **Real provider:** never in tests — the OpenAI client is always faked; a real end-to-end run with `OPENAI_API_KEY` is part of final verification only.

## Risks / Trade-offs

- [Tesseract missing on a machine] → degradation is explicit (`ocr_unavailable` page errors, partially completed/failed states), README prerequisite, CI installs it.
- [OCR quality below text-layer quality] → every page records `extraction_method`, so downstream UI/retrieval can flag OCR-derived content.
- [Celery redelivery runs a task twice for one job] → atomic claim plus the stale-takeover rule; database constraints make duplicate rows impossible.
- [Embedding model/dimension coupling] → dimension is a code constant with a runtime mismatch check; changing the model later requires a migration plus reprocessing (deliberate, surfaced in Open Questions).
- [R2 backend unverifiable without credentials] → covered by the storage contract tests with a stubbed client; documented as needing a manual credential check.
- [Large PDFs occupy a worker for a long time] → upload size cap, per-page heartbeat, and a soft time limit; multiple workers can run in parallel.
- [No authentication yet] → owner column and owner-scoped queries from day one; 3.18 swaps the resolver/policy only.
- [Dependency licensing] → pdfplumber (MIT) and pypdfium2 (Apache-2.0) chosen over PyMuPDF (AGPL).

## Migration Plan

1. Add dependencies, settings, DB engine/session plumbing, and the Alembic baseline migration (`documents`, `ingestion_jobs`, `document_pages`, `chunks`).
2. Add storage backends, principal/policy, then the upload/status/retry API with unit tests.
3. Add the Celery app, task, and pipeline stages with unit tests; then the opt-in integration suite.
4. Add the frontend Documents route and shell navigation updates with tests.
5. Update `Makefile` (`migrate`, `worker`, `test-integration`, `dev` with worker), README (prerequisites, worker, new env vars), `.env.example`, and CI.
6. Verify end to end from a clean checkout: `make setup`, `make infra-up`, `make migrate`, `make dev`, upload via the UI, watch states progress, retry a forced failure.
7. Rollback: stop the worker, run the downgrade migration (drops the four tables), remove the new endpoints/routes; uploads live under `var/uploads` and can be deleted; no existing product data is modified.

## Open Questions

- ANN index type and parameters (HNSW vs IVFFlat) — decided with vector retrieval (3.7).
- Whether to expose "reprocess a completed document" and with which swap-on-success semantics — deferred until a product action needs it.
- Authentication provider and session model — 3.18.
- Production storage/deployment configuration for R2 — deferred until deployment work.
