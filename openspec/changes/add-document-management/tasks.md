# Tasks

## 1. Document list query (search, sort, filter)

- [x] 1.1 Generalize the document list cursor in `app/repositories/ingestion.py` to encode the active sort key (`sort`, `value`, `id`) and reject a cursor whose sort does not match the request with 422 `validation_error`; verify by paging through a multi-document list twice with a repeated request and confirming no duplicates or skipped documents
- [x] 1.2 Extend the list repository query with optional `search` (case-insensitive literal substring on filename, escaping `%`, `_`, `\`), `state` (filter against each document's latest ingestion attempt in SQL before pagination), and `sort` (`uploaded_desc` default, `uploaded_asc`, `filename_asc`, `filename_desc` with `id` tiebreak); verify against the running dev stack with documents in different states and filenames containing `%` and verify default behavior is unchanged
- [x] 1.3 Add `q` (trimmed, max 200 characters), `state` (known ingestion states only), and `sort` (supported values only) query parameters to `GET /api/v1/documents` in `app/api/v1/documents.py`, returning 422 `validation_error` for invalid values; verify with HTTP requests that search + filter + sort combine and that other owners' documents are never returned

## 2. Document detail, processing history, pages, and chunks

- [x] 2.1 Add repository reads for all ingestion attempts of a document (ordered by attempt), page and chunk counts, and cursor-paginated pages ordered by `page_number` and chunks ordered by `chunk_index`; verify by issuing requests against a document with multiple retry attempts and checking ordering, limits, and next cursors
- [x] 2.2 Add response schemas in `app/schemas.py` for document detail (`history` and `counts` added to the existing metadata), page items, page lists, chunk items (excluding embeddings, `embedding_model`, ingestion job IDs, and storage details), and chunk lists; verify the detail schema serializes without error for documents in completed, failed, and processing states
- [x] 2.3 Extend `GET /api/v1/documents/{id}` with history and counts, and add `GET /api/v1/documents/{id}/pages` and `GET /api/v1/documents/{id}/chunks` with limit/cursor validation and owner-scoped 404 handling; verify retried documents show every attempt, documents without pages or chunks return empty lists, and another owner's document returns 404

## 3. Safe document deletion

- [x] 3.1 Implement the owner-scoped delete repository operation: lock the document row and its latest ingestion job row, reject `queued`/`processing` with a conflict outcome, otherwise delete the document row and rely on cascade for jobs, pages, chunks, and embeddings; verify deleting deleted/other-owner/missing documents is 404, deleting a queued or processing document is 409 and unchanged, and deleting a completed/failed/partially completed document removes all rows and leaves other documents intact
- [x] 3.2 Add `DELETE /api/v1/documents/{id}` returning 204 after committing the database deletion, then best-effort `storage.delete` of the stored original; on storage failure log a structured `document_storage_cleanup_failed` event with document ID and storage key only and still return 204; verify with the storage backend pointed at an unwritable/failing location that the document still disappears from list and detail

## 4. Frontend API client and controllers

- [x] 4.1 Extend `frontend/lib/api/documents.ts` with query params for `fetchDocuments`, zod schemas for detail (history + counts), pages, page lists, chunks, and chunk lists, fetch helpers for pages/chunks, and a 204-aware `deleteDocument` helper; verify `npm run typecheck` and existing `npm run test` pass after updating any affected existing frontend tests/fixtures
- [x] 4.2 Extend `frontend/lib/documents-controller.ts` with search, sort, and state-filter state and setters that refresh the list, and add `frontend/lib/document-detail-controller.ts` plus `frontend/hooks/use-document-detail.ts` covering detail loading, polling only while queued/processing, page/chunk cursor pagination, and delete with busy/error state; verify with `npm run typecheck` and existing vitest tests

## 5. Frontend Documents list and detail UI

- [x] 5.1 Update `frontend/components/documents-view.tsx` with a labeled/debounced filename search input, state filter select, sort select, visible active query, preserved loading/empty/error states, filename links to `/documents/{id}`, and a confirmation notice when loading `/documents?deleted=1`; verify keyboard operation and `npm run lint`, `npm run typecheck`, `npm run test`, `npm run build`
- [x] 5.2 Add `frontend/app/documents/[id]/page.tsx` and a client detail view showing back link, filename, metadata grid, status badge and progress, failure details, processing history, and pages/chunks sections with provenance fields, text display, load-more pagination, and explicit empty explanations; verify loading, not-found, and error states, polling while active, and keyboard access
- [x] 5.3 Add the delete action and confirmation dialog to the detail view explaining that the original file, pages, chunks, embeddings, and processing history will be permanently removed, navigating to `/documents?deleted=1` on success and showing failure errors (including `ingestion_in_progress`) while keeping the document visible; verify cancel sends no request and keyboard operation works

## 6. Verification

- [x] 6.1 Run `make lint`, `make typecheck`, `npm run test`, and `npm run build`, and verify they pass; confirm no new pytest tests were added for this change as requested
- [x] 6.2 From `make dev`, manually verify the full flow: upload PDFs, search/sort/filter in Documents, open detail and inspect history/pages/chunks, attempt deleting an actively ingesting document and see the conflict error, delete a finished document and see it removed with the list confirmation, and request another owner's document detail/pages/chunks/delete and see 404

## Workflow follow-up

- Archive the change after implementation is verified.
