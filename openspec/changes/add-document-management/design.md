# Design

## Context

Ingestion (3.1) is implemented: `documents`, `ingestion_jobs`, `document_pages`, and `chunks` tables; owner-scoped endpoints `POST /api/v1/documents`, `GET /api/v1/documents/upload-config`, `GET /api/v1/documents` (keyset-paginated newest-first), `GET /api/v1/documents/{id}` (metadata + latest ingestion status), and `POST /api/v1/documents/{id}/ingestion/retry`; and a Documents page with upload, polling status list, failure details, and confirmed retry. Authorization is a fixed local-owner principal (`app/auth.py`); all document reads use `get_document_for_owner` and return 404 for other owners. Object storage exposes async `put`, `get`, `delete`, `exists`; both backends treat a missing key as a no-op delete. Child tables cascade from `documents.id`.

Constraints: FastAPI owns the API boundary; the browser never sees storage keys or embeddings; provenance must stay inspectable; destructive actions require confirmation; no fabricated data; the graph store (Neo4j provenance) does not exist yet.

## Goals / Non-Goals

**Goals:**

- Owner-scoped search, sort, and state filtering on the document list that composes with keyset pagination.
- A document detail contract exposing metadata, latest ingestion status, full attempt history, pages, chunks (without embeddings), and counts.
- Deletion that is safe around active ingestion and leaves no derived rows or document record behind.
- A detail route and list controls that follow the existing client-controller/hook/zod pattern and the documented UI patterns.

**Non-Goals:**

- Schema changes or migrations — all tables and cascades already exist.
- Graph provenance cleanup (3.6) or citation deep links (3.11).
- Auth changes (3.18), metadata editing, document replacement, or reprocessing completed documents.
- New frontend dependencies (no data-fetching library; the existing polling controller pattern is extended).

## Decisions

### D1: List query parameters on `GET /api/v1/documents`

- New optional query parameters: `q` (filename search), `state` (one of the five ingestion states), `sort` (one of `uploaded_desc` default, `uploaded_asc`, `filename_asc`, `filename_desc`). `limit` keeps its 1–100 bound (default 20) and `cursor` stays opaque.
- `q`: trim whitespace; empty means absent; maximum 200 characters (longer → 422 `validation_error`). Matching is case-insensitive substring on `Document.filename` with `%`, `_`, and `\` escaped as literals (`ILIKE ... ESCAPE '\'`). Search never changes owner scoping.
- `state`: validated against the five known states (unknown → 422). Filtering joins each document to its latest attempt (highest `attempt` for the document) and compares `state`; documents always have at least one attempt (created with upload), but a document without jobs would be treated as `failed` for filtering to match the existing summary behavior.
- Sorting: `filename_asc|desc` order by `lower(filename)` then `id` (same direction); `uploaded_asc|desc` order by `created_at` then `id`. Deterministic tiebreak by `id`.
- Pagination cursor: generalize the existing encoded cursor payload from `{created_at, id}` to `{sort, value, id}` where `value` is the ISO timestamp or filename key for the active sort. A cursor whose `sort` does not match the request is rejected with 422 `validation_error`. This is an internal cursor format change; clients treat cursors as opaque and no persisted state depends on the old format.
- Repository: extend `list_documents_for_owner` with optional keyword-only `search`, `state`, and `sort` parameters defaulting to current behavior. The default call site is unchanged, so existing callers and test fakes that implement the old signature keep working; the endpoint only passes the new keywords when a non-default value is supplied. Latest-job enrichment stays as today (`_latest_jobs_for_documents`), but state filtering happens in SQL before pagination so page size and cursors stay correct.

### D2: Document detail, history, pages, and chunks endpoints

