// @vitest-environment jsdom

import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useDocuments } from "./use-documents";

const DOCUMENT_ID = "11111111-1111-4111-8111-111111111111";
const NOW = "2026-01-01T12:00:00Z";

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

function ingestionStatus(state: string) {
  return {
    state,
    stage: state === "processing" ? "extracting" : null,
    pages_processed: 1,
    pages_total: 2,
    chunks_created: 0,
    attempt: 1,
    pipeline_version: "1",
    created_at: NOW,
    started_at: NOW,
    finished_at: state === "completed" ? NOW : null,
    updated_at: NOW,
    error_code: null,
    error_message: null,
    page_errors: [],
  };
}

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  vi.useRealTimers();
});

describe("useDocuments", () => {
  it("starts polling for active documents and stops once completed", async () => {
    let state = "processing";
    let listCalls = 0;
    const fetchImpl = vi.fn(async (input: RequestInfo | URL) => {
      const pathname = new URL(String(input), "http://api.test").pathname;
      if (pathname === "/api/v1/documents/upload-config") {
        return jsonResponse(200, {
          allowed_extensions: [".pdf"],
          allowed_content_types: ["application/pdf"],
          max_bytes: 100,
        });
      }
      if (pathname === "/api/v1/documents") {
        listCalls += 1;
        return jsonResponse(200, {
          items: [
            {
              id: DOCUMENT_ID,
              filename: "report.pdf",
              content_type: "application/pdf",
              size_bytes: 8,
              created_at: NOW,
              ingestion_state: state,
            },
          ],
          next_cursor: null,
        });
      }
      if (pathname === `/api/v1/documents/${DOCUMENT_ID}`) {
        const status = ingestionStatus(state);
        return jsonResponse(200, {
          id: DOCUMENT_ID,
          filename: "report.pdf",
          content_type: "application/pdf",
          size_bytes: 8,
          checksum_sha256: "checksum",
          created_at: NOW,
          updated_at: NOW,
          ingestion: status,
          history: [status],
          counts: { pages: 1, chunks: 0 },
        });
      }
      throw new Error(`Unexpected request ${pathname}`);
    }) as unknown as typeof fetch;

    const { result, unmount } = renderHook(() =>
      useDocuments({
        baseUrl: "http://api.test",
        fetchImpl,
        pollIntervalMs: 2000,
      }),
    );

    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });

    expect(result.current.loading).toBe(false);
    expect(result.current.loadError).toBeNull();
    expect(result.current.documents[0].ingestion?.stage).toBe("extracting");
    expect(listCalls).toBe(1);

    state = "completed";
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2000);
    });
    expect(result.current.documents[0].ingestion_state).toBe("completed");
    expect(listCalls).toBe(2);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(6000);
    });
    expect(listCalls).toBe(2);

    const beforeManualRefresh = listCalls;
    await act(async () => {
      await result.current.refresh();
    });
    expect(listCalls).toBe(beforeManualRefresh + 1);

    unmount();
  });
});
