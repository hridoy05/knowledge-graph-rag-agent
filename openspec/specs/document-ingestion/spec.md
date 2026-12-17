# Document Ingestion Specification

## Purpose

Defines how PDF documents are uploaded, validated, stored, and processed into page text and embedded chunks that keep their source provenance, and how ingestion state, progress, errors, and retries are reported to users.

## Requirements

### Requirement: Upload file type validation
The system SHALL accept only PDF files for upload. A file counts as a PDF only when it has a `.pdf` extension and its content begins with the PDF file signature; anything else is rejected before anything is stored.

#### Scenario: PDF file is accepted
- **WHEN** an authorized user uploads a file named `report.pdf` whose content begins with the PDF file signature
- **THEN** the upload is accepted

#### Scenario: Unsupported extension is rejected
- **WHEN** a user uploads a file with an extension other than `.pdf`
- **THEN** the upload is rejected with an unsupported-file-type error and no document record or stored file is created

#### Scenario: Non-PDF content with a PDF extension is rejected
- **WHEN** a user uploads a file with a `.pdf` extension whose content does not begin with the PDF file signature
- **THEN** the upload is rejected with an unsupported-file-type error and no document record or stored file is created

### Requirement: Upload size limit
The system SHALL enforce a configurable maximum upload size. A file larger than the limit is rejected without being stored, with an error that states the limit.

#### Scenario: File within the limit is accepted
- **WHEN** a user uploads a PDF no larger than the configured maximum size
- **THEN** the upload passes size validation

#### Scenario: File over the limit is rejected
- **WHEN** a user uploads a PDF larger than the configured maximum size
- **THEN** the upload is rejected with a file-too-large error that states the maximum size, and no document record or stored file is created

#### Scenario: Upload limits are discoverable
- **WHEN** a client requests the current upload limits
- **THEN** it receives the allowed file types and the maximum size that the backend enforces

### Requirement: Upload authorization
The system SHALL check that the acting principal has permission to upload before accepting any file, and SHALL record that principal as the owner of the resulting document.

#### Scenario: Owner is recorded
- **WHEN** a principal with upload permission uploads a PDF
- **THEN** the created document record stores that principal as its owner

#### Scenario: Principal without upload permission is rejected
- **WHEN** a principal without upload permission submits a file
- **THEN** the upload is rejected with a forbidden error and no document record, stored file, or ingestion job is created

#### Scenario: Another owner's document status is not revealed
- **WHEN** a principal requests the ingestion status of a document owned by a different principal
- **THEN** the request returns a not-found response and no ingestion details are revealed

#### Scenario: Document list is limited to owned documents
- **WHEN** a principal requests their document list
- **THEN** only documents owned by that principal are returned

### Requirement: Original file and metadata storage
The system SHALL store the original uploaded file together with its metadata (filename, content type, size, checksum, owner, and upload time), so the document can be processed again later without a new upload.

#### Scenario: Original file is preserved
- **WHEN** an upload is accepted
- **THEN** the file is stored under a system-generated key, its metadata is retrievable, and the stored bytes are identical to the uploaded bytes

#### Scenario: Retry uses the stored original
- **WHEN** an ingestion is retried
- **THEN** processing reads the stored original file and no new upload is required

### Requirement: Asynchronous ingestion
The system SHALL process accepted uploads in the background. An accepted upload returns a queued ingestion state immediately, without waiting for processing to finish.

#### Scenario: Upload returns while queued
- **WHEN** an upload is accepted
- **THEN** the response returns the document identifier and the `queued` ingestion state without waiting for processing

#### Scenario: Work starts when a worker becomes available
- **WHEN** no ingestion worker is running when a document is uploaded
- **THEN** the upload is still accepted and processing begins once a worker becomes available

#### Scenario: Dispatch failure leaves nothing behind
- **WHEN** an accepted upload cannot be dispatched for processing
- **THEN** the upload fails with a retryable error and no document record or stored file remains

### Requirement: Ingestion states
The system SHALL track every ingestion with exactly one of five states: `queued` (accepted, waiting to start), `processing`, `completed` (all pages extracted and all chunks embedded), `partially_completed` (finished with usable chunks but some pages yielded no text), and `failed` (finished without usable output).

#### Scenario: Ingestion completes
- **WHEN** processing finishes with text extracted from every page and an embedding stored for every chunk
- **THEN** the ingestion state is `completed`

#### Scenario: Ingestion is partially completed
- **WHEN** processing finishes with usable chunks but one or more pages yield no text
- **THEN** the ingestion state is `partially_completed`

#### Scenario: Ingestion fails
- **WHEN** processing stops without producing usable output, such as an unreadable PDF, a document with no extractable text, or an embedding failure
- **THEN** the ingestion state is `failed` and no chunks from that attempt remain

### Requirement: Ingestion status reporting
The system SHALL expose each document's current ingestion status, including state, current stage, pages processed and total, chunk count, attempt number, ingestion version, timestamps, and any errors. Status is available from upload until processing finishes.

