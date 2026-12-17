# Proposal

## Why

Users have no way to get source documents into the platform. The repository has a backend skeleton, a frontend shell, and local services, but nothing accepts a PDF or turns one into data that retrieval and the agent can use. Document ingestion is the first step of Journey A ("Ingest and Explore Knowledge") and every later capability (vector retrieval, extraction, the knowledge graph, citations) depends on it.

The expected outcome is that a user can upload a PDF and watch it become page-accurate, provenance-tagged chunks with embeddings in pgvector, or see exactly which stage failed and why, and retry it safely without creating duplicate data.

## What Changes

- Add a document upload API that accepts PDF files, validates file type, size, and upload permission, stores the original file and its metadata, and returns a queued ingestion job instead of blocking on processing.
- Add a background ingestion pipeline that extracts text from digital PDFs with an OCR fallback for scanned pages, preserves page numbers and section headings where available, splits content into configurable chunks, attaches provenance metadata (document ID, page numbers, source, ingestion version) to each chunk, generates embeddings, and stores them in pgvector.
- Track ingestion states (queued, processing, completed, partially completed, failed) with stage and progress information, and expose actionable errors for failed or partially completed ingestions.
- Allow failed or interrupted ingestion jobs to be retried safely, so that reprocessing a document never creates duplicate derived data.
- Add a Documents page to the frontend with an upload control (showing supported file types and the size limit), an ingestion status list with progress and failure details, and a retry action.
- Introduce the backend infrastructure this needs: SQLAlchemy models with Alembic migrations, a Celery worker using Redis as its broker, an object storage abstraction (local filesystem by default, Cloudflare R2 optional), and configuration for upload limits, chunking, and the embedding model.
- Record an owner on every document using a local-owner placeholder, since authentication is not built yet.

Out of scope for this change:

- Entity and relationship extraction and Neo4j writes. These arrive with the Ontology, Extraction, Resolution, and Knowledge Graph changes; the pipeline defines where that stage will be added.
- Document management beyond ingestion status (search, sort, filter, document detail view with chunks, delete). That is Document Management (3.2).
- Authentication. Ownership is stored and enforced per principal, but the principal is a fixed local user until the Authentication and Authorization change (3.18) replaces it.
- Vector retrieval and the approximate nearest-neighbour index over the embeddings (3.7), and the Observability UI.

## Capabilities

### New Capabilities

- `document-ingestion`: How PDF documents are uploaded, validated, stored, and processed into page text and chunk embeddings with provenance, and how ingestion state, progress, errors, and retries are reported to users, including the Documents upload and status view.

### Modified Capabilities

None. `platform-foundation` requirements are unchanged; this change adds settings, developer commands, and CI setup that its existing requirements already cover.

## Impact

- **New code:** backend package `app/` (data models and migrations, object storage, principal and upload authorization, `/api/v1/documents` endpoints, ingestion pipeline, Celery worker), `frontend/` (Documents route, upload and status components, API client), and tests for both.
- **API:** New versioned endpoints under `/api/v1/documents` for upload, upload limits, the document status list, document status detail, and ingestion retry. Existing error response shape and health endpoints are unchanged.
- **Dependencies (backend):** SQLAlchemy (async), Alembic, Celery, pgvector, the OpenAI SDK, PDF text extraction and rendering libraries, Tesseract bindings, and an S3-compatible client for R2. **Dependencies (frontend):** zod for response validation.
- **System dependency:** The Tesseract OCR binary must be installed for OCR of scanned pages; without it, pages that need OCR are reported with an actionable error.
- **Configuration:** New environment variables for upload limits, storage backend and paths, chunk size and overlap, embedding model, and ingestion timeouts. Example values are added to `.env.example`.
- **Data:** New PostgreSQL tables for documents, ingestion jobs, page text, and chunks, with a pgvector embedding column. Redis becomes a required service for dispatching ingestion jobs. Original files are stored on local disk by default.
- **Developer workflow:** `make dev` starts an ingestion worker alongside the API and frontend. CI installs Tesseract and runs an opt-in integration suite against PostgreSQL and Redis service containers.
- **External services:** OpenAI API for embeddings (requires `OPENAI_API_KEY`); Cloudflare R2 only when selected.
- **Follow-on work:** Ontology-backed extraction and graph construction (3.3 to 3.6), Document Management (3.2), vector retrieval and its index (3.7), authentication (3.18), and the Observability views (3.17).
