"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { cn } from "@/lib/utils";

const NAV_ITEMS: Array<{ label: string; href?: string }> = [
  { label: "Overview", href: "/" },
  { label: "Documents", href: "/documents" },
  { label: "Knowledge Graph" },
  { label: "Ontology" },
  { label: "AI Playground" },
  { label: "Retrieval Playground" },
  { label: "Evaluations" },
  { label: "Observability" },
  { label: "Settings" },
];

function isActiveRoute(pathname: string, href: string | undefined): boolean {
  if (href === undefined) {
    return false;
  }
  if (href === "/") {
    return pathname === "/";
  }
  return pathname === href || pathname.startsWith(`${href}/`);
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname() || "/";
  const activeItem =
    NAV_ITEMS.find((item) => isActiveRoute(pathname, item.href)) ?? NAV_ITEMS[0];
  const headerTitle = activeItem.label;

  return (
    <div className="flex min-h-screen bg-background text-foreground">
      <aside className="hidden w-60 shrink-0 flex-col border-r bg-card px-3 py-4 md:flex">
        <div className="px-2 pb-6 text-sm font-semibold tracking-tight">
          Knowledge Graph RAG
        </div>
        <nav aria-label="Primary" className="flex flex-col gap-1">
          {NAV_ITEMS.map((item) => {
            const active = isActiveRoute(pathname, item.href);
            const className = cn(
              "rounded-md px-2 py-1.5 text-sm focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring",
              active
                ? "bg-secondary font-medium text-secondary-foreground"
                : "text-muted-foreground",
            );
            if (item.href === undefined) {
              return (
                <span key={item.label} className={className}>
                  {item.label}
                </span>
              );
            }
            return (
              <Link
                key={item.label}
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={className}
              >
                {item.label}
              </Link>
            );
          })}
        </nav>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-14 items-center border-b px-6">
          <span className="text-sm font-medium">{headerTitle}</span>
        </header>
        <main className="flex-1 px-6 py-8">{children}</main>
      </div>
    </div>
  );
}
