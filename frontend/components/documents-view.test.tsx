// @vitest-environment jsdom

import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { DocumentsView } from "./documents-view";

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

function summary(id: string, filename: string, state: string) {
  return {
    id,
    filename,
    content_type: "application/pdf",
    size_bytes: 8,
    created_at: NOW,
    ingestion_state: state,
  };
}

function documentRecord(id: string, filename: string, state: string, ingestion = {}) {
  const status = ingestionStatus({ state, ...ingestion });
  return {
    id,
    filename,
    content_type: "application/pdf",
    size_bytes: 8,
    checksum_sha256: "checksum",
    created_at: NOW,
    updated_at: NOW,
    ingestion: status,
    history: [status],
    counts: { pages: 0, chunks: 0 },
  };
}

const defaultConfig = {
  allowed_extensions: [".pdf"],
  allowed_content_types: ["application/pdf"],
  max_bytes: 1000,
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
) {
  const requests: RequestLog[] = [];
  const fetchImpl = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), "http://api.test");
    const method = init?.method ?? "GET";
    requests.push({ method, pathname: url.pathname });
    return handler(method, url.pathname, requests);
  }) as unknown as typeof fetch;
  return { fetchImpl, requests };
}

afterEach(() => {
  cleanup();
});

describe("DocumentsView states", () => {
  it("shows loading, error, and empty states with a working retry", async () => {
    const user = userEvent.setup();
    let unavailable = true;
    const { fetchImpl } = makeFetch((_method, pathname) => {
      if (pathname === "/api/v1/documents/upload-config") {
        return jsonResponse(200, defaultConfig);
      }
      if (pathname === "/api/v1/documents") {
        if (unavailable) {
          return jsonResponse(503, {
            error: { code: "backend_unavailable", message: "Try again soon." },
          });
        }
        return jsonResponse(200, { items: [], next_cursor: null });
      }
      throw new Error(`Unexpected request ${pathname}`);
    });

    render(<DocumentsView controllerOptions={{ baseUrl: "http://api.test", fetchImpl }} />);

    expect(screen.getByText("Loading documents…")).toBeTruthy();
    expect(await screen.findByText("Documents could not be loaded")).toBeTruthy();
    expect(screen.getByRole("alert").textContent).toContain("backend_unavailable");
    expect(screen.getByRole("alert").textContent).toContain("Try again soon.");

    unavailable = false;
    await user.click(screen.getByRole("button", { name: "Try again" }));

    expect(await screen.findByText("No documents yet")).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("exposes keyboard-focusable upload control and retry actions", async () => {
    const failedId = "11111111-1111-4111-8111-111111111111";
    const { fetchImpl } = makeFetch((_method, pathname) => {
      if (pathname === "/api/v1/documents/upload-config") {
        return jsonResponse(200, defaultConfig);
      }
      if (pathname === "/api/v1/documents") {
        return jsonResponse(200, {
          items: [summary(failedId, "report.pdf", "failed")],
          next_cursor: null,
        });
      }
      if (pathname === `/api/v1/documents/${failedId}`) {
        return jsonResponse(
          200,
          documentRecord(failedId, "report.pdf", "failed", {
            error_code: "pdf_invalid",
            error_message: "The PDF could not be read.",
          }),
        );
      }
      throw new Error(`Unexpected request ${pathname}`);
    });

    render(<DocumentsView controllerOptions={{ baseUrl: "http://api.test", fetchImpl }} />);

    await screen.findByText("report.pdf");
    const uploadButton = screen.getByRole("button", { name: "Upload PDF" });
    const fileInput = screen.getByLabelText("Select a PDF");
    const retryButton = screen.getByRole("button", { name: "Retry ingestion" });

    uploadButton.focus();
    expect(document.activeElement).toBe(uploadButton);
    fileInput.focus();
    expect(document.activeElement).toBe(fileInput);
    retryButton.focus();
    expect(document.activeElement).toBe(retryButton);
  });
});

describe("DocumentsView upload validation and rejection", () => {
  it("shows a validation message and sends no request for an oversized file", async () => {
    const user = userEvent.setup();
    const { fetchImpl, requests } = makeFetch((_method, pathname) => {
      if (pathname === "/api/v1/documents/upload-config") {
        return jsonResponse(200, { ...defaultConfig, max_bytes: 5 });
      }
      if (pathname === "/api/v1/documents") {
        return jsonResponse(200, { items: [], next_cursor: null });
      }
      throw new Error(`Unexpected request ${pathname}`);
    });

    render(<DocumentsView controllerOptions={{ baseUrl: "http://api.test", fetchImpl }} />);

    await screen.findByText(/Maximum size: 5 B/);
    const fileInput = screen.getByLabelText("Select a PDF");
    const oversized = new File(["%PDF-1.7"], "report.pdf", {
      type: "application/pdf",
    });
    await userEvent.upload(fileInput, oversized);

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("maximum upload size of 5 bytes");
    expect(
      requests.filter((request) => request.method === "POST"),
    ).toHaveLength(0);
  });

  it("shows the backend rejection reason", async () => {
    const user = userEvent.setup();
    const { fetchImpl } = makeFetch((method, pathname) => {
      if (pathname === "/api/v1/documents/upload-config") {
        return jsonResponse(200, defaultConfig);
      }
      if (pathname === "/api/v1/documents" && method === "GET") {
        return jsonResponse(200, { items: [], next_cursor: null });
      }
      if (pathname === "/api/v1/documents" && method === "POST") {
        return jsonResponse(413, {
          error: {
            code: "file_too_large",
            message: "File exceeds the maximum upload size of 1000 bytes.",
          },
        });
      }
      throw new Error(`Unexpected request ${pathname}`);
    });

    render(<DocumentsView controllerOptions={{ baseUrl: "http://api.test", fetchImpl }} />);

    await screen.findByText(/Accepted: .pdf/);
    const fileInput = screen.getByLabelText("Select a PDF");
    const file = new File(["%PDF-1.7"], "report.pdf", {
      type: "application/pdf",
    });
    await userEvent.upload(fileInput, file);

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("file_too_large");
    expect(alert.textContent).toContain(
      "File exceeds the maximum upload size of 1000 bytes.",
    );
    expect(screen.getByRole("button", { name: "Upload PDF" })).toBeTruthy();
  });
});

describe("DocumentsView status list and retry flow", () => {
  it("shows failure details and requires confirmation before retrying", async () => {
    const user = userEvent.setup();
    const documentId = "11111111-1111-4111-8111-111111111111";
    let retried = false;
    const { fetchImpl, requests } = makeFetch((method, pathname) => {
      if (pathname === "/api/v1/documents/upload-config") {
        return jsonResponse(200, defaultConfig);
      }
      if (pathname === "/api/v1/documents") {
        return jsonResponse(200, {
          items: [
            summary(documentId, "report.pdf", retried ? "queued" : "failed"),
          ],
          next_cursor: null,
        });
      }
      if (
        pathname === `/api/v1/documents/${documentId}/ingestion/retry` &&
        method === "POST"
      ) {
        retried = true;
        return jsonResponse(
          202,
          ingestionStatus({ state: "queued", attempt: 2 }),
        );
      }
      if (pathname === `/api/v1/documents/${documentId}`) {
        if (retried) {
          return jsonResponse(200, documentRecord(documentId, "report.pdf", "queued"));
        }
        return jsonResponse(
          200,
          documentRecord(documentId, "report.pdf", "failed", {
            error_code: "ocr_unavailable",
            error_message: "One page could not be read.",
            page_errors: [
              {
                page: 2,
                code: "ocr_unavailable",
                message: "OCR is required for this page.",
              },
            ],
          }),
        );
      }
      throw new Error(`Unexpected request ${method} ${pathname}`);
    });

    render(<DocumentsView controllerOptions={{ baseUrl: "http://api.test", fetchImpl }} />);

    expect(await screen.findByText(/One page could not be read/)).toBeTruthy();
    expect(screen.getAllByText(/ocr_unavailable/).length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText(/Page 2 \(ocr_unavailable\)/)).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "Retry ingestion" }));
    let dialog = screen.getByRole("dialog");
    expect(dialog.textContent).toContain("replaces the current extracted pages");
    expect(dialog.textContent).toContain("stored original file");
    expect(
      requests.filter((request) => request.method === "POST"),
    ).toHaveLength(0);

    await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(
      requests.filter((request) => request.method === "POST"),
    ).toHaveLength(0);

    await user.click(screen.getByRole("button", { name: "Retry ingestion" }));
    dialog = screen.getByRole("dialog");
    await user.click(
      within(dialog).getByRole("button", { name: "Retry ingestion" }),
    );

    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
    expect(await screen.findByText("Waiting for a worker to start.")).toBeTruthy();
    expect(
      requests.filter(
        (request) =>
          request.method === "POST" &&
          request.pathname === `/api/v1/documents/${documentId}/ingestion/retry`,
      ),
    ).toHaveLength(1);
  });

  it("offers retry only for failed or partially completed documents", async () => {
    const docs = [
      { id: "11111111-1111-4111-8111-111111111111", name: "queued.pdf", state: "queued" },
      {
        id: "22222222-2222-4222-8222-222222222222",
        name: "processing.pdf",
        state: "processing",
      },
      {
        id: "33333333-3333-4333-8333-333333333333",
        name: "completed.pdf",
        state: "completed",
      },
      { id: "44444444-4444-4444-8444-444444444444", name: "failed.pdf", state: "failed" },
      {
        id: "55555555-5555-4555-8555-555555555555",
        name: "partial.pdf",
        state: "partially_completed",
      },
    ];
    const { fetchImpl } = makeFetch((_method, pathname) => {
      if (pathname === "/api/v1/documents/upload-config") {
        return jsonResponse(200, defaultConfig);
      }
      if (pathname === "/api/v1/documents") {
        return jsonResponse(200, {
          items: docs.map((doc) => summary(doc.id, doc.name, doc.state)),
          next_cursor: null,
        });
      }
      const doc = docs.find(
        (candidate) => pathname === `/api/v1/documents/${candidate.id}`,
      );
      if (doc) {
        return jsonResponse(
          200,
          documentRecord(doc.id, doc.name, doc.state, {
            stage: doc.state === "processing" ? "extracting" : null,
            pages_processed: doc.state === "processing" ? 1 : 0,
            pages_total: doc.state === "processing" ? 2 : null,
          }),
        );
      }
      throw new Error(`Unexpected request ${pathname}`);
    });

    render(<DocumentsView controllerOptions={{ baseUrl: "http://api.test", fetchImpl }} />);

    await screen.findByText("failed.pdf");
    const queuedRow = screen.getByText("queued.pdf").closest("li");
    const processingRow = screen.getByText("processing.pdf").closest("li");
    const completedRow = screen.getByText("completed.pdf").closest("li");
    const failedRow = screen.getByText("failed.pdf").closest("li");
    const partialRow = screen.getByText("partial.pdf").closest("li");
    expect(queuedRow).not.toBeNull();
    expect(processingRow).not.toBeNull();
    expect(completedRow).not.toBeNull();
    expect(failedRow).not.toBeNull();
    expect(partialRow).not.toBeNull();

    for (const row of [queuedRow, processingRow, completedRow]) {
      expect(
        within(row as HTMLElement).queryByRole("button", {
          name: "Retry ingestion",
        }),
      ).toBeNull();
    }
    expect(
      within(failedRow as HTMLElement).getByRole("button", {
        name: "Retry ingestion",
      }),
    ).toBeTruthy();
    expect(
      within(partialRow as HTMLElement).getByRole("button", {
        name: "Retry ingestion",
      }),
    ).toBeTruthy();

    expect(
      within(processingRow as HTMLElement).getByText("Processing"),
    ).toBeTruthy();
    expect(screen.getByText("Stage: Extracting")).toBeTruthy();
    expect(screen.getByText("Pages 1 / 2")).toBeTruthy();
    expect(
      within(failedRow as HTMLElement).getByText("Failed"),
    ).toBeTruthy();
    expect(
      within(partialRow as HTMLElement).getByText("Partially completed"),
    ).toBeTruthy();
  });
});
