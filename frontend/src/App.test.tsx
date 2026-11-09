import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "./App";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("App", () => {
  it("reports when the local API is connected", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({ status: "ok" }),
      }),
    );

    render(<App />);

    const status = await screen.findByTestId("api-status");
    expect(status.getAttribute("aria-label")).toBe("API status: connected");
  });

  it("reports when the local API is unavailable", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false }));

    render(<App />);

    const status = await screen.findByTestId("api-status");
    expect(status.getAttribute("aria-label")).toBe("API status: unavailable");
  });
});
