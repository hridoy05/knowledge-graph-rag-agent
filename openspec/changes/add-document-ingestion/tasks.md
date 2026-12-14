# Tasks

## 1. Backend dependencies, settings, and database plumbing

- [ ] 1.1 Add backend dependencies (SQLAlchemy async, Alembic, Celery, pgvector, openai, pdfplumber, pypdfium2, pytesseract, boto3) to `pyproject.toml`, and verify `uv sync` resolves and `uv run pytest` still passes
- [ ] 1.2 Add the new settings (`UPLOAD_MAX_BYTES`, upload type lists, `STORAGE_BACKEND`/`STORAGE_LOCAL_DIR`/`R2_*`, chunk settings, `OCR_MIN_TEXT_CHARS`, `EMBEDDING_MODEL`/`EMBEDDING_BATCH_SIZE`/`EMBEDDING_MAX_RETRIES`, `INGESTION_STALE_SECONDS`, `INGESTION_TIMEOUT_SECONDS`, `LOCAL_OWNER_ID`) plus matching `.env.example` entries, and verify unit tests cover defaults and that selecting `STORAGE_BACKEND=r2` without R2 credentials fails fast naming the missing variable
- [ ] 1.3 Add `app/db.py` with the async engine, session factory, and a `get_session` dependency wired through `create_app`, and verify the app imports and the existing test suite passes with the dependency unused or overridden
- [ ] 1.4 Add the Alembic baseline migration creating `documents`, `ingestion_jobs`, `document_pages`, and `chunks` (state check constraint, `(document_id, page_number)` and `(document_id, chunk_index)` unique indexes, partial unique index for one active job per document, `vector(1536)` embedding column), and verify `make migrate` applies it and `alembic downgrade base` reverses it against the compose PostgreSQL

## 2. Object storage

- [ ] 2.1 Implement the async `ObjectStorage` protocol and the local-filesystem backend with system-generated keys under `STORAGE_LOCAL_DIR`, add the directory to `.gitignore`, and verify unit tests cover put/get/delete/exists with round-tripped bytes
- [ ] 2.2 Implement the R2 (S3-compatible) backend with boto3 calls wrapped for async, and verify unit tests with a stubbed S3 client cover put/get/delete and map client errors to actionable storage errors
- [ ] 2.3 Add the settings-driven backend factory, and verify tests confirm `local` is the default and `r2` is selected only with its settings present

## 3. Upload authorization

- [ ] 3.1 Add `Principal`, the local-owner resolver dependency reading `LOCAL_OWNER_ID`, and `UploadPolicy.can_upload` wired to 403 `upload_forbidden`, and verify tests cover the permitted path, the denied path with an overridden policy (rejection before any file or record is created), and owner attribution on the created document

## 4. Ingestion job lifecycle

- [ ] 4.1 Implement the job service: attempt creation, enqueue helper, atomic `queued → processing` claim with the stale-takeover rule, heartbeat updates, and finish transitions (completed, partially completed, failed with derived-row cleanup) against the job repository, and verify unit tests with stubbed repositories cover every transition including task redelivery while a job is fresh
- [ ] 4.2 Implement retry creation (mark stale jobs `failed` with `ingestion_interrupted`, create the next attempt, reject active jobs and completed documents), and verify unit tests cover retry of failed/partially completed/stale jobs and the conflict rejections

## 5. Upload and status API

- [ ] 5.1 Implement `POST /api/v1/documents` with permission check first, extension and PDF-signature validation, a size-capped multipart read, checksum computation, storage put, and document+job insert in one transaction, and verify unit tests cover 201 with `queued` state and the rejection paths (unsupported extension, non-PDF signature, oversized file, missing file) leaving no document record or stored file
- [ ] 5.2 Implement dispatch with compensating cleanup when the broker publish fails, and verify a stubbed failing enqueuer produces 503 `queue_unavailable` with no rows or stored files left behind
- [ ] 5.3 Implement `GET /api/v1/documents/upload-config` and `GET /api/v1/documents` (owner-scoped keyset pagination), and verify tests confirm the returned limits match settings and the list contains only the requesting principal's documents
- [ ] 5.4 Implement `GET /api/v1/documents/{id}` with ingestion status and `POST /api/v1/documents/{id}/ingestion/retry` using the job service, and verify tests cover status fields (state, stage, pages, chunks, attempt, version, errors), not-found for another owner's document, and retry outcomes

## 6. Pipeline stages

