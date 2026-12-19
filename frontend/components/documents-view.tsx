"use client";

import {
  AlertTriangle,
  CheckCircle2,
  Clock3,
  FileText,
  Loader2,
  RefreshCw,
  Upload,
  XCircle,
} from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { useDocuments } from "@/hooks/use-documents";
import type {
  DocumentSort,
  DocumentStateFilter,
  IngestionState,
} from "@/lib/api/documents";
import type {
  DocumentListItem,
  DocumentsControllerOptions,
  DocumentsErrorInfo,
} from "@/lib/documents-controller";
import { canRetryIngestion } from "@/lib/documents-controller";
import { formatBytes } from "@/lib/documents-validation";

const STATE_META: Record<
  IngestionState,
  { label: string; icon: typeof Clock3 }
> = {
  queued: { label: "Queued", icon: Clock3 },
  processing: { label: "Processing", icon: Loader2 },
  completed: { label: "Completed", icon: CheckCircle2 },
  partially_completed: { label: "Partially completed", icon: AlertTriangle },
  failed: { label: "Failed", icon: XCircle },
};

const STAGE_LABELS: Record<string, string> = {
  extracting: "Extracting",
  chunking: "Chunking",
  embedding: "Embedding",
};

const STATE_FILTER_OPTIONS: Array<{
  value: DocumentStateFilter;
  label: string;
}> = [
  { value: "all", label: "All states" },
  { value: "queued", label: "Queued" },
  { value: "processing", label: "Processing" },
  { value: "completed", label: "Completed" },
  { value: "partially_completed", label: "Partially completed" },
  { value: "failed", label: "Failed" },
];

const SORT_OPTIONS: Array<{ value: DocumentSort; label: string }> = [
  { value: "uploaded_desc", label: "Newest upload first" },
  { value: "uploaded_asc", label: "Oldest upload first" },
  { value: "filename_asc", label: "Filename A–Z" },
  { value: "filename_desc", label: "Filename Z–A" },
];

function stateFilterLabel(value: DocumentStateFilter): string {
  return (
    STATE_FILTER_OPTIONS.find((option) => option.value === value)?.label ??
    value
  );
}

function sortLabel(value: DocumentSort): string {
  return SORT_OPTIONS.find((option) => option.value === value)?.label ?? value;
}

function formatTimestamp(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }
  return `${date.toISOString().slice(0, 16).replace("T", " ")} UTC`;
}

export function StateBadge({ state }: { state: IngestionState }) {
  const meta = STATE_META[state];
  const Icon = meta.icon;
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs font-medium">
      <Icon className="h-3.5 w-3.5" aria-hidden />
      <span>{meta.label}</span>
    </span>
  );
}

function FailureDetails({ item }: { item: DocumentListItem }) {
  const ingestion = item.ingestion;
  if (
    ingestion === undefined ||
    (item.ingestion_state !== "failed" &&
      item.ingestion_state !== "partially_completed")
  ) {
    return null;
  }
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
            <li key={`${pageError.page}-${pageError.code}`}>
              Page {pageError.page} ({pageError.code}): {pageError.message}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

function DocumentRow({
  item,
  onRetry,
}: {
  item: DocumentListItem;
  onRetry: (item: DocumentListItem) => void;
}) {
  const ingestion = item.ingestion;
  const stage =
    ingestion?.stage !== null && ingestion?.stage !== undefined
      ? (STAGE_LABELS[ingestion.stage] ?? ingestion.stage)
      : null;
  const showProgress =
    item.ingestion_state === "queued" || item.ingestion_state === "processing";

  return (
    <li className="space-y-3 rounded-lg border bg-card p-4 text-card-foreground">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 items-start gap-3">
          <FileText className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
          <div className="min-w-0 space-y-1">
            <Link
              href={`/documents/${item.id}`}
              className="block break-all rounded-sm text-sm font-medium underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
            >
              {item.filename}
            </Link>
            <p className="text-xs text-muted-foreground">
              {item.content_type} · {formatBytes(item.size_bytes)} · Uploaded{" "}
              {formatTimestamp(item.created_at)}
            </p>
          </div>
        </div>
        <StateBadge state={item.ingestion_state} />
      </div>

      {showProgress ? (
        <div className="space-y-1 text-sm text-muted-foreground">
          {item.ingestion_state === "queued" ? (
            <p>Waiting for a worker to start.</p>
          ) : null}
          {stage !== null ? <p>Stage: {stage}</p> : null}
          {ingestion?.pages_total !== null &&
          ingestion?.pages_total !== undefined ? (
            <p>
              Pages {ingestion.pages_processed} / {ingestion.pages_total}
            </p>
          ) : null}
        </div>
      ) : null}

      <FailureDetails item={item} />

      {canRetryIngestion(item.ingestion_state) ? (
        <div>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => onRetry(item)}
          >
            Retry ingestion
          </Button>
        </div>
      ) : null}
    </li>
  );
}

