import { z } from "zod";

import { getApiBaseUrl } from "@/lib/health";

export const ingestionStateSchema = z.enum([
  "queued",
  "processing",
  "completed",
  "partially_completed",
  "failed",
]);

export const pageErrorSchema = z.object({
  page: z.number().int(),
  code: z.string(),
  message: z.string(),
});

export const ingestionStatusSchema = z.object({
  state: ingestionStateSchema,
  stage: z.string().nullable(),
  pages_processed: z.number().int(),
  pages_total: z.number().int().nullable(),
  chunks_created: z.number().int(),
  attempt: z.number().int(),
  pipeline_version: z.string(),
  created_at: z.string(),
  started_at: z.string().nullable(),
  finished_at: z.string().nullable(),
  updated_at: z.string(),
  error_code: z.string().nullable(),
  error_message: z.string().nullable(),
  page_errors: z.array(pageErrorSchema),
});

export const documentSummarySchema = z.object({
  id: z.string().uuid(),
  filename: z.string(),
  content_type: z.string(),
  size_bytes: z.number().int(),
  created_at: z.string(),
  ingestion_state: ingestionStateSchema,
});

export const documentListSchema = z.object({
  items: z.array(documentSummarySchema),
  next_cursor: z.string().nullable(),
});

export const documentSchema = z.object({
  id: z.string().uuid(),
  filename: z.string(),
  content_type: z.string(),
  size_bytes: z.number().int(),
  checksum_sha256: z.string(),
  created_at: z.string(),
  updated_at: z.string(),
  ingestion: ingestionStatusSchema,
});

export const uploadConfigSchema = z.object({
  allowed_extensions: z.array(z.string()),
  allowed_content_types: z.array(z.string()),
  max_bytes: z.number().int(),
});

export const errorEnvelopeSchema = z.object({
  error: z.object({
    code: z.string(),
    message: z.string(),
  }),
});

export type IngestionState = z.infer<typeof ingestionStateSchema>;
export type PageError = z.infer<typeof pageErrorSchema>;
export type IngestionStatus = z.infer<typeof ingestionStatusSchema>;
export type DocumentSummary = z.infer<typeof documentSummarySchema>;
export type DocumentList = z.infer<typeof documentListSchema>;
export type DocumentRecord = z.infer<typeof documentSchema>;
export type UploadConfig = z.infer<typeof uploadConfigSchema>;

export class DocumentsApiError extends Error {
  readonly code: string;
  readonly status: number;

  constructor(code: string, message: string, status: number) {
    super(message);
    this.name = "DocumentsApiError";
    this.code = code;
    this.status = status;
  }
}

export interface DocumentsApiOptions {
  baseUrl?: string;
  fetchImpl?: typeof fetch;
}

function resolveOptions(options: DocumentsApiOptions | undefined): {
  baseUrl: string;
  fetchImpl: typeof fetch;
} {
  const baseUrl = (options?.baseUrl ?? getApiBaseUrl()).replace(/\/+$/, "");
  return { baseUrl, fetchImpl: options?.fetchImpl ?? fetch };
}

async function requestJson<T>(
  url: string,
  init: RequestInit,
  schema: z.ZodType<T>,
  fetchImpl: typeof fetch,
): Promise<T> {
  let response: Response;
  try {
    response = await fetchImpl(url, init);
  } catch (error) {
    throw new DocumentsApiError(
      "network_error",
      error instanceof Error ? error.message : "The backend could not be reached.",
      0,
    );
  }

  let raw: unknown;
  try {
    raw = await response.json();
  } catch {
    raw = undefined;
  }

  if (!response.ok) {
    const parsedError = errorEnvelopeSchema.safeParse(raw);
    if (parsedError.success) {
      throw new DocumentsApiError(
        parsedError.data.error.code,
        parsedError.data.error.message,
        response.status,
      );
    }
    throw new DocumentsApiError(
      "http_error",
      `Request failed with status ${response.status}`,
      response.status,
    );
  }

  if (raw === undefined) {
    throw new DocumentsApiError(
      "invalid_response",
      "The server returned an unexpected response.",
      response.status,
    );
  }

  const parsed = schema.safeParse(raw);
  if (!parsed.success) {
    throw new DocumentsApiError(
      "invalid_response",
      "The server returned an unexpected response.",
      response.status,
    );
  }
  return parsed.data;
}

export async function fetchUploadConfig(
  options?: DocumentsApiOptions,
): Promise<UploadConfig> {
  const { baseUrl, fetchImpl } = resolveOptions(options);
  return requestJson(
    `${baseUrl}/api/v1/documents/upload-config`,
    { cache: "no-store" },
    uploadConfigSchema,
    fetchImpl,
  );
}

export async function fetchDocuments(
  params: { limit?: number; cursor?: string | null } = {},
  options?: DocumentsApiOptions,
): Promise<DocumentList> {
  const { baseUrl, fetchImpl } = resolveOptions(options);
  const query = new URLSearchParams();
  if (params.limit !== undefined) {
    query.set("limit", String(params.limit));
  }
  if (params.cursor) {
    query.set("cursor", params.cursor);
  }
  const suffix = query.toString();
  return requestJson(
    `${baseUrl}/api/v1/documents${suffix ? `?${suffix}` : ""}`,
    { cache: "no-store" },
    documentListSchema,
    fetchImpl,
  );
}

export async function fetchDocument(
  documentId: string,
  options?: DocumentsApiOptions,
): Promise<DocumentRecord> {
  const { baseUrl, fetchImpl } = resolveOptions(options);
  return requestJson(
    `${baseUrl}/api/v1/documents/${documentId}`,
    { cache: "no-store" },
    documentSchema,
    fetchImpl,
  );
}

export async function uploadDocument(
  file: File,
  options?: DocumentsApiOptions,
): Promise<DocumentRecord> {
  const { baseUrl, fetchImpl } = resolveOptions(options);
  const form = new FormData();
  form.append("file", file, file.name);
  return requestJson(
    `${baseUrl}/api/v1/documents`,
    { method: "POST", body: form },
    documentSchema,
    fetchImpl,
  );
}

export async function retryIngestion(
  documentId: string,
  options?: DocumentsApiOptions,
): Promise<IngestionStatus> {
  const { baseUrl, fetchImpl } = resolveOptions(options);
  return requestJson(
    `${baseUrl}/api/v1/documents/${documentId}/ingestion/retry`,
    { method: "POST" },
    ingestionStatusSchema,
    fetchImpl,
  );
}

export function isDocumentsApiError(error: unknown): error is DocumentsApiError {
  return error instanceof DocumentsApiError;
}
