export type HealthResult =
  | { state: "ok"; version: string; dependencies: Record<string, string> }
  | { state: "degraded"; version: string; dependencies: Record<string, string> }
  | { state: "unreachable"; message: string }
  | { state: "unexpected"; message: string };

export const DEFAULT_API_BASE_URL = "http://localhost:8000";

export function getApiBaseUrl(): string {
  const configured = process.env.NEXT_PUBLIC_API_BASE_URL?.trim();
  return configured && configured.length > 0 ? configured : DEFAULT_API_BASE_URL;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

interface ReadinessBody {
  status: string;
  version: string;
  dependencies: Record<string, string>;
}

function parseReadiness(body: unknown): ReadinessBody | null {
  if (!isRecord(body)) {
    return null;
  }
  const { status, version, dependencies } = body;
  if (
    typeof status !== "string" ||
    typeof version !== "string" ||
    !isRecord(dependencies)
  ) {
    return null;
  }
  const parsedDependencies: Record<string, string> = {};
  for (const [name, value] of Object.entries(dependencies)) {
    if (typeof value !== "string") {
      return null;
    }
    parsedDependencies[name] = value;
  }
  return { status, version, dependencies: parsedDependencies };
}

export async function fetchBackendHealth(
  baseUrl: string = getApiBaseUrl(),
  fetchImpl: typeof fetch = fetch,
): Promise<HealthResult> {
  let response: Response;
  try {
    response = await fetchImpl(
      `${baseUrl.replace(/\/+$/, "")}/api/v1/health/ready`,
      { cache: "no-store" },
    );
  } catch (error) {
    return {
      state: "unreachable",
      message:
        error instanceof Error ? error.message : "Backend could not be reached",
    };
  }

  if (response.status !== 200 && response.status !== 503) {
    return {
      state: "unexpected",
      message: `Unexpected status ${response.status}`,
    };
  }

  let body: unknown;
  try {
    body = await response.json();
  } catch {
    return { state: "unexpected", message: "Response was not valid JSON" };
  }

  const parsed = parseReadiness(body);
  if (!parsed) {
    return {
      state: "unexpected",
      message: "Response shape was not recognized",
    };
  }

  if (response.ok && parsed.status === "ok") {
    return {
      state: "ok",
      version: parsed.version,
      dependencies: parsed.dependencies,
    };
  }

  return {
    state: "degraded",
    version: parsed.version,
    dependencies: parsed.dependencies,
  };
}
