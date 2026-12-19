# Document Management Specification

## Purpose

Lets users find, inspect, and safely delete the documents they are authorized to access, including their metadata, ingestion status and history, extracted pages, chunks, and errors.

## Requirements

### Requirement: Document search by filename
The system SHALL let an authorized user search their own documents by filename using a case-insensitive substring match. Search terms SHALL be treated literally, so wildcard characters in the term do not broaden the match. An empty or absent search term SHALL return all of the user's documents.

#### Scenario: Matching filenames are returned
- **WHEN** a user searches for `report` and owns `Quarterly-Report.pdf` and `notes.txt`
- **THEN** the result includes `Quarterly-Report.pdf` and excludes `notes.txt`

#### Scenario: Search is case-insensitive
- **WHEN** a user searches for `REPORT` and owns `report.pdf`
- **THEN** the document is returned

#### Scenario: Wildcard characters are literal
- **WHEN** a user searches for `%` and owns documents named `100%-complete.pdf` and `summary.pdf`
- **THEN** only `100%-complete.pdf` is returned

#### Scenario: Empty search returns everything
- **WHEN** a user clears the search term
- **THEN** the result includes all documents they own

#### Scenario: Search never crosses owners
- **WHEN** a user searches for text that appears in another principal's filename
- **THEN** the other principal's document is not returned

### Requirement: Document list sorting
The system SHALL let an authorized user sort their documents by upload date or filename, in ascending or descending order. The default order SHALL be newest upload first. Results SHALL be deterministically ordered when sort values tie.

#### Scenario: Newest first is the default
- **WHEN** a user lists documents without choosing a sort
- **THEN** documents are ordered by upload date with the most recent first

#### Scenario: Sort by filename
- **WHEN** a user sorts by filename ascending
- **THEN** documents are ordered by filename A to Z with ties broken deterministically

#### Scenario: Oldest first
- **WHEN** a user sorts by upload date ascending
- **THEN** the earliest uploaded document appears first

#### Scenario: Unsupported sort is rejected
- **WHEN** a client requests a sort option the system does not support
- **THEN** the request is rejected with a validation error and no results are returned

### Requirement: Document list filtering by ingestion state
The system SHALL let an authorized user filter their document list by ingestion state. A filter for one of the known states SHALL return only documents whose latest ingestion is in that state. An absent filter SHALL return documents in every state.

#### Scenario: Filter returns only the chosen state
- **WHEN** a user filters by `failed`
- **THEN** only documents whose latest ingestion is `failed` are returned

#### Scenario: Completed filter excludes active documents
- **WHEN** a user filters by `completed` and a document is still `processing`
- **THEN** the processing document is not returned

#### Scenario: Unknown state is rejected
- **WHEN** a client requests a filter value that is not a known ingestion state
- **THEN** the request is rejected with a validation error

### Requirement: Combined search, sort, filter, and pagination
The system SHALL apply search, sorting, and state filtering together, and SHALL paginate the combined result without duplicates or skipped documents across pages.

#### Scenario: Search, filter, and sort combine
- **WHEN** a user searches by filename, filters by `completed`, and sorts by filename ascending
- **THEN** every returned document matches the search and filter and the page is ordered by filename

#### Scenario: Pagination stays consistent with the query
- **WHEN** a user pages through a searched, filtered, and sorted result set using the returned cursor
- **THEN** no document is returned twice and no matching document is skipped

### Requirement: Document detail inspection
The system SHALL expose an owner-scoped document detail containing the document metadata, the current ingestion status, the ingestion attempt history, and the counts of extracted pages and chunks. A request for a document the principal does not own SHALL return not found without revealing whether the document exists.

#### Scenario: Detail shows metadata and status
- **WHEN** a user opens the detail of a document they own
- **THEN** the response contains filename, content type, size, checksum, upload and update times, the latest ingestion status, attempt history, and page and chunk counts

#### Scenario: Another owner's document is not revealed
- **WHEN** a user requests the detail of a document owned by a different principal
- **THEN** the response is not found and no metadata or ingestion details are revealed

#### Scenario: Deleted document is not found
- **WHEN** a user requests the detail of a document that has been deleted
- **THEN** the response is not found