#### Scenario: Status is available by document identifier
- **WHEN** a user requests the ingestion status of a document they own
- **THEN** the response reports the document metadata and the current ingestion status

#### Scenario: Progress is reported during processing
- **WHEN** a document is being processed
- **THEN** its status reports the current stage and how many of its pages have been processed

#### Scenario: Page-level issues are reported
- **WHEN** an ingestion finishes as `partially_completed`
- **THEN** its status lists each page that yielded no text together with the reason

#### Scenario: Document list includes ingestion state
- **WHEN** a user requests their document list
- **THEN** each returned document shows its name, type, upload time, and current ingestion state

### Requirement: Text extraction from digital PDFs
The system SHALL extract text page by page from PDFs that have a digital text layer, and SHALL keep each page's text associated with its page number.

#### Scenario: Digital PDF is extracted by page
- **WHEN** a three-page PDF with a text layer is ingested
- **THEN** text is extracted for pages 1, 2, and 3, each recorded as coming from the text layer

#### Scenario: Unreadable PDF fails the ingestion
- **WHEN** a PDF is corrupt, encrypted, or cannot be opened
- **THEN** the ingestion fails with an error that identifies the file as unreadable

### Requirement: OCR fallback for scanned pages
The system SHALL send pages that have no usable text layer through OCR, and SHALL record the resulting text as OCR-derived.

#### Scenario: Scanned page is processed with OCR
- **WHEN** a page has no text layer and OCR is available
- **THEN** the page's text is obtained with OCR and recorded as OCR-derived

#### Scenario: Mixed document uses both paths
- **WHEN** a document contains pages with a text layer and pages without one
- **THEN** text-layer pages use the text layer, the other pages use OCR, and each page records which method was used

#### Scenario: OCR is unavailable
- **WHEN** a page needs OCR and no OCR engine is available
- **THEN** the page is recorded as failed with an error identifying OCR as the cause, and the ingestion ends as `partially_completed` if other pages produced text or `failed` if none did

#### Scenario: No text can be extracted
- **WHEN** processing finishes and no page yields text even after OCR
- **THEN** the ingestion fails with an error stating that no text could be extracted

### Requirement: Document structure preservation
The system SHALL preserve page numbers for all extracted content and section headings where they can be detected, and SHALL NOT invent headings where they cannot be detected.

#### Scenario: Headings are detected
- **WHEN** a page with a text layer contains detectable section headings
- **THEN** the content on that page is associated with those headings

#### Scenario: Headings are unavailable
- **WHEN** a page's text comes from OCR and has no detectable headings
- **THEN** the page's content is stored with its page number and no heading

### Requirement: Configurable chunking
The system SHALL split extracted content into chunks whose maximum size and overlap are configurable, with defaults that apply when no values are set.

#### Scenario: Chunk size limit is respected
- **WHEN** a document is chunked
- **THEN** no chunk is longer than the configured maximum size

#### Scenario: Overlap is applied
- **WHEN** a document is chunked with a non-zero overlap
- **THEN** consecutive chunks within the same section share the configured amount of content

#### Scenario: Setting changes apply to later ingestions
- **WHEN** the chunk size or overlap setting is changed
- **THEN** ingestions started afterwards use the new values and already stored chunks are unchanged

### Requirement: Chunk provenance
Every chunk SHALL carry metadata identifying its document ID, page number or page range, source filename, section heading when available, and the ingestion version that produced it.

#### Scenario: Chunk is traceable to its source
- **WHEN** a stored chunk is inspected
- **THEN** it records its document ID, page numbers, source filename, and ingestion version

#### Scenario: Chunk spanning pages records a range
- **WHEN** a chunk contains text from more than one page
- **THEN** it records the full page range it covers

#### Scenario: Ingestion version matches the job
- **WHEN** an ingestion finishes
- **THEN** every chunk it stored carries the ingestion version of that job

### Requirement: Chunk embedding storage
The system SHALL generate an embedding for every chunk using the configured embedding model and store it in the configured vector index so the chunk can be searched later.

#### Scenario: Every chunk is embedded
- **WHEN** an ingestion completes
- **THEN** every chunk stored for that document has an embedding in the vector index

#### Scenario: Embedding provider is not configured
- **WHEN** processing reaches embedding and no embedding provider is configured
- **THEN** the ingestion fails with an error naming the missing configuration

#### Scenario: Transient provider failure is retried
- **WHEN** the embedding provider fails transiently and then succeeds within the configured retry limit
- **THEN** the ingestion completes without user intervention

#### Scenario: Provider failure is not reported as success
- **WHEN** the embedding provider still fails after the configured retry limit
- **THEN** the ingestion fails with an error identifying the embedding provider as the cause

### Requirement: Actionable ingestion errors
The system SHALL report each failed or partially completed ingestion with a stable machine-readable error code, a human-readable message, and the affected page numbers where relevant.

#### Scenario: Failed ingestion reports an error
- **WHEN** an ingestion fails
- **THEN** its status includes an error code and a message that tells the user what went wrong

