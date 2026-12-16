// @vitest-environment jsdom

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AppShell } from "./app-shell";

vi.mock("next/navigation", () => ({
  usePathname: () => "/documents",
}));

afterEach(() => {
  cleanup();
});

describe("AppShell navigation", () => {
  it("links existing routes with active-route highlighting and route title", () => {
    render(
      <AppShell>
        <div>Page content</div>
      </AppShell>,
    );

    const overview = screen.getByRole("link", { name: "Overview" });
    const documents = screen.getByRole("link", { name: "Documents" });

    expect(overview.getAttribute("href")).toBe("/");
    expect(documents.getAttribute("href")).toBe("/documents");
    expect(documents.getAttribute("aria-current")).toBe("page");
    expect(overview.getAttribute("aria-current")).toBeNull();
    expect(screen.getByText("Page content")).toBeTruthy();
    expect(screen.getAllByText("Documents").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("Ontology").tagName).toBe("SPAN");
  });
});