- `GET /api/v1/documents/{id}` response grows to: existing metadata fields, `ingestion` (latest status, unchanged), `history` (all attempts ordered by `attempt` ascending, each using the existing ingestion-status shape), and `counts: {pages, chunks}` for the document. Response additions are backward compatible; the frontend zod schema is extended.
- `GET /api/v1/documents/{id}/pages?limit=&cursor=` returns `{ items, next_cursor }` ordered by `page_number` ascending; each item has `page_number`, `text`, `extraction_method`, `headings`, `char_count`. Default limit 50, max 200; cursor is an opaque encoded `{after: page_number}`.
- `GET /api/v1/documents/{id}/chunks?limit=&cursor=` returns `{ items, next_cursor }` ordered by `chunk_index` ascending; each item has `id`, `chunk_index`, `text`, `page_start`, `page_end`, `section_path`, `source_filename`, `ingestion_version`, `char_count`. Embedding vectors, `embedding_model`, `ingestion_job_id`, and storage details are never returned.
- All three endpoints resolve the document through owner-scoped lookup first and answer 404 `not_found` for missing or other owners' documents. Pages and chunks reflect the stored rows for the latest completed/partial attempt (attempts replace derived rows on claim and on failure, so only the current set exists). Empty results are valid 200 responses with an empty list.
- Repository additions: `get_jobs_for_document(document_id)`, `count_document_derived(document_id)`, `list_pages_for_document(document_id, limit, after)`, `list_chunks_for_document(document_id, limit, after)`. New methods avoid changing existing method contracts.
- Response schemas live in `app/schemas.py` alongside the existing ingestion models; no changes to error envelope or status codes.

### D3: Deletion semantics and race avoidance

- `DELETE /api/v1/documents/{id}` returns `204 No Content` on success. Errors: 404 `not_found` for missing/other-owner documents; 409 `ingestion_in_progress` when the latest attempt is `queued` or `processing`.
- Transaction shape: begin a transaction, lock the owner's `documents` row with `SELECT ... FOR UPDATE`, lock the latest `ingestion_jobs` row with `SELECT ... FOR UPDATE`, re-check state, delete the `documents` row (cascades jobs, pages, chunks), commit. Because the worker's claim is an `UPDATE ingestion_jobs ... WHERE state = 'queued'`, the job row lock serializes deletion against claiming: if the worker claimed first, the delete sees `processing` and returns 409; if the delete holds the lock first, the claim either waits and then finds no row (exits cleanly) or the document's job is already gone.
- Storage cleanup happens after the database commit via `storage.delete(document.storage_key)`. The local and R2 backends treat a missing key as a no-op, so retries after partial failure are safe. If storage deletion raises `StorageError`, the request still returns 204, and a structured log event `document_storage_cleanup_failed` records the document ID and storage key (never file content) so the orphaned object can be cleaned up later. This favors the user-visible contract (no dangling database references or listed document) over guaranteed immediate byte removal.
- Because saved originals are deterministic keys (`documents/<id>/original.pdf`), nothing else references the deleted document's file.
- Extension point: deletion is structured as "lock and verify → remove derived data from each store → delete document row → best-effort storage cleanup". When the graph store lands (3.6), its provenance cleanup joins the derived-data step before the document row is removed; no graph calls are added now.

### D4: Frontend API client and state

- `frontend/lib/api/documents.ts`: add `stateFilterSchema`, `sortSchema`, extend `fetchDocuments` params (`q`, `state`, `sort`), add `documentDetailSchema` (extends document fields with `history` and `counts`), `documentPageSchema`, `pageListSchema`, `chunkSchema`, `chunkListSchema`, `fetchDocumentPages`, `fetchDocumentChunks`, and `deleteDocument` (204, no JSON body; a shared no-content request helper bypasses the JSON parse path while keeping `DocumentsApiError` mapping).
- `DocumentsController` gains query state (`search`, `sort`, `stateFilter`), setters that reset `nextCursor` and refresh, and `deleteDocument` is handled by the detail controller. Existing upload/retry/polling behavior is unchanged; polling still runs while any listed document is `queued`/`processing`.
- New `frontend/lib/document-detail-controller.ts` + `frontend/hooks/use-document-detail.ts` mirror the existing controller/hook pattern: load detail, load pages/chunks on demand with cursor pagination, poll every 2 s while the latest attempt is queued/processing and stop when finished, expose delete with busy/error state, and clean up timers on dispose.