### Requirement: Ingestion processing history
The system SHALL report every ingestion attempt for a document in attempt order, including its state, stage, attempt number, timestamps, page progress, chunk count, error code, error message, and page errors.

#### Scenario: Retried document shows all attempts
- **WHEN** a document's ingestion was retried after a failure and the latest attempt completed
- **THEN** the detail lists both attempts with their states, timestamps, and the earlier attempt's error

#### Scenario: History is ordered
- **WHEN** a document has multiple attempts
- **THEN** attempts are returned in a stable order with the latest attempt identifiable

#### Scenario: Active attempt is included
- **WHEN** a document's latest attempt is still queued or processing
- **THEN** the history includes that attempt with its current stage and progress

### Requirement: Extracted page inspection
The system SHALL expose an owner-scoped, paginated list of a document's extracted pages in page order, including page number, extracted text, extraction method, headings, and character count. A document with no extracted pages SHALL return an empty list.

#### Scenario: Pages are listed in order
- **WHEN** a user opens the pages of a completed document
- **THEN** the pages are returned in ascending page order with text, extraction method, and headings

#### Scenario: Document without pages returns empty
- **WHEN** a user opens the pages of a document whose ingestion has not produced pages
- **THEN** the response is an empty page list rather than an error

#### Scenario: Another owner's pages are not revealed
- **WHEN** a user requests pages for a document owned by a different principal
- **THEN** the response is not found

### Requirement: Chunk inspection with provenance
The system SHALL expose an owner-scoped, paginated list of a document's chunks in chunk order, including text, page range, section path, source filename, ingestion version, and chunk index. Chunk responses SHALL NOT include embeddings, storage keys, or other internal storage details.

#### Scenario: Chunks carry provenance
- **WHEN** a user opens the chunks of a completed document
- **THEN** each chunk reports its page range, section path, source filename, ingestion version, and index

#### Scenario: Internal fields are excluded
- **WHEN** a chunk is returned by the inspection endpoint
- **THEN** the response contains no embedding vector and no storage key

#### Scenario: Document without chunks returns empty
- **WHEN** a user opens the chunks of a document whose ingestion produced no chunks
- **THEN** the response is an empty chunk list rather than an error

### Requirement: Document deletion
The system SHALL let an authorized owner delete a document. Deletion SHALL remove the document record and all derived records stored for it (ingestion jobs, pages, chunks, and embeddings) so none remain, and SHALL attempt to delete the stored original file.

#### Scenario: Owner deletes a completed document
- **WHEN** the owner deletes a document whose ingestion is `completed`
- **THEN** the document and all of its ingestion jobs, pages, chunks, and embeddings are removed and the request reports success

#### Scenario: Failed and partially completed documents can be deleted
- **WHEN** the owner deletes a document whose latest ingestion is `failed` or `partially_completed`
- **THEN** the document and all of its remaining derived records are removed

#### Scenario: Deletion does not affect other documents
- **WHEN** a user deletes one of several documents they own
- **THEN** the other documents, their pages, chunks, and jobs are unchanged

#### Scenario: Another owner cannot delete
- **WHEN** a principal attempts to delete a document owned by a different principal
- **THEN** the request is not found and the document is unchanged

#### Scenario: Deleting a missing document is not found
- **WHEN** a user deletes a document that does not exist or was already deleted
- **THEN** the response is not found

### Requirement: Deletion while ingestion is active
The system SHALL reject deleting a document whose ingestion is queued or processing, so an active worker cannot write derived data for a removed document. The rejection SHALL leave the document, its derived data, and the active ingestion unchanged.

#### Scenario: Queued document cannot be deleted
- **WHEN** a user deletes a document whose ingestion is `queued`
- **THEN** the request is rejected with a conflict error and the document and its queued ingestion remain

#### Scenario: Processing document cannot be deleted
- **WHEN** a user deletes a document whose ingestion is `processing`
- **THEN** the request is rejected with a conflict error and processing is unaffected

#### Scenario: Deletion is available after ingestion finishes
- **WHEN** an active ingestion finishes and the document becomes `completed`, `partially_completed`, or `failed`
- **THEN** the owner can delete the document