- [ ] 6.1 Implement page extraction with pdfplumber plus the OCR fallback (pypdfium2 rasterization and pytesseract) recording `extraction_method` per page, heartbeat per page, and `pdf_invalid`/`pdf_encrypted` errors, and verify unit tests with committed fixture PDFs (digital-text, image-only with a fake OCR engine, corrupt, encrypted) assert page text, methods, and error codes
- [ ] 6.2 Implement heading detection from font metadata with the body-text ratio rule, and verify unit tests assert headings are detected on text-layer pages and omitted on OCR pages without fabrication
- [ ] 6.3 Implement Tesseract-availability detection producing `ocr_unavailable` page errors, and verify unit tests simulate a missing OCR engine and assert the partially completed/failed outcomes
- [ ] 6.4 Implement the chunker as a pure function (section-boundary-first splitting, `CHUNK_MAX_CHARS`/`CHUNK_OVERLAP_CHARS`, page ranges, `section_path`), and verify unit tests cover size limits, overlap, page-range and heading metadata, and determinism for identical input
- [ ] 6.5 Implement the `EmbeddingClient` protocol and the OpenAI implementation with batching, retry/backoff, missing-config, and dimension-mismatch errors, and verify unit tests with a fake client cover success, transient-then-success, permanent failure, missing key, and wrong dimension

## 7. Pipeline orchestration and worker

- [ ] 7.1 Implement the pipeline orchestration service running stages in order with `pipeline_version`, the `parameters` snapshot, stage/progress/heartbeat updates, and finish transitions per the job service, and verify unit tests with fake stages and repositories cover the completed, partially completed, and failed paths including failed-attempt cleanup
- [ ] 7.2 Implement page and chunk persistence with provenance fields (document id, page range, source filename, section path, ingestion version, embedding model), and verify unit tests assert every stored chunk carries full provenance while the integration suite later confirms uniqueness constraints
- [ ] 7.3 Add structured ingestion event logging (start, stage transitions, finish with counts and durations, errors) through the existing JSON logger, and verify tests assert events carry identifiers, counts, durations, and error codes but no document text or credentials
- [ ] 7.4 Add the Celery application (Redis broker from settings) and the `process_ingestion_job` task with a soft time limit mapping to `ingestion_timeout`, and verify unit tests with a fake pipeline cover the claim-exit path and the timeout path

## 8. Frontend Documents page

- [ ] 8.1 Add zod schemas and typed fetch helpers for the documents API (documents, ingestion status, upload config, error shape) in `lib/api/documents.ts`, and verify vitest tests cover response parsing and error mapping for success, rejection, and malformed payloads
- [ ] 8.2 Add the `useDocuments` hook with polling that runs only while any document is queued or processing, and verify vitest tests with fake timers cover start/stop/refresh behavior
- [ ] 8.3 Add the Documents route with the page header, upload control showing backend-reported limits, client-side pre-validation, upload feedback, and backend rejection display, and verify tests cover the invalid-selection and rejection states and that `npm run build` succeeds
- [ ] 8.4 Add the document status list with state badges readable as text plus icon, stage and pages progress, failure details (code, message, affected pages), and the retry action behind a confirmation dialog explaining data replacement, and verify tests cover the retry confirmation flow and that retry is absent for queued, processing, and completed documents
- [ ] 8.5 Add loading, empty, and error states and update the app shell sidebar to link existing routes with active-route highlighting, and verify tests cover the error state and keyboard access to the upload control and document actions

## 9. Integration suite and CI

- [ ] 9.1 Add `tests/integration/` gated by `RUN_INTEGRATION_TESTS=1` covering migrations, pgvector round-trips, the unique chunk constraint, the single-active-job index, claim/heartbeat/stale behavior, and clean-slate retries against the compose services, and verify `make test-integration` passes with `make infra-up` running
- [ ] 9.2 Add a `make worker` target and start the worker from `make dev`, and verify `make help` lists the new targets and `make dev` brings up API, frontend, and worker
- [ ] 9.3 Update CI so the backend job gets PostgreSQL (pgvector) and Redis service containers, installs Tesseract, and runs the integration suite, and verify the workflow file parses and the same commands pass locally

## 10. Documentation and end-to-end verification

- [ ] 10.1 Update the README with the Tesseract prerequisite, migration and worker steps, and the new environment variables, and verify a contributor can follow it from a clean checkout to a working upload
- [ ] 10.2 From a clean checkout run `make setup`, `make infra-up`, `make migrate`, `make dev`, upload a digital PDF through the UI, and verify it reaches `completed` with embedded chunks, stage events in the logs without document content, and correct loading, empty, and error states in the UI
- [ ] 10.3 Upload an image-only PDF with Tesseract available and verify the OCR path and page methods, then run the worker with Tesseract unavailable and verify `ocr_unavailable` page errors with a partially completed or failed outcome
- [ ] 10.4 Force a processing failure (invalid embedding credentials), verify the failed state with its actionable error, then retry and verify success with only the latest attempt's derived data and no duplicates
- [ ] 10.5 Run `make lint`, `make typecheck`, `make test`, `make build`, and the opt-in integration suite, and verify every command exits successfully

## Workflow follow-up

- Review the change, then apply it.
- Archive the change after implementation is verified.