### D5: Frontend Documents list and detail UI

- Documents page (`frontend/components/documents-view.tsx`): add a controls row with a labeled filename search input (debounced ~300 ms), a state filter `<select>` (all states plus "All states"), and a sort `<select>` (newest, oldest, filename A–Z, filename Z–A). Changing controls refreshes the list through the controller; loading and error states remain distinct and the active query is visible in the controls. Each document filename becomes a link to `/documents/{id}`. When the page loads with `?deleted=1`, show a confirmation notice that the document was deleted and dismiss/clear it from the URL.
- New route `frontend/app/documents/[id]/page.tsx`: server page component awaits the Next 15 `params` promise and renders `<AppShell><DocumentDetailView documentId={...} /></AppShell>`. The client view shows:
  - Back link to `/documents`, filename heading, metadata grid (type, size, checksum, uploaded, updated), state badge (text + icon), progress stage/pages while active, and failure details (code, message, page errors).
  - Processing history list in attempt order with state, attempt number, timestamps, pages, chunks, and errors.
  - Pages and chunks sections with counts, provenance fields, page extraction method/headings, text blocks with wrapping, cursor-based "Load more", and explicit empty explanations.
  - Delete action opening a confirmation dialog that states the original file, extracted pages, chunks, embeddings, and processing history will be permanently removed. On success, navigate to `/documents?deleted=1`; on error, show the code/message (including `ingestion_in_progress`) and leave the view in place.
  - Loading, not-found, and error states with retry/return actions; keyboard-accessible links, buttons, dialog controls (Escape/overlay cancel, focus on confirm), and status text that is not color-only.
- Follows `docs/ui-design.md`: page header, reusable status badge, detail panel sections, confirmation dialog, evidence-first provenance display, progressive disclosure for long page/chunk text.

### D6: Verification approach for this change

- Per request, no new backend pytest tests are part of this change. Verification is: `make lint`, `make typecheck`; existing backend tests only if run separately; backend API checks against the running dev stack (search, sort, filter, detail/history, pages/chunks, delete including active-ingestion 409 and other-owner 404); frontend `npm run lint`, `npm run typecheck`, `npm run test`, `npm run build`; and manual browser checks of the Documents controls, detail route, polling, empty/not-found/error states, and delete confirmation.
- Any existing backend test fakes that break due to changed repository usage are adjusted so the existing suite can still run later, without adding new pytest coverage.

## Risks / Trade-offs

- [Raw multi-query list with filtering by latest job is more complex SQL] → filter on a subquery selecting the latest attempt per document; keep pagination in SQL so cursors stay correct; test manually with mixed attempts and states.
- [Case-insensitive filename sort depends on collation] → order by `lower(filename)` plus `id` tiebreak; cursor comparison uses the same key.
- [Delete race with worker claim] → row locks on document and latest job plus state re-check inside the delete transaction; worker's claim already tolerates a missing row.
- [Storage delete fails after DB commit leaves orphan object] → request succeeds, structured `document_storage_cleanup_failed` log records key for cleanup; deterministic key allows idempotent retry.
- [Large page text and chunk lists] → cursor pagination with bounded limits; detail returns counts and history but not full text; UI loads pages/chunks incrementally.
- [Junk / deleted document detail link] → detail view shows a clear not-found state with a link back to the list.
- [Cursor format change] → cursors are only returned at runtime and are opaque; mismatched sort values are rejected with 422 rather than silently mis-paging.
- [No new automated backend coverage] → accepted per request; verification is manual/API-driven and lint/typecheck/build remain enforced.

## Migration Plan

No database migration. Rollback is removing the new endpoints/query parameters, detail route, and controller/UI additions; existing tables and ingestion behavior are untouched.
