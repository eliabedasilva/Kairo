import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ReactNode } from "react";

import ErrorBoundary from "./ErrorBoundary";

beforeEach(() => {
  vi.spyOn(console, "error").mockImplementation(() => {});
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function Boom(): ReactNode {
  throw new Error("render failed");
}

describe("ErrorBoundary", () => {
  it("shows a recovery panel instead of a blank page", () => {
    render(
      <ErrorBoundary>
        <Boom />
      </ErrorBoundary>,
    );

    expect(screen.getByRole("alert").textContent).toContain("Something went wrong");
    expect(screen.getByRole("button", { name: "Reload" })).toBeTruthy();
  });

  it("reloads through the injected handler", () => {
    const onReload = vi.fn();

    render(
      <ErrorBoundary onReload={onReload}>
        <Boom />
      </ErrorBoundary>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Reload" }));
    expect(onReload).toHaveBeenCalledOnce();
  });

  it("renders its children normally", () => {
    render(
      <ErrorBoundary>
        <p>Everything is fine.</p>
      </ErrorBoundary>,
    );

    expect(screen.getByText("Everything is fine.")).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });
});
