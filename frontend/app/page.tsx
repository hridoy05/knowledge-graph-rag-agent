import { AppShell } from "@/components/app-shell";
import { HealthStatus } from "@/components/health-status";
import { fetchBackendHealth, getApiBaseUrl } from "@/lib/health";

export const dynamic = "force-dynamic";

export default async function OverviewPage() {
  const health = await fetchBackendHealth(getApiBaseUrl());

  return (
    <AppShell>
      <div className="mx-auto max-w-4xl space-y-6">
        <div className="space-y-2">
          <h1 className="text-2xl font-semibold tracking-tight">Overview</h1>
          <p className="text-sm text-muted-foreground">
            Foundation shell for the Knowledge Graph RAG platform. Product
            metrics appear once document ingestion and retrieval are connected.
          </p>
        </div>

        <section className="space-y-4 rounded-lg border bg-card p-5 text-card-foreground">
          <div className="space-y-1">
            <h2 className="text-sm font-medium">Platform status</h2>
            <p className="text-sm text-muted-foreground">
              Live readiness from the FastAPI backend.
            </p>
          </div>
          <HealthStatus health={health} />
        </section>
      </div>
    </AppShell>
  );
}
