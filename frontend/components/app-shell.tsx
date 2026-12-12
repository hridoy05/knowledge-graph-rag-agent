import { cn } from "@/lib/utils";

const NAV_ITEMS = [
  "Overview",
  "Documents",
  "Knowledge Graph",
  "Ontology",
  "AI Playground",
  "Retrieval Playground",
  "Evaluations",
  "Observability",
  "Settings",
];

export function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen bg-background text-foreground">
      <aside className="hidden w-60 shrink-0 flex-col border-r bg-card px-3 py-4 md:flex">
        <div className="px-2 pb-6 text-sm font-semibold tracking-tight">
          Knowledge Graph RAG
        </div>
        <nav aria-label="Primary" className="flex flex-col gap-1">
          {NAV_ITEMS.map((item, index) => (
            <span
              key={item}
              aria-current={index === 0 ? "page" : undefined}
              className={cn(
                "rounded-md px-2 py-1.5 text-sm",
                index === 0
                  ? "bg-secondary font-medium text-secondary-foreground"
                  : "text-muted-foreground",
              )}
            >
              {item}
            </span>
          ))}
        </nav>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-14 items-center border-b px-6">
          <span className="text-sm font-medium">Overview</span>
        </header>
        <main className="flex-1 px-6 py-8">{children}</main>
      </div>
    </div>
  );
}
