import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  createDocumentsController,
  hasActiveIngestion,
} from "./documents-controller";

const DOCUMENT_ID = "11111111-1111-4111-8111-111111111111";
const NOW = "2026-01-01T12:00:00Z";

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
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

function summary(overrides: Record<string, unknown> = {}) {
  return {
    id: DOCUMENT_ID,
    filename: "report.pdf",
    content_type: "application/pdf",
    size_bytes: 6,
    created_at: NOW,
    ingestion_state: "queued",
    ...overrides,
  };
}

function documentRecord(
  state = "queued",
  overrides: Record<string, unknown> = {},
) {
  const status = ingestionStatus({ state });
  return {
    id: DOCUMENT_ID,
    filename: "report.pdf",
    content_type: "application/pdf",
    size_bytes: 6,
    checksum_sha256: "checksum",
    created_at: NOW,
    updated_at: NOW,
    ingestion: status,
    history: [status],
    counts: { pages: 0, chunks: 0 },
    ...overrides,
  };
}

const uploadConfig = {
  allowed_extensions: [".pdf"],
  allowed_content_types: ["application/pdf"],
  max_bytes: 100,
};

interface RequestLog {
  method: string;
  pathname: string;
}

function makeFetch(
  handler: (
    method: string,
    pathname: string,
    log: RequestLog[],
  ) => Response | Promise<Response>,
): { fetchImpl: typeof fetch; requests: RequestLog[] } {
  const requests: RequestLog[] = [];
  const fetchImpl = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), "http://api.test");
    const method = init?.method ?? "GET";
    requests.push({ method, pathname: url.pathname });
    return handler(method, url.pathname, requests);
  }) as unknown as typeof fetch;
  return { fetchImpl, requests };
}

function countRequests(
  requests: RequestLog[],
  method: string,
  pathname: string,
): number {
  return requests.filter(
    (request) => request.method === method && request.pathname === pathname,
  ).length;
}

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  vi.useRealTimers();
});

describe("DocumentsController polling", () => {
  it("polls only while a document is active and stops after completion", async () => {
    let state = "processing";
    const { fetchImpl, requests } = makeFetch((_method, pathname, log) => {
      if (pathname === "/api/v1/documents/upload-config") {
        return jsonResponse(200, uploadConfig);
      }
      if (pathname === "/api/v1/documents") {
        return jsonResponse(200, {
          items: [summary({ ingestion_state: state })],
          next_cursor: null,
        });
      }
      if (pathname === `/api/v1/documents/${DOCUMENT_ID}`) {
        return jsonResponse(
          200,
          documentRecord(state, {
            ingestion: ingestionStatus({
              state,
              stage: state === "processing" ? "extracting" : null,
              pages_processed: state === "processing" ? 1 : 2,
              pages_total: 2,
            }),
          }),
        );
      }
      throw new Error(`Unexpected request ${log.length} ${pathname}`);
    });
    const controller = createDocumentsController({
      baseUrl: "http://api.test",
      fetchImpl,
      pollIntervalMs: 2000,
    });

    await controller.start();

    expect(controller.getState().loading).toBe(false);
    expect(controller.getState().documents[0].ingestion?.stage).toBe("extracting");
    expect(countRequests(requests, "GET", "/api/v1/documents")).toBe(1);
    expect(
      countRequests(requests, "GET", `/api/v1/documents/${DOCUMENT_ID}`),
    ).toBe(1);

    state = "completed";
    await vi.advanceTimersByTimeAsync(2000);

    expect(countRequests(requests, "GET", "/api/v1/documents")).toBe(2);
    expect(controller.getState().documents[0].ingestion_state).toBe("completed");
    expect(
      countRequests(requests, "GET", `/api/v1/documents/${DOCUMENT_ID}`),
    ).toBe(1);

    await vi.advanceTimersByTimeAsync(6000);
    expect(countRequests(requests, "GET", "/api/v1/documents")).toBe(2);
    controller.dispose();
  });

  it("does not poll when the initial list is already finished", async () => {
    const { fetchImpl, requests } = makeFetch((_method, pathname) => {
      if (pathname === "/api/v1/documents/upload-config") {
        return jsonResponse(200, uploadConfig);
      }
      if (pathname === "/api/v1/documents") {
        return jsonResponse(200, {
          items: [summary({ ingestion_state: "completed" })],
          next_cursor: null,
        });
      }
      throw new Error(`Unexpected request ${pathname}`);
    });
    const controller = createDocumentsController({
      baseUrl: "http://api.test",
      fetchImpl,
      pollIntervalMs: 2000,
    });

    await controller.start();
    await vi.advanceTimersByTimeAsync(6000);

    expect(countRequests(requests, "GET", "/api/v1/documents")).toBe(1);
    controller.dispose();
  });

  it("stops polling when disposed", async () => {
    const { fetchImpl, requests } = makeFetch((_method, pathname) => {
      if (pathname === "/api/v1/documents/upload-config") {
        return jsonResponse(200, uploadConfig);
      }
      if (pathname === "/api/v1/documents") {
        return jsonResponse(200, {
          items: [summary({ ingestion_state: "queued" })],
          next_cursor: null,
        });
      }
      if (pathname === `/api/v1/documents/${DOCUMENT_ID}`) {
        return jsonResponse(200, documentRecord("queued"));
      }
      throw new Error(`Unexpected request ${pathname}`);
    });
    const controller = createDocumentsController({
      baseUrl: "http://api.test",
      fetchImpl,
      pollIntervalMs: 2000,
    });

    await controller.start();
    controller.dispose();
    await vi.advanceTimersByTimeAsync(4000);

    expect(countRequests(requests, "GET", "/api/v1/documents")).toBe(1);
  });
});

