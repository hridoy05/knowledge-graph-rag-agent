import { z } from "zod";

import { getApiBaseUrl } from "@/lib/health";

export const ingestionStateSchema = z.enum([
  "queued",
  "processing",
  "completed",
  "partially_completed",
  "failed",
]);

export const stateFilterSchema = z.enum([
  "all",
  "queued",
  "processing",
  "completed",
  "partially_completed",
  "failed",
]);

export const sortSchema = z.enum([
  "uploaded_desc",
  "uploaded_asc",
  "filename_asc",
  "filename_desc",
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

export const documentCountsSchema = z.object({
  pages: z.number().int(),
  chunks: z.number().int(),
});

export const documentDetailSchema = documentSchema.extend({
  history: z.array(ingestionStatusSchema),
  counts: documentCountsSchema,
});

export const documentPageSchema = z.object({
  page_number: z.number().int(),
  text: z.string(),
  extraction_method: z.string(),
  headings: z.array(z.string()),
  char_count: z.number().int(),
});

export const pageListSchema = z.object({
  items: z.array(documentPageSchema),
  next_cursor: z.string().nullable(),
});

export const chunkSchema = z.object({
  id: z.string().uuid(),
  chunk_index: z.number().int(),
  text: z.string(),
  page_start: z.number().int(),
  page_end: z.number().int(),
  section_path: z.array(z.string()),
  source_filename: z.string(),
  ingestion_version: z.string(),
  char_count: z.number().int(),
});

export const chunkListSchema = z.object({
  items: z.array(chunkSchema),
  next_cursor: z.string().nullable(),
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
export type DocumentStateFilter = z.infer<typeof stateFilterSchema>;
export type DocumentSort = z.infer<typeof sortSchema>;
export type PageError = z.infer<typeof pageErrorSchema>;
export type IngestionStatus = z.infer<typeof ingestionStatusSchema>;
export type DocumentSummary = z.infer<typeof documentSummarySchema>;
export type DocumentList = z.infer<typeof documentListSchema>;
export type DocumentRecord = z.infer<typeof documentSchema>;
export type DocumentCounts = z.infer<typeof documentCountsSchema>;
export type DocumentDetail = z.infer<typeof documentDetailSchema>;
export type DocumentPage = z.infer<typeof documentPageSchema>;
export type DocumentPageList = z.infer<typeof pageListSchema>;
export type DocumentChunk = z.infer<typeof chunkSchema>;
export type DocumentChunkList = z.infer<typeof chunkListSchema>;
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

function errorForResponse(response: Response, raw: unknown): DocumentsApiError {
  const parsedError = errorEnvelopeSchema.safeParse(raw);
  if (parsedError.success) {
    return new DocumentsApiError(
      parsedError.data.error.code,
      parsedError.data.error.message,
      response.status,
    );
  }
  return new DocumentsApiError(
    "http_error",
    `Request failed with status ${response.status}`,
    response.status,
  );
}

async function sendRequest(
  url: string,
  init: RequestInit,
  fetchImpl: typeof fetch,
): Promise<Response> {
  try {
    return await fetchImpl(url, init);
  } catch (error) {
    throw new DocumentsApiError(
      "network_error",
      error instanceof Error ? error.message : "The backend could not be reached.",
      0,
    );
  }
}

async function requestJson<T>(
  url: string,
  init: RequestInit,
  schema: z.ZodType<T>,
  fetchImpl: typeof fetch,
): Promise<T> {
  const response = await sendRequest(url, init, fetchImpl);

  let raw: unknown;
  try {
    raw = await response.json();
  } catch {
    raw = undefined;
  }

  if (!response.ok) {
    throw errorForResponse(response, raw);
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

async function requestNoContent(
  url: string,
  init: RequestInit,
  fetchImpl: typeof fetch,
): Promise<void> {
  const response = await sendRequest(url, init, fetchImpl);
  if (response.ok) {
    return;
  }
  let raw: unknown;
  try {
    raw = await response.json();
  } catch {
    raw = undefined;
  }
  throw errorForResponse(response, raw);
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

export interface FetchDocumentsParams {
  limit?: number;
  cursor?: string | null;
  q?: string;
  state?: IngestionState;
  sort?: DocumentSort;
}

export async function fetchDocuments(
  params: FetchDocumentsParams = {},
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
  if (params.q) {
    query.set("q", params.q);
  }
  if (params.state) {
    query.set("state", params.state);
  }
  if (params.sort) {
    query.set("sort", params.sort);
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
): Promise<DocumentDetail> {
  const { baseUrl, fetchImpl } = resolveOptions(options);
  return requestJson(
    `${baseUrl}/api/v1/documents/${documentId}`,
    { cache: "no-store" },
    documentDetailSchema,
    fetchImpl,
  );
}

export async function fetchDocumentPages(
  documentId: string,
  params: { limit?: number; cursor?: string | null } = {},
  options?: DocumentsApiOptions,
): Promise<DocumentPageList> {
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
    `${baseUrl}/api/v1/documents/${documentId}/pages${suffix ? `?${suffix}` : ""}`,
    { cache: "no-store" },
    pageListSchema,
    fetchImpl,
  );
}

export async function fetchDocumentChunks(
  documentId: string,
  params: { limit?: number; cursor?: string | null } = {},
  options?: DocumentsApiOptions,
): Promise<DocumentChunkList> {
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
    `${baseUrl}/api/v1/documents/${documentId}/chunks${suffix ? `?${suffix}` : ""}`,
    { cache: "no-store" },
    chunkListSchema,
    fetchImpl,
  );
}

export async function deleteDocument(
  documentId: string,
  options?: DocumentsApiOptions,
): Promise<void> {
  const { baseUrl, fetchImpl } = resolveOptions(options);
  await requestNoContent(
    `${baseUrl}/api/v1/documents/${documentId}`,
    { method: "DELETE" },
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
