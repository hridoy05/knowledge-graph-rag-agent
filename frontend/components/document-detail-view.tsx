"use client";

import {
  ArrowLeft,
  Clock3,
  FileText,
  Loader2,
  RefreshCw,
  Trash2,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { StateBadge } from "@/components/documents-view";
import { useDocumentDetail } from "@/hooks/use-document-detail";
import type { IngestionStatus } from "@/lib/api/documents";
import type { DocumentDetailControllerOptions } from "@/lib/document-detail-controller";
import { formatBytes } from "@/lib/documents-validation";

const ACTIVE_STATES = new Set(["queued", "processing"]);

const STAGE_LABELS: Record<string, string> = {
  extracting: "Extracting",
  chunking: "Chunking",
  embedding: "Embedding",
};

function formatTimestamp(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }
  return `${date.toISOString().slice(0, 16).replace("T", " ")} UTC`;
}

function stageLabel(stage: string | null): string | null {
  if (stage === null) {
    return null;
  }
  return STAGE_LABELS[stage] ?? stage;
}

function BackLink() {
  return (
    <Link
      href="/documents"
      className="inline-flex items-center gap-1.5 rounded-sm text-sm text-muted-foreground underline-offset-4 hover:text-foreground hover:underline focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
    >
      <ArrowLeft className="h-4 w-4" aria-hidden />
      Back to documents
    </Link>
  );
}