export function RetryConfirmationDialog({
  item,
  busy,
  error,
  onCancel,
  onConfirm,
}: {
  item: DocumentListItem;
  busy: boolean;
  error: DocumentsErrorInfo | null;
  onCancel: () => void;
  onConfirm: () => void;
}) {
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
      onKeyDown={(event) => {
        if (event.key === "Escape" && !busy) {
          onCancel();
        }
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="retry-dialog-title"
        aria-describedby="retry-dialog-description"
        className="w-full max-w-md space-y-4 rounded-lg border bg-background p-5 text-foreground shadow-lg"
      >
        <h2 id="retry-dialog-title" className="text-base font-semibold">
          Retry ingestion for {item.filename}?
        </h2>
        <p
          id="retry-dialog-description"
          className="text-sm text-muted-foreground"
        >
          Retrying replaces the current extracted pages, chunks, and embeddings
          for this document. The stored original file will be processed again.
        </p>
        {error !== null ? (
          <p role="alert" className="rounded-md border border-destructive/40 p-2 text-sm">
            <span className="font-medium">{error.code}</span>: {error.message}
          </p>
        ) : null}
        <div className="flex justify-end gap-2">
          <Button type="button" variant="outline" onClick={onCancel} disabled={busy}>
            Cancel
          </Button>
          <Button type="button" onClick={onConfirm} disabled={busy} autoFocus>
            {busy ? "Retrying…" : "Retry ingestion"}
          </Button>
        </div>
      </div>
    </div>
  );
}

export function DocumentsView({
  controllerOptions,
}: {
  controllerOptions?: DocumentsControllerOptions;
} = {}) {
  const {
    documents,
    search,
    sort,
    stateFilter,
    uploadConfig,
    loading,
    loadError,
    uploading,
    uploadError,
    retryingId,
    retryError,
    refresh,
    upload,
    retry,
    setSearch,
    setSort,
    setStateFilter,
  } = useDocuments(controllerOptions);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [uploadFeedback, setUploadFeedback] = useState<string | null>(null);
  const [retryTarget, setRetryTarget] = useState<DocumentListItem | null>(null);
  const [searchInput, setSearchInput] = useState(search);
  const [deletedNotice, setDeletedNotice] = useState(false);

  useEffect(() => {
    const timer = setTimeout(() => {
      const next = searchInput.trim();
      if (next !== search) {
        void setSearch(next);
      }
    }, 300);
    return () => {
      clearTimeout(timer);
    };
  }, [searchInput, search, setSearch]);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    if (params.get("deleted") === "1") {
      setDeletedNotice(true);
      params.delete("deleted");
      const suffix = params.toString();
      window.history.replaceState(
        null,
        "",
        `${window.location.pathname}${suffix ? `?${suffix}` : ""}${window.location.hash}`,
      );
    }
  }, []);

  async function handleFileChange(
    event: React.ChangeEvent<HTMLInputElement>,
  ): Promise<void> {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) {
      return;
    }
    setUploadFeedback(null);
    const accepted = await upload(file);
    if (accepted) {
      setUploadFeedback(`${file.name} uploaded. Ingestion is queued.`);
    }
  }

  async function handleConfirmRetry(): Promise<void> {
    if (retryTarget === null) {
      return;
    }
    const accepted = await retry(retryTarget.id);
    if (accepted) {
      setRetryTarget(null);
    }
  }

  const limitsLabel =
    uploadConfig === null
      ? "Upload limits are loading…"
      : `Accepted: ${uploadConfig.allowed_extensions.join(", ")} (${uploadConfig.allowed_content_types.join(", ")}) · Maximum size: ${formatBytes(uploadConfig.max_bytes)} (${uploadConfig.max_bytes.toLocaleString("en-US")} bytes)`;

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-2">
          <h1 className="text-2xl font-semibold tracking-tight">Documents</h1>
          <p className="text-sm text-muted-foreground">
            Upload PDFs and follow ingestion progress, errors, and retries.
          </p>
        </div>
        <Button
          type="button"
          onClick={() => fileInputRef.current?.click()}
          disabled={uploadConfig === null || uploading}
        >
          <Upload className="mr-2 h-4 w-4" aria-hidden />
          Upload PDF
        </Button>
      </div>

      <section
        aria-labelledby="upload-heading"
        className="space-y-3 rounded-lg border bg-card p-5 text-card-foreground"
      >
        <div className="space-y-1">
          <h2 id="upload-heading" className="text-sm font-medium">
            Upload a PDF
          </h2>
          <p className="text-sm text-muted-foreground">{limitsLabel}</p>
        </div>
        <div className="space-y-2">
          <label htmlFor="document-upload" className="block text-sm font-medium">
            Select a PDF
          </label>
          <input
            ref={fileInputRef}
            id="document-upload"
            type="file"
            accept={uploadConfig?.allowed_extensions.join(",") ?? ".pdf"}
            onChange={(event) => {
              void handleFileChange(event);
            }}
            disabled={uploadConfig === null || uploading}
            className="block w-full cursor-pointer text-sm file:mr-3 file:rounded-md file:border-0 file:bg-primary file:px-3 file:py-1.5 file:text-sm file:font-medium file:text-primary-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring disabled:cursor-not-allowed disabled:opacity-50"
          />
        </div>
        {uploading ? (
          <p role="status" className="text-sm text-muted-foreground">
            Uploading document…
          </p>
        ) : null}
        {uploadFeedback !== null && uploadError === null ? (
          <p role="status" className="text-sm">
            {uploadFeedback}
          </p>
        ) : null}
        {uploadError !== null ? (
          <p role="alert" className="rounded-md border border-destructive/40 p-2 text-sm">
            <span className="font-medium">{uploadError.code}</span>:{" "}
            {uploadError.message}
          </p>
        ) : null}
      </section>

      {deletedNotice ? (
        <div
          role="status"
          className="flex flex-wrap items-center justify-between gap-3 rounded-md border bg-card p-3 text-sm text-card-foreground"
        >
          <p>The document was permanently deleted.</p>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={() => setDeletedNotice(false)}
          >
            Dismiss
          </Button>
        </div>
      ) : null}

      <section
        aria-labelledby="documents-list-heading"
        className="space-y-4 rounded-lg border bg-card p-5 text-card-foreground"
      >
        <div className="space-y-1">
          <h2 id="documents-list-heading" className="text-sm font-medium">
            Your documents
          </h2>
          <p className="text-sm text-muted-foreground">
            The list refreshes while any document is queued or processing.
          </p>
        </div>

        <div className="grid gap-3 sm:grid-cols-3">
          <div className="space-y-1">
            <label
              htmlFor="document-search"
              className="block text-sm font-medium"
            >
              Search by filename
            </label>
            <input
              id="document-search"
              type="search"
              value={searchInput}
              onChange={(event) => setSearchInput(event.target.value)}
              placeholder="e.g. report"
              className="h-9 w-full rounded-md border border-input bg-background px-3 text-sm focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
            />
          </div>
          <div className="space-y-1">
            <label
              htmlFor="document-state-filter"
              className="block text-sm font-medium"
            >
              Ingestion state
            </label>
            <select
              id="document-state-filter"
              value={stateFilter}
              onChange={(event) => {
                void setStateFilter(event.target.value as DocumentStateFilter);
              }}
              className="h-9 w-full rounded-md border border-input bg-background px-3 text-sm focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
            >
              {STATE_FILTER_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </div>
          <div className="space-y-1">
            <label
              htmlFor="document-sort"
              className="block text-sm font-medium"
            >
              Sort documents
            </label>
            <select
              id="document-sort"
              value={sort}
              onChange={(event) => {
                void setSort(event.target.value as DocumentSort);
              }}
              className="h-9 w-full rounded-md border border-input bg-background px-3 text-sm focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
            >
              {SORT_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </div>
        </div>
        <p className="text-xs text-muted-foreground" aria-live="polite">
          {search || stateFilter !== "all" || sort !== "uploaded_desc"
            ? `Active query: ${[
                search ? `filename contains "${search}"` : null,
                stateFilter !== "all"
                  ? `state ${stateFilterLabel(stateFilter)}`
                  : null,
                sort !== "uploaded_desc" ? `sorted ${sortLabel(sort)}` : null,
              ]
                .filter((part): part is string => part !== null)
                .join(" · ")}`
            : "Active query: all documents, newest upload first"}
        </p>

        {loading ? (
          <div role="status" className="space-y-2">
            <p className="text-sm text-muted-foreground">Loading documents…</p>
            <div className="h-16 animate-pulse rounded-md bg-muted" />
            <div className="h-16 animate-pulse rounded-md bg-muted" />
          </div>
        ) : loadError !== null ? (
          <div
            role="alert"
            className="space-y-3 rounded-md border border-destructive/40 p-4"
          >
            <div className="space-y-1">
              <p className="text-sm font-medium">Documents could not be loaded</p>
              <p className="text-sm text-muted-foreground">
                <span className="font-medium">{loadError.code}</span>:{" "}
                {loadError.message}
              </p>
            </div>
            <Button type="button" variant="outline" onClick={() => void refresh()}>
              <RefreshCw className="mr-2 h-4 w-4" aria-hidden />
              Try again
            </Button>
          </div>
        ) : documents.length === 0 ? (
          <div className="space-y-2 rounded-md border border-dashed p-6">
            <p className="text-sm font-medium">
              {search || stateFilter !== "all"
                ? "No documents match your filters"
                : "No documents yet"}
            </p>
            <p className="text-sm text-muted-foreground">
              {search || stateFilter !== "all"
                ? "Try a different filename search or clear the ingestion state filter."
                : "Use the upload control above to add your first PDF."}
            </p>
          </div>
        ) : (
          <ul className="space-y-3">
            {documents.map((item) => (
              <DocumentRow
                key={item.id}
                item={item}
                onRetry={(target) => {
                  setRetryTarget(target);
                }}
              />
            ))}
          </ul>
        )}
      </section>

      {retryTarget !== null ? (
        <RetryConfirmationDialog
          item={retryTarget}
          busy={retryingId === retryTarget.id}
          error={retryError}
          onCancel={() => setRetryTarget(null)}
          onConfirm={() => {
            void handleConfirmRetry();
          }}
        />
      ) : null}
    </div>
  );
}
