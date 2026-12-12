import { describe, expect, it, vi } from "vitest";

import { fetchBackendHealth } from "./health";

function jsonResponse(status: number, body: unknown): typeof fetch {
  return vi.fn(
    async () =>
      new Response(JSON.stringify(body), {
        status,
        headers: { "content-type": "application/json" },
      }),
  ) as unknown as typeof fetch;
}

describe("fetchBackendHealth", () => {
  it("returns ok when the backend is reachable and healthy", async () => {
    const fetchImpl = jsonResponse(200, {
      status: "ok",
      version: "0.1.0",
      dependencies: { postgres: "ok", neo4j: "ok", redis: "ok" },
    });

    const result = await fetchBackendHealth("http://localhost:8000", fetchImpl);

    expect(result).toEqual({
      state: "ok",
      version: "0.1.0",
      dependencies: { postgres: "ok", neo4j: "ok", redis: "ok" },
    });
  });

  it("returns degraded when a dependency is unreachable", async () => {
    const fetchImpl = jsonResponse(503, {
      status: "degraded",
      version: "0.1.0",
      dependencies: { postgres: "ok", neo4j: "unreachable", redis: "ok" },
    });

    const result = await fetchBackendHealth("http://localhost:8000", fetchImpl);

    expect(result.state).toBe("degraded");
    if (result.state === "degraded") {
      expect(result.dependencies.neo4j).toBe("unreachable");
    }
  });

  it("returns unreachable when the request fails", async () => {
    const fetchImpl = vi.fn(async () => {
      throw new Error("ECONNREFUSED");
    }) as unknown as typeof fetch;

    const result = await fetchBackendHealth("http://localhost:8000", fetchImpl);

    expect(result).toEqual({ state: "unreachable", message: "ECONNREFUSED" });
  });

  it("returns unexpected for an unknown response shape", async () => {
    const fetchImpl = jsonResponse(200, { unexpected: true });

    const result = await fetchBackendHealth("http://localhost:8000", fetchImpl);

    expect(result.state).toBe("unexpected");
  });

  it("returns unexpected for a non-JSON response", async () => {
    const fetchImpl = vi.fn(
      async () => new Response("not json", { status: 200 }),
    ) as unknown as typeof fetch;

    const result = await fetchBackendHealth("http://localhost:8000", fetchImpl);

    expect(result.state).toBe("unexpected");
  });

  it("trims trailing slashes from the base URL", async () => {
    const fetchImpl = jsonResponse(200, {
      status: "ok",
      version: "0.1.0",
      dependencies: { postgres: "ok", neo4j: "ok", redis: "ok" },
    });

    await fetchBackendHealth("http://localhost:8000/", fetchImpl);

    expect(fetchImpl).toHaveBeenCalledWith(
      "http://localhost:8000/api/v1/health/ready",
      { cache: "no-store" },
    );
  });
});
