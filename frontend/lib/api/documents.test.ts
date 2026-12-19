import { describe, expect, it, vi } from "vitest";

import {
  DocumentsApiError,
  fetchDocument,
  fetchDocuments,
  fetchUploadConfig,
  retryIngestion,
  uploadDocument,
} from "./documents";

const DOCUMENT_ID = "11111111-1111-4111-8111-111111111111";
const NOW = "2026-01-01T12:00:00Z";

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

function fetchReturning(response: Response): typeof fetch {
  return vi.fn(async () => response) as unknown as typeof fetch;
}

function ingestionStatus(overrides: Record<string, unknown> = {}) {
  return {
    state: "queued",
    stage: null,
    pages_processed: 0,
    pages_total: null,
    chunks_created: 0,
    attempt: 1,
    pipeline_version: "1",
    created_at: NOW,
    started_at: null,
    finished_at: null,
    updated_at: NOW,
    error_code: null,
    error_message: null,
    page_errors: [],
    ...overrides,
  };
}

function documentRecord(overrides: Record<string, unknown> = {}) {
  const status = ingestionStatus();
  return {
    id: DOCUMENT_ID,
    filename: "report.pdf",
    content_type: "application/pdf",
    size_bytes: 1234,
    checksum_sha256: "abc",
    created_at: NOW,
    updated_at: NOW,
    ingestion: status,
    history: [status],
    counts: { pages: 2, chunks: 3 },
    ...overrides,
  };
}

function summary(overrides: Record<string, unknown> = {}) {
  return {
    id: DOCUMENT_ID,
    filename: "report.pdf",
    content_type: "application/pdf",
    size_bytes: 1234,
    created_at: NOW,
    ingestion_state: "queued",
    ...overrides,
  };
}

describe("documents API helpers", () => {
  it("parses a document list and forwards pagination parameters", async () => {
    const fetchImpl = fetchReturning(
      jsonResponse(200, { items: [summary()], next_cursor: "next" }),
    );

    const result = await fetchDocuments(
      { limit: 10, cursor: "cursor-1" },
      { baseUrl: "http://api.test/", fetchImpl },
    );

    expect(result.items).toEqual([summary()]);
    expect(result.next_cursor).toBe("next");
    expect(fetchImpl).toHaveBeenCalledWith(
      "http://api.test/api/v1/documents?limit=10&cursor=cursor-1",
      { cache: "no-store" },
    );
  });

  it("parses upload config", async () => {
    const fetchImpl = fetchReturning(
      jsonResponse(200, {
        allowed_extensions: [".pdf"],
        allowed_content_types: ["application/pdf"],
        max_bytes: 100,
      }),
    );

    await expect(
      fetchUploadConfig({ baseUrl: "http://api.test", fetchImpl }),
    ).resolves.toEqual({
      allowed_extensions: [".pdf"],
      allowed_content_types: ["application/pdf"],
      max_bytes: 100,
    });
  });

  it("parses document detail and ingestion status", async () => {
    const fetchImpl = fetchReturning(jsonResponse(200, documentRecord()));
    const document = await fetchDocument(DOCUMENT_ID, {
      baseUrl: "http://api.test",
      fetchImpl,
    });
    expect(document.id).toBe(DOCUMENT_ID);
    expect(document.ingestion.state).toBe("queued");
    expect(fetchImpl).toHaveBeenCalledWith(
      `http://api.test/api/v1/documents/${DOCUMENT_ID}`,
      { cache: "no-store" },
    );
  });

  it("parses retry response", async () => {
    const fetchImpl = fetchReturning(
      jsonResponse(202, ingestionStatus({ state: "queued", attempt: 2 })),
    );

    const status = await retryIngestion(DOCUMENT_ID, {
      baseUrl: "http://api.test",
      fetchImpl,
    });

    expect(status.attempt).toBe(2);
    expect(fetchImpl).toHaveBeenCalledWith(
      `http://api.test/api/v1/documents/${DOCUMENT_ID}/ingestion/retry`,
      { method: "POST" },
    );
  });

  it("uploads a file as multipart form data", async () => {
    const fetchImpl = fetchReturning(jsonResponse(201, documentRecord()));
    const file = new File(["%PDF-1.7"], "report.pdf", {
      type: "application/pdf",
    });

    const result = await uploadDocument(file, {
      baseUrl: "http://api.test",
      fetchImpl,
    });

    expect(result.filename).toBe("report.pdf");
    const [url, init] = vi.mocked(fetchImpl).mock.calls[0];
    expect(url).toBe("http://api.test/api/v1/documents");
    expect(init?.method).toBe("POST");
    expect(init?.body).toBeInstanceOf(FormData);
    expect((init?.body as FormData).get("file")).toBeInstanceOf(File);
  });

  it("maps rejection payloads to DocumentsApiError", async () => {
    const fetchImpl = fetchReturning(
      jsonResponse(413, {
        error: { code: "file_too_large", message: "Too big" },
      }),
    );

    await expect(
      fetchDocuments({}, { baseUrl: "http://api.test", fetchImpl }),
    ).rejects.toMatchObject({
      name: "DocumentsApiError",
      code: "file_too_large",
      message: "Too big",
      status: 413,
    });
  });

  it("maps malformed success payloads to invalid_response", async () => {
    const fetchImpl = fetchReturning(jsonResponse(200, { items: "invalid" }));

    await expect(
      fetchDocuments({}, { baseUrl: "http://api.test", fetchImpl }),
    ).rejects.toMatchObject({
      code: "invalid_response",
      status: 200,
    });
  });

  it("maps malformed error payloads to http_error", async () => {
    const fetchImpl = fetchReturning(jsonResponse(500, { unexpected: true }));

    await expect(
      fetchUploadConfig({ baseUrl: "http://api.test", fetchImpl }),
    ).rejects.toMatchObject({
      code: "http_error",
      status: 500,
    });
  });

  it("maps failed network requests to network_error", async () => {
    const fetchImpl = vi.fn(async () => {
      throw new Error("connection refused");
    }) as unknown as typeof fetch;

    const error = await fetchDocuments(
      {},
      { baseUrl: "http://api.test", fetchImpl },
    ).catch((caught: unknown) => caught);

    expect(error).toBeInstanceOf(DocumentsApiError);
    if (error instanceof DocumentsApiError) {
      expect(error.code).toBe("network_error");
      expect(error.message).toBe("connection refused");
      expect(error.status).toBe(0);
    }
  });
});