describe("DocumentsController refresh, upload, retry, and errors", () => {
  it("refreshes immediately after a successful upload", async () => {
    let uploaded = false;
    const { fetchImpl, requests } = makeFetch((method, pathname) => {
      if (pathname === "/api/v1/documents/upload-config") {
        return jsonResponse(200, uploadConfig);
      }
      if (pathname === "/api/v1/documents" && method === "GET") {
        return jsonResponse(200, {
          items: uploaded ? [summary({ ingestion_state: "queued" })] : [],
          next_cursor: null,
        });
      }
      if (pathname === "/api/v1/documents" && method === "POST") {
        uploaded = true;
        return jsonResponse(201, documentRecord("queued"));
      }
      if (pathname === `/api/v1/documents/${DOCUMENT_ID}`) {
        return jsonResponse(200, documentRecord("queued"));
      }
      throw new Error(`Unexpected request ${method} ${pathname}`);
    });
    const controller = createDocumentsController({
      baseUrl: "http://api.test",
      fetchImpl,
    });

    await controller.start();
    const file = new File(["%PDF-1.7"], "report.pdf", {
      type: "application/pdf",
    });
    const accepted = await controller.upload(file);

    expect(accepted).toBe(true);
    expect(countRequests(requests, "POST", "/api/v1/documents")).toBe(1);
    expect(countRequests(requests, "GET", "/api/v1/documents")).toBe(2);
    expect(controller.getState().documents).toHaveLength(1);
    expect(controller.getState().uploadError).toBeNull();
    expect(controller.getState().uploading).toBe(false);
    controller.dispose();
  });

  it("pre-validates invalid selections without sending an upload request", async () => {
    const { fetchImpl, requests } = makeFetch((_method, pathname) => {
      if (pathname === "/api/v1/documents/upload-config") {
        return jsonResponse(200, uploadConfig);
      }
      if (pathname === "/api/v1/documents") {
        return jsonResponse(200, { items: [], next_cursor: null });
      }
      throw new Error(`Unexpected request ${pathname}`);
    });
    const controller = createDocumentsController({
      baseUrl: "http://api.test",
      fetchImpl,
    });

    await controller.start();
    const wrongType = new File(["data"], "notes.txt", { type: "text/plain" });
    expect(await controller.upload(wrongType)).toBe(false);
    expect(controller.getState().uploadError?.code).toBe("invalid_file");
    expect(controller.getState().uploadError?.message).toContain(
      "Unsupported file type",
    );

    const tooLarge = new File(["x".repeat(200)], "big.pdf", {
      type: "application/pdf",
    });
    expect(await controller.upload(tooLarge)).toBe(false);
    expect(controller.getState().uploadError?.message).toContain("100 bytes");
    expect(countRequests(requests, "POST", "/api/v1/documents")).toBe(0);
    controller.dispose();
  });

  it("exposes backend rejection details from upload", async () => {
    const { fetchImpl, requests } = makeFetch((method, pathname) => {
      if (pathname === "/api/v1/documents/upload-config") {
        return jsonResponse(200, uploadConfig);
      }
      if (pathname === "/api/v1/documents" && method === "GET") {
        return jsonResponse(200, { items: [], next_cursor: null });
      }
      if (pathname === "/api/v1/documents" && method === "POST") {
        return jsonResponse(413, {
          error: { code: "file_too_large", message: "File exceeds limit" },
        });
      }
      throw new Error(`Unexpected request ${method} ${pathname}`);
    });
    const controller = createDocumentsController({
      baseUrl: "http://api.test",
      fetchImpl,
    });

    await controller.start();
    const file = new File(["%PDF-1.7"], "report.pdf", {
      type: "application/pdf",
    });
    expect(await controller.upload(file)).toBe(false);

    expect(controller.getState().uploadError).toEqual({
      code: "file_too_large",
      message: "File exceeds limit",
      status: 413,
    });
    expect(countRequests(requests, "GET", "/api/v1/documents")).toBe(1);
    controller.dispose();
  });

  it("refreshes immediately after a retry and sets polling active", async () => {
    let retried = false;
    const { fetchImpl, requests } = makeFetch((method, pathname) => {
      if (pathname === "/api/v1/documents/upload-config") {
        return jsonResponse(200, uploadConfig);
      }
      if (pathname === "/api/v1/documents") {
        return jsonResponse(200, {
          items: [
            summary({
              ingestion_state: retried ? "queued" : "failed",
            }),
          ],
          next_cursor: null,
        });
      }
      if (
        pathname === `/api/v1/documents/${DOCUMENT_ID}/ingestion/retry` &&
        method === "POST"
      ) {
        retried = true;
        return jsonResponse(202, ingestionStatus({ state: "queued", attempt: 2 }));
      }
      if (pathname === `/api/v1/documents/${DOCUMENT_ID}`) {
        const state = retried ? "queued" : "failed";
        return jsonResponse(
          200,
          documentRecord(state, {
            ingestion: ingestionStatus({
              state,
              error_code: retried ? null : "pdf_invalid",
              error_message: retried ? null : "The PDF could not be read.",
            }),
          }),
        );
      }
      throw new Error(`Unexpected request ${method} ${pathname}`);
    });
    const controller = createDocumentsController({
      baseUrl: "http://api.test",
      fetchImpl,
      pollIntervalMs: 2000,
    });

    await controller.start();
    expect(await controller.retry(DOCUMENT_ID)).toBe(true);

    expect(
      countRequests(requests, "POST", `/api/v1/documents/${DOCUMENT_ID}/ingestion/retry`),
    ).toBe(1);
    expect(countRequests(requests, "GET", "/api/v1/documents")).toBe(2);
    expect(controller.getState().documents[0].ingestion_state).toBe("queued");
    expect(controller.getState().retryError).toBeNull();

    const beforePoll = countRequests(requests, "GET", "/api/v1/documents");
    await vi.advanceTimersByTimeAsync(2000);
    expect(countRequests(requests, "GET", "/api/v1/documents")).toBe(beforePoll + 1);
    controller.dispose();
  });

  it("maps retry conflicts into retryError", async () => {
    const { fetchImpl, requests } = makeFetch((method, pathname) => {
      if (pathname === "/api/v1/documents/upload-config") {
        return jsonResponse(200, uploadConfig);
      }
      if (pathname === "/api/v1/documents") {
        return jsonResponse(200, {
          items: [summary({ ingestion_state: "failed" })],
          next_cursor: null,
        });
      }
      if (pathname === `/api/v1/documents/${DOCUMENT_ID}`) {
        return jsonResponse(200, documentRecord("failed"));
      }
      if (
        pathname === `/api/v1/documents/${DOCUMENT_ID}/ingestion/retry` &&
        method === "POST"
      ) {
        return jsonResponse(409, {
          error: {
            code: "ingestion_in_progress",
            message: "An ingestion is already in progress.",
          },
        });
      }
      throw new Error(`Unexpected request ${method} ${pathname}`);
    });
    const controller = createDocumentsController({
      baseUrl: "http://api.test",
      fetchImpl,
    });

    await controller.start();
    expect(await controller.retry(DOCUMENT_ID)).toBe(false);

    expect(controller.getState().retryError).toEqual({
      code: "ingestion_in_progress",
      message: "An ingestion is already in progress.",
      status: 409,
    });
    expect(countRequests(requests, "GET", "/api/v1/documents")).toBe(1);
    controller.dispose();
  });

  it("shows the error state and clears it after a successful refresh", async () => {
    let fail = true;
    const { fetchImpl } = makeFetch((_method, pathname) => {
      if (pathname === "/api/v1/documents/upload-config") {
        if (fail) {
          return jsonResponse(503, {
            error: { code: "unavailable", message: "Backend unavailable" },
          });
        }
        return jsonResponse(200, uploadConfig);
      }
      if (pathname === "/api/v1/documents") {
        if (fail) {
          return jsonResponse(503, {
            error: { code: "unavailable", message: "Backend unavailable" },
          });
        }
        return jsonResponse(200, { items: [], next_cursor: null });
      }
      throw new Error(`Unexpected request ${pathname}`);
    });
    const controller = createDocumentsController({
      baseUrl: "http://api.test",
      fetchImpl,
    });

    await controller.start();
    expect(controller.getState().loading).toBe(false);
    expect(controller.getState().loadError?.code).toBe("unavailable");
    expect(controller.getState().uploadConfig).toBeNull();

    fail = false;
    await controller.refresh();
    expect(controller.getState().loadError).toBeNull();
    expect(controller.getState().uploadConfig).toEqual(uploadConfig);
    expect(controller.getState().documents).toEqual([]);
    controller.dispose();
  });
});

describe("ingestion state helpers", () => {
  it("detects active ingestion states", () => {
    expect(
      hasActiveIngestion([
        { ingestion_state: "completed" },
        { ingestion_state: "queued" },
      ]),
    ).toBe(true);
    expect(
      hasActiveIngestion([
        { ingestion_state: "completed" },
        { ingestion_state: "processing" },
      ]),
    ).toBe(true);
    expect(
      hasActiveIngestion([
        { ingestion_state: "failed" },
        { ingestion_state: "partially_completed" },
      ]),
    ).toBe(false);
  });
});