function FailureDetails({ ingestion }: { ingestion: IngestionStatus }) {
  const hasError = Boolean(ingestion.error_code || ingestion.error_message);
  if (!hasError && ingestion.page_errors.length === 0) {
    return null;
  }
  return (
    <div className="space-y-1.5 rounded-md border border-destructive/40 bg-destructive/5 p-3 text-sm">
      {hasError ? (
        <p>
          <span className="font-medium">
            {ingestion.error_code ?? "ingestion_error"}
          </span>
          {ingestion.error_message ? `: ${ingestion.error_message}` : null}
        </p>
      ) : null}
      {ingestion.page_errors.length > 0 ? (
        <ul className="space-y-1 text-muted-foreground">
          {ingestion.page_errors.map((pageError) => (
            <li key={`${pageError.page}-${pageError.code}-${pageError.message}`}>
              Page {pageError.page} ({pageError.code}): {pageError.message}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

function DetailRow({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="space-y-0.5">
      <dt className="text-xs uppercase tracking-wide text-muted-foreground">
        {label}
      </dt>
      <dd className="break-words text-sm">{value}</dd>
    </div>
  );
}

export function DocumentDetailView({
  documentId,
  controllerOptions,
}: {
  documentId: string;
  controllerOptions?: Omit<DocumentDetailControllerOptions, "documentId">;
}) {
  const router = useRouter();
  const {
    document,
    loading,
    loadError,
    pages,
    pagesNextCursor,
    pagesLoading,
    pagesError,
    chunks,
    chunksNextCursor,
    chunksLoading,
    chunksError,
    deleting,
    deleteError,
    refresh,
    loadMorePages,
    reloadPages,
    loadMoreChunks,
    reloadChunks,
    deleteDocument,
  } = useDocumentDetail({ documentId, ...controllerOptions });
  const [confirmOpen, setConfirmOpen] = useState(false);

  async function handleConfirmDelete(): Promise<void> {
    const deleted = await deleteDocument();
    if (deleted) {
      setConfirmOpen(false);
      router.push("/documents?deleted=1");
    }
  }

  if (loading && document === null) {
    return (
      <div className="mx-auto max-w-4xl space-y-4">
        <BackLink />
        <div role="status" className="space-y-2">
          <p className="text-sm text-muted-foreground">Loading document…</p>
          <div className="h-24 animate-pulse rounded-md bg-muted" />
          <div className="h-16 animate-pulse rounded-md bg-muted" />
        </div>
      </div>
    );
  }

  if (document === null) {
    const notFound = loadError?.code === "not_found";
    return (
      <div className="mx-auto max-w-4xl space-y-4">
        <BackLink />
        {notFound ? (
          <div className="space-y-2 rounded-md border border-dashed p-6">
            <h1 className="text-lg font-semibold">Document not found</h1>
            <p className="text-sm text-muted-foreground">
              This document does not exist, was deleted, or is not available to
              your account.
            </p>
          </div>
        ) : (
          <div
            role="alert"
            className="space-y-3 rounded-md border border-destructive/40 p-4"
          >
            <div className="space-y-1">
              <h1 className="text-sm font-medium">
                Document could not be loaded
              </h1>
              {loadError !== null ? (
                <p className="text-sm text-muted-foreground">
                  <span className="font-medium">{loadError.code}</span>:{" "}
                  {loadError.message}
                </p>
              ) : null}
            </div>
            <Button
              type="button"
              variant="outline"
              onClick={() => {
                void refresh();
              }}
            >
              <RefreshCw className="mr-2 h-4 w-4" aria-hidden />
              Try again
            </Button>
          </div>
        )}
      </div>
    );
  }

  const ingestion = document.ingestion;
  const isActive = ACTIVE_STATES.has(ingestion.state);
  const stage = stageLabel(ingestion.stage);
  const showFailure =
    ingestion.state === "failed" || ingestion.state === "partially_completed";

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <BackLink />

      {loadError !== null ? (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-destructive/40 p-3 text-sm"
        >
          <p>
            <span className="font-medium">{loadError.code}</span>:{" "}
            {loadError.message}
          </p>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => {
              void refresh();
            }}
          >
            Try again
          </Button>
        </div>
      ) : null}

      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex min-w-0 items-start gap-3">
          <FileText className="mt-1 h-5 w-5 shrink-0" aria-hidden />
          <div className="min-w-0 space-y-2">
            <h1 className="break-all text-2xl font-semibold tracking-tight">
              {document.filename}
            </h1>
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <StateBadge state={ingestion.state} />
              <span className="text-muted-foreground">
                Attempt {ingestion.attempt}
              </span>
            </div>
          </div>
        </div>
        <Button
          type="button"
          variant="destructive"
          onClick={() => setConfirmOpen(true)}
          disabled={deleting}
        >
          <Trash2 className="mr-2 h-4 w-4" aria-hidden />
          Delete document
        </Button>
      </div>

      {isActive ? (
        <div className="space-y-1 rounded-md border bg-card p-3 text-sm">
          {ingestion.state === "queued" ? (
            <p className="flex items-center gap-2 text-muted-foreground">
              <Clock3 className="h-4 w-4" aria-hidden />
              Waiting for a worker to start.
            </p>
          ) : null}
          {ingestion.state === "processing" ? (
            <p className="flex items-center gap-2 text-muted-foreground">
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
              Processing
              {stage !== null ? ` · Stage: ${stage}` : ""}
            </p>
          ) : null}
          {ingestion.pages_total !== null ? (
            <p>
              Pages {ingestion.pages_processed} / {ingestion.pages_total}
            </p>
          ) : null}
          {ingestion.chunks_created > 0 ? (
            <p>Chunks created: {ingestion.chunks_created}</p>
          ) : null}
          <p className="text-xs text-muted-foreground">
            This view refreshes automatically while ingestion is active.
          </p>
        </div>
      ) : null}

      {showFailure ? <FailureDetails ingestion={ingestion} /> : null}

      <section
        aria-labelledby="metadata-heading"
        className="space-y-3 rounded-lg border bg-card p-5 text-card-foreground"
      >
        <h2 id="metadata-heading" className="text-sm font-medium">
          Metadata
        </h2>
        <dl className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <DetailRow label="Content type" value={document.content_type} />
          <DetailRow label="Size" value={formatBytes(document.size_bytes)} />
          <DetailRow
            label="Checksum (SHA-256)"
            value={
              <span className="break-all font-mono text-xs">
                {document.checksum_sha256}
              </span>
            }
          />
          <DetailRow
            label="Uploaded"
            value={formatTimestamp(document.created_at)}
          />
          <DetailRow
            label="Updated"
            value={formatTimestamp(document.updated_at)}
          />
          <DetailRow
            label="Derived data"
            value={`${document.counts.pages} pages · ${document.counts.chunks} chunks`}
          />
        </dl>
      </section>

      <section
        aria-labelledby="history-heading"
        className="space-y-3 rounded-lg border bg-card p-5 text-card-foreground"
      >
        <div className="space-y-1">
          <h2 id="history-heading" className="text-sm font-medium">
            Processing history
          </h2>
          <p className="text-sm text-muted-foreground">
            Every ingestion attempt for this document, in attempt order.
          </p>
        </div>
        {document.history.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            No ingestion attempts have been recorded for this document.
          </p>
        ) : (
          <ol className="space-y-3">
            {document.history.map((attempt) => (
              <li
                key={`${attempt.attempt}-${attempt.created_at}`}
                className="space-y-2 rounded-md border p-3 text-sm"
              >
                <div className="flex flex-wrap items-center gap-2">
                  <StateBadge state={attempt.state} />
                  <span className="font-medium">Attempt {attempt.attempt}</span>
                  {attempt.attempt === ingestion.attempt ? (
                    <span className="rounded-full border px-2 py-0.5 text-xs text-muted-foreground">
                      Latest attempt
                    </span>
                  ) : null}
                  <span className="text-xs text-muted-foreground">
                    pipeline {attempt.pipeline_version}
                  </span>
                </div>
                <dl className="grid gap-2 text-xs sm:grid-cols-2 lg:grid-cols-4">
                  <DetailRow
                    label="Created"
                    value={formatTimestamp(attempt.created_at)}
                  />
                  <DetailRow
                    label="Started"
                    value={
                      attempt.started_at !== null
                        ? formatTimestamp(attempt.started_at)
                        : "Not started"
                    }
                  />
                  <DetailRow
                    label="Finished"
                    value={
                      attempt.finished_at !== null
                        ? formatTimestamp(attempt.finished_at)
                        : "Not finished"
                    }
                  />
                  <DetailRow
                    label="Updated"
                    value={formatTimestamp(attempt.updated_at)}
                  />
                  <DetailRow
                    label="Pages"
                    value={
                      attempt.pages_total !== null
                        ? `${attempt.pages_processed} / ${attempt.pages_total}`
                        : `${attempt.pages_processed}`
                    }
                  />
                  <DetailRow
                    label="Chunks created"
                    value={String(attempt.chunks_created)}
                  />
                  {attempt.stage !== null ? (
                    <DetailRow
                      label="Stage"
                      value={stageLabel(attempt.stage) ?? attempt.stage}
                    />
                  ) : null}
                </dl>
                {attempt.error_code || attempt.error_message ? (
                  <p className="rounded-md border border-destructive/40 bg-destructive/5 p-2 text-xs">
                    <span className="font-medium">
                      {attempt.error_code ?? "ingestion_error"}
                    </span>
                    {attempt.error_message
                      ? `: ${attempt.error_message}`
                      : null}
                  </p>
                ) : null}
                {attempt.page_errors.length > 0 ? (
                  <ul className="space-y-1 text-xs text-muted-foreground">
                    {attempt.page_errors.map((pageError) => (
                      <li
                        key={`${attempt.attempt}-${pageError.page}-${pageError.code}`}
                      >
                        Page {pageError.page} ({pageError.code}):{" "}
                        {pageError.message}
                      </li>
                    ))}
                  </ul>
                ) : null}
              </li>
            ))}
          </ol>
        )}
      </section>

      <section
        aria-labelledby="pages-heading"
        className="space-y-3 rounded-lg border bg-card p-5 text-card-foreground"
      >
        <div className="space-y-1">
          <h2 id="pages-heading" className="text-sm font-medium">
            Extracted pages ({document.counts.pages})
          </h2>
          <p className="text-sm text-muted-foreground">
            Extracted text, extraction method, and detected headings.
          </p>
        </div>
        {pagesError !== null ? (
          <div
            role="alert"
            className="space-y-2 rounded-md border border-destructive/40 p-3 text-sm"
          >
            <p>
              <span className="font-medium">{pagesError.code}</span>:{" "}
              {pagesError.message}
            </p>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => {
                if (pagesNextCursor === null) {
                  void reloadPages();
                } else {
                  void loadMorePages();
                }
              }}
            >
              Try again
            </Button>
          </div>
        ) : null}
        {pagesLoading && pages.length === 0 ? (
          <p role="status" className="text-sm text-muted-foreground">
            Loading pages…
          </p>
        ) : pages.length === 0 && pagesError === null ? (
          <p className="text-sm text-muted-foreground">
            No extracted pages were produced for this document yet.
          </p>
        ) : pages.length > 0 ? (
          <ul className="space-y-3">
            {pages.map((page) => (
              <li
                key={page.page_number}
                className="space-y-2 rounded-md border p-3 text-sm"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="font-medium">Page {page.page_number}</h3>
                  <span className="text-xs text-muted-foreground">
                    Method: {page.extraction_method} · {page.char_count}{" "}
                    characters
                  </span>
                </div>
                {page.headings.length > 0 ? (
                  <p className="text-xs text-muted-foreground">
                    Headings: {page.headings.join(" · ")}
                  </p>
                ) : null}
                <p className="whitespace-pre-wrap break-words">
                  {page.text || "No text was extracted for this page."}
                </p>
              </li>
            ))}
          </ul>
        ) : null}
        {pagesNextCursor !== null ? (
          <Button
            type="button"
            variant="outline"
            onClick={() => {
              void loadMorePages();
            }}
            disabled={pagesLoading}
          >
            {pagesLoading ? "Loading pages…" : "Load more pages"}
          </Button>
        ) : null}
      </section>

      <section
        aria-labelledby="chunks-heading"
        className="space-y-3 rounded-lg border bg-card p-5 text-card-foreground"
      >
        <div className="space-y-1">
          <h2 id="chunks-heading" className="text-sm font-medium">
            Chunks ({document.counts.chunks})
          </h2>
          <p className="text-sm text-muted-foreground">
            Chunk text with page range, section path, and ingestion provenance.
          </p>
        </div>
        {chunksError !== null ? (
          <div
            role="alert"
            className="space-y-2 rounded-md border border-destructive/40 p-3 text-sm"
          >
            <p>
              <span className="font-medium">{chunksError.code}</span>:{" "}
              {chunksError.message}
            </p>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => {
                if (chunksNextCursor === null) {
                  void reloadChunks();
                } else {
                  void loadMoreChunks();
                }
              }}
            >
              Try again
            </Button>
          </div>
        ) : null}
        {chunksLoading && chunks.length === 0 ? (
          <p role="status" className="text-sm text-muted-foreground">
            Loading chunks…
          </p>
        ) : chunks.length === 0 && chunksError === null ? (
          <p className="text-sm text-muted-foreground">
            No chunks were produced for this document yet.
          </p>
        ) : chunks.length > 0 ? (
          <ul className="space-y-3">
            {chunks.map((chunk) => {
              const pageRange =
                chunk.page_start === chunk.page_end
                  ? `Page ${chunk.page_start}`
                  : `Pages ${chunk.page_start}–${chunk.page_end}`;
              return (
                <li
                  key={chunk.id}
                  className="space-y-2 rounded-md border p-3 text-sm"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h3 className="font-medium">Chunk {chunk.chunk_index}</h3>
                    <span className="text-xs text-muted-foreground">
                      {chunk.char_count} characters
                    </span>
                  </div>
                  <dl className="grid gap-2 text-xs sm:grid-cols-2 lg:grid-cols-4">
                    <DetailRow label="Pages" value={pageRange} />
                    <DetailRow
                      label="Section path"
                      value={
                        chunk.section_path.length > 0
                          ? chunk.section_path.join(" › ")
                          : "No section path"
                      }
                    />
                    <DetailRow
                      label="Source filename"
                      value={chunk.source_filename}
                    />
                    <DetailRow
                      label="Ingestion version"
                      value={chunk.ingestion_version}
                    />
                  </dl>
                  <p className="whitespace-pre-wrap break-words">
                    {chunk.text}
                  </p>
                </li>
              );
            })}
          </ul>
        ) : null}
        {chunksNextCursor !== null ? (
          <Button
            type="button"
            variant="outline"
            onClick={() => {
              void loadMoreChunks();
            }}
            disabled={chunksLoading}
          >
            {chunksLoading ? "Loading chunks…" : "Load more chunks"}
          </Button>
        ) : null}
      </section>

      {confirmOpen ? (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
          onKeyDown={(event) => {
            if (event.key === "Escape" && !deleting) {
              setConfirmOpen(false);
            }
          }}
          onMouseDown={(event) => {
            if (event.target === event.currentTarget && !deleting) {
              setConfirmOpen(false);
            }
          }}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="delete-dialog-title"
            aria-describedby="delete-dialog-description"
            className="w-full max-w-md space-y-4 rounded-lg border bg-background p-5 text-foreground shadow-lg"
          >
            <h2 id="delete-dialog-title" className="text-base font-semibold">
              Delete {document.filename}?
            </h2>
            <p
              id="delete-dialog-description"
              className="text-sm text-muted-foreground"
            >
              This permanently removes the original file, extracted pages,
              chunks, embeddings, and processing history for this document.
              This action cannot be undone.
            </p>
            {deleteError !== null ? (
              <p
                role="alert"
                className="rounded-md border border-destructive/40 p-2 text-sm"
              >
                <span className="font-medium">{deleteError.code}</span>:{" "}
                {deleteError.message}
              </p>
            ) : null}
            <div className="flex justify-end gap-2">
              <Button
                type="button"
                variant="outline"
                onClick={() => setConfirmOpen(false)}
                disabled={deleting}
              >
                Cancel
              </Button>
              <Button
                type="button"
                variant="destructive"
                onClick={() => {
                  void handleConfirmDelete();
                }}
                disabled={deleting}
                autoFocus
              >
                {deleting ? "Deleting…" : "Delete permanently"}
              </Button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
