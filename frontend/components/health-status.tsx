import { AlertTriangle, CheckCircle2, WifiOff } from "lucide-react";

import type { HealthResult } from "@/lib/health";
import { cn } from "@/lib/utils";

export function HealthStatus({ health }: { health: HealthResult }) {
  if (health.state === "unreachable") {
    return (
      <StatusPanel
        tone="warning"
        icon={<WifiOff className="h-4 w-4" aria-hidden />}
        title="Backend unreachable"
        description={health.message}
      />
    );
  }

  if (health.state === "unexpected") {
    return (
      <StatusPanel
        tone="warning"
        icon={<AlertTriangle className="h-4 w-4" aria-hidden />}
        title="Unexpected backend response"
        description={health.message}
      />
    );
  }

  const healthy = health.state === "ok";
  return (
    <div className="space-y-3">
      <StatusPanel
        tone={healthy ? "success" : "warning"}
        icon={
          healthy ? (
            <CheckCircle2 className="h-4 w-4" aria-hidden />
          ) : (
            <AlertTriangle className="h-4 w-4" aria-hidden />
          )
        }
        title={healthy ? "All systems operational" : "Service degraded"}
        description={`Backend version ${health.version}`}
      />
      <ul className="grid gap-2 sm:grid-cols-3">
        {Object.entries(health.dependencies).map(([name, status]) => (
          <li
            key={name}
            className="flex items-center justify-between rounded-md border bg-background px-3 py-2 text-sm"
          >
            <span className="capitalize text-muted-foreground">{name}</span>
            <span
              className={cn(
                "font-medium",
                status === "ok" ? "text-foreground" : "text-destructive",
              )}
            >
              {status}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function StatusPanel({
  tone,
  icon,
  title,
  description,
}: {
  tone: "success" | "warning";
  icon: React.ReactNode;
  title: string;
  description: string;
}) {
  return (
    <div
      className={cn(
        "flex items-start gap-3 rounded-md border px-3 py-3",
        tone === "success" ? "border-border" : "border-destructive/40",
      )}
    >
      <span className={cn("mt-0.5", tone === "success" ? "text-foreground" : "text-destructive")}>
        {icon}
      </span>
      <div>
        <p className="text-sm font-medium">{title}</p>
        <p className="text-sm text-muted-foreground">{description}</p>
      </div>
    </div>
  );
}