#### Scenario: Partial ingestion reports page issues
- **WHEN** an ingestion ends as `partially_completed`
- **THEN** its status lists each failed page with an error code and message

#### Scenario: Internal details are not exposed
- **WHEN** an ingestion fails because of an unexpected internal error
- **THEN** the reported error gives a stable code and a general message, without stack traces, secrets, or document text

### Requirement: Safe ingestion retry
The system SHALL allow a failed or interrupted ingestion to be retried from the stored original, and SHALL ensure that reprocessing a document never leaves duplicate or stale derived data.

#### Scenario: Failed ingestion is retried
- **WHEN** a user retries a document whose ingestion failed and the cause is resolved
- **THEN** a new ingestion attempt runs from the stored original and can reach `completed`

#### Scenario: Interrupted ingestion is retried
- **WHEN** a user retries a document whose ingestion is still queued or processing but has made no progress for longer than the configured staleness window
- **THEN** the stale attempt is marked as interrupted and a new attempt is queued

#### Scenario: Retry is rejected while an attempt is active
- **WHEN** a user retries a document whose ingestion is queued or processing and is making progress
- **THEN** the request is rejected with a conflict error and the active attempt is unaffected

#### Scenario: Retry does not create duplicates
- **WHEN** a `partially_completed` document is retried
- **THEN** only derived data from the latest attempt remains for that document

#### Scenario: Completed ingestion cannot be retried
- **WHEN** a user retries a document whose ingestion is `completed`
- **THEN** the request is rejected and the stored chunks are left unchanged

### Requirement: Ingestion execution logging
The system SHALL log structured events for each ingestion job, including job and document identifiers, stage transitions, durations, counts, and errors. Logs SHALL NOT include document text, secrets, or provider credentials.

#### Scenario: Job events are logged
- **WHEN** an ingestion job runs from queued to a finished state
- **THEN** structured events are logged for its start, each stage transition, and its finish with counts and durations

#### Scenario: Document content stays out of logs
- **WHEN** ingestion log events are inspected
- **THEN** they contain identifiers, counts, durations, and error codes but no document text or credentials

### Requirement: Document upload control
The frontend SHALL provide an upload control that states the supported file types and size limit, validates the selection before uploading, and shows the backend's reason when an upload is rejected.

#### Scenario: Supported types and size limit are shown
- **WHEN** a user opens the Documents page
- **THEN** the upload control shows the supported file types and the maximum size reported by the backend

#### Scenario: Invalid selection is stopped before upload
- **WHEN** a user selects a file that is not a supported type or exceeds the size limit
- **THEN** a validation message is shown and no upload request is sent

#### Scenario: Backend rejection is shown
- **WHEN** the backend rejects an upload, for example because it is too large
- **THEN** the page shows the backend's error message and the user can try again

### Requirement: Ingestion status list
The frontend SHALL list the user's documents with name, type, upload date, and ingestion state, show processing progress, and keep the list current while any ingestion is in progress.

#### Scenario: Ingestion progress is visible
- **WHEN** a document is queued or processing
- **THEN** its row shows the state as text, the current stage, and pages processed out of the total when available

#### Scenario: List refreshes during processing
- **WHEN** any listed document is queued or processing
- **THEN** the list refreshes periodically until every ingestion has finished

#### Scenario: Finished states are distinguishable
- **WHEN** documents are in different states
- **THEN** each state is readable as text and is not conveyed by color alone

### Requirement: Ingestion failure details and retry action
The frontend SHALL show the error code, message, and failed pages of a failed or partially completed ingestion, and offer a retry action that takes effect only after confirmation.

#### Scenario: Failure details are shown
- **WHEN** a document's ingestion is `failed` or `partially_completed`
- **THEN** the document shows its error code, message, and affected pages

#### Scenario: Retry requires confirmation
- **WHEN** a user chooses to retry a failed or partially completed document
- **THEN** the page asks for confirmation, explaining that the document's current extracted data will be replaced, before the request is sent

#### Scenario: Retry restarts processing
- **WHEN** a retry request is accepted
- **THEN** the document is shown as queued and then progresses through processing states

#### Scenario: Retry is not offered for active or completed ingestions
- **WHEN** a document is queued, processing, or completed
- **THEN** no retry action is offered for it

### Requirement: Documents page states
The frontend SHALL show clear loading, empty, and error states on the Documents page, and keep its controls usable by keyboard.

#### Scenario: Loading state
- **WHEN** document data is being loaded
- **THEN** the page shows a loading state instead of an empty or incomplete list

#### Scenario: Empty state
- **WHEN** the user has no documents
- **THEN** the page shows an empty state that points to the upload action

#### Scenario: Error state
- **WHEN** the backend cannot be reached or returns an error
- **THEN** the page shows an error state with a way to retry

#### Scenario: Keyboard access
- **WHEN** a user navigates the Documents page by keyboard
- **THEN** the upload control and every document action can be reached, focused, and activated
