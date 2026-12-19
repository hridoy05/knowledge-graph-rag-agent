# Proposal

## Why

Users can upload PDFs and watch ingestion progress, but once documents are in the system there is no way to find a specific document, inspect what was extracted from it, understand its processing history, or remove it. The Documents page shows a fixed latest-first list with status only, and the API offers no search, sorting, filtering, page/chunk inspection, or deletion.

Document Management (3.2) is the first capability that makes stored documents usable as a library rather than a transient upload queue. Users need to find documents they are authorized to access, inspect their metadata, extraction results, chunk provenance, processing history, and errors, and delete documents with predictable cleanup of all derived data. Later capabilities (graph exploration, citations, retrieval) will link users to document detail views, so this change also establishes that surface.

## What Changes

- Extend the owner-scoped document list API with filename search, sorting (upload date, filename), and ingestion-state filtering, with pagination preserved.
- Add a document detail API that returns metadata, the current ingestion status, the full processing history of ingestion attempts, and counts of extracted pages and chunks.
- Add read endpoints for a document's extracted pages (text, extraction method, headings) and chunks (text, page range, section path, source filename, ingestion version) so provenance is inspectable without exposing embeddings or storage details.
- Add document deletion: delete the stored original file and all derived data (pages, chunks, embeddings, ingestion jobs) with explicit behavior for active ingestions and storage failures, leaving no dangling references.
- Update the Documents page with search, sorting, and ingestion-state filters, and link each document to a detail route.
- Add the document detail view showing metadata, ingestion state and progress, errors, processing history, extracted pages/chunks, and a confirmed delete action.
- Keep every added endpoint and UI action owner-scoped, matching the existing authorization model.

Out of scope for this change:

- Entity/relationship extraction and graph provenance cleanup. The graph (3.6) does not exist yet; deletion is designed with an extension point so graph-derived references can be removed when that capability arrives.
- Re-uploading, replacing, or editing document metadata.
- Reprocessing completed documents (still deferred).
- Authentication changes (3.18) and the real authorization policy.
- Automated backend pytest tests for this change are deferred per request; verification uses existing checks (lint, typecheck, frontend tests/build) and manual API/UI checks.

## Capabilities

### New Capabilities

- `document-management`: How users find, inspect, and delete their documents: owner-scoped search, sorting, and state filtering; document detail with metadata, ingestion status, processing history, extracted pages, chunks, and errors; deletion behavior and cleanup of original files and derived data; and the matching Documents list and detail UI.

### Modified Capabilities

None. The existing `document-ingestion` requirements continue to hold; search, sorting, filtering, detail inspection, and deletion are additive behavior owned by the new `document-management` capability.

## Impact

- **Backend code:** `app/api/v1/documents.py` (list query parameters, detail, pages, chunks, delete endpoints), `app/repositories/ingestion.py` (search/sort/filter queries, attempt history, page/chunk reads, delete), `app/schemas.py` (detail, history, page, chunk, list query models), `app/storage/` (delete behavior on missing keys).
- **API:** Additive changes under `/api/v1/documents`: query parameters on the list endpoint; `GET /api/v1/documents/{id}` extended with history and counts; new `GET /api/v1/documents/{id}/pages`, `GET /api/v1/documents/{id}/chunks`, and `DELETE /api/v1/documents/{id}`. Existing error response shape and status codes for upload, status, and retry are unchanged. New error case: `409 ingestion_in_progress` for deleting an actively ingesting document.
- **Frontend code:** `frontend/app/documents/page.tsx`, new `frontend/app/documents/[id]/page.tsx`, `frontend/components/documents-view.tsx`, new detail component, `frontend/lib/api/documents.ts`, `frontend/lib/documents-controller.ts`, `frontend/hooks/use-documents.ts`.
- **Dependencies:** None new; reuses the existing zod client schemas and server-side SQLAlchemy queries.
- **Data:** No new tables or migrations. Uses existing `documents`, `ingestion_jobs`, `document_pages`, and `chunks` tables and their cascade constraints; deletion relies on cascade behavior and object storage delete.
- **External services:** Object storage delete for the stored original (local filesystem by default, R2 when configured).
- **Follow-on work:** Graph-derived provenance cleanup on delete (3.6), citation links to the document detail view (3.11), and authentication-backed authorization (3.18).