### Requirement: Deletion survives storage cleanup failure
The system SHALL remove the document and its derived records even when the stored original file cannot be deleted, and SHALL record the storage cleanup failure so the orphaned file can be removed later. The deletion response SHALL still report success.

#### Scenario: Stored file cleanup fails
- **WHEN** the document record and derived data are removed but deleting the stored original file fails
- **THEN** the request reports success and the storage failure is recorded for later cleanup

#### Scenario: Storage failure does not block deletion
- **WHEN** the storage backend is unavailable during deletion
- **THEN** the document is still removed from the user's document list and detail views

### Requirement: Documents list search, sort, and filter controls
The frontend SHALL provide filename search, sort selection, and ingestion-state filtering on the Documents page, show the active query, and update the list when the controls change.

#### Scenario: Search updates the list
- **WHEN** a user enters a filename search term
- **THEN** the list shows only matching documents and the active search term is visible

#### Scenario: Clearing search restores the list
- **WHEN** a user clears the search term
- **THEN** the list returns to all documents for the current filter and sort

#### Scenario: Filter and sort are applied
- **WHEN** a user chooses an ingestion-state filter or a sort option
- **THEN** the list updates to match and the chosen filter and sort are visible

#### Scenario: Invalid or failed query is shown
- **WHEN** the backend rejects the query or cannot be reached
- **THEN** the page shows an error with a way to retry, and the previous results are not presented as current

#### Scenario: Controls are keyboard accessible
- **WHEN** a user navigates the Documents page by keyboard
- **THEN** the search input, filter, sort control, and document links can be reached, focused, and operated

### Requirement: Document list links to detail
The frontend SHALL link each listed document to its detail view. The detail view SHALL identify which document is open and provide a link back to the Documents list.

#### Scenario: Opening a document
- **WHEN** a user activates a document in the list
- **THEN** the document detail view opens for that document

#### Scenario: Detail view identifies the document and returns to the list
- **WHEN** a user is viewing a document detail
- **THEN** the view shows the document's filename and a link back to the Documents list

### Requirement: Document detail view
The frontend SHALL show a document's metadata, current ingestion state, progress, errors, processing history, and its extracted pages and chunks. The view SHALL refresh while the document's ingestion is queued or processing, and SHALL provide loading, not-found, and error states.

#### Scenario: Detail shows status and history
- **WHEN** a user opens a document detail
- **THEN** the page shows metadata, the current state and progress, any errors, and every ingestion attempt

#### Scenario: Detail refreshes while active
- **WHEN** the document's ingestion is queued or processing
- **THEN** the detail view refreshes until the ingestion finishes

#### Scenario: Pages and chunks are inspectable
- **WHEN** a completed document has pages and chunks
- **THEN** the user can inspect page text with page numbers and extraction methods, and chunk text with page ranges and section paths

#### Scenario: Empty derived data is explained
- **WHEN** a document has no pages or no chunks
- **THEN** the view explains that none were produced instead of showing an empty or broken panel

#### Scenario: Not found and error states
- **WHEN** the document does not exist or the detail request fails
- **THEN** the view shows a not-found or error state with a way to return to the document list

### Requirement: Delete action with confirmation
The frontend SHALL offer a destructive delete action on the document detail view, require confirmation that explains what will be permanently removed, and return the user to the document list after a successful deletion.

#### Scenario: Confirmation explains the impact
- **WHEN** a user chooses to delete a document
- **THEN** a confirmation states that the original file, extracted pages, chunks, embeddings, and processing history will be permanently removed before any request is sent

#### Scenario: Cancelling keeps the document
- **WHEN** a user cancels the delete confirmation
- **THEN** no delete request is sent and the document is unchanged

#### Scenario: Successful deletion returns to the list
- **WHEN** a delete request succeeds
- **THEN** the user is returned to the document list, the deleted document is no longer shown, and a confirmation is displayed

#### Scenario: Deletion failure is shown
- **WHEN** a delete request fails, including a conflict because ingestion is active
- **THEN** the page shows the error, the document remains visible, and the user can try again later

#### Scenario: Delete is keyboard accessible
- **WHEN** a user navigates the detail view by keyboard
- **THEN** the delete action and confirmation controls can be reached, focused, and operated
