import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "./App";
import { jsonResponse, settingsResponse } from "./test/fixtures";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  localStorage.clear();
  delete document.documentElement.dataset.theme;
});

function stubApi() {
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url === "/api/health") {
      return jsonResponse({ status: "ok" });
    }
    if (url === "/api/settings") {
      return jsonResponse(settingsResponse);
    }
    return jsonResponse({ error: { code: "not_found", message: "nope" } }, false);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

describe("App", () => {
  it("shows the three tabs with Chat active by default", async () => {
    stubApi();

    render(<App />);

    expect(
      screen.getByRole("button", { name: "Chat" }).getAttribute("aria-pressed"),
    ).toBe("true");
    expect(screen.getByRole("button", { name: "Previews" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Settings" })).toBeTruthy();
    expect(
      screen.getByText(/Upload one video, transcribe it/, { exact: false }),
    ).toBeTruthy();

    const status = await screen.findByTestId("api-status");
    expect(status.getAttribute("aria-label")).toBe("API status: connected");
  });

  it("reports when the local API is unavailable", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false }));

    render(<App />);

    const status = await screen.findByTestId("api-status");
    expect(status.getAttribute("aria-label")).toBe("API status: unavailable");
  });

  it("switches to the Previews placeholder", () => {
    stubApi();

    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "Previews" }));

    expect(screen.getByRole("heading", { name: "Previews" })).toBeTruthy();
    expect(screen.getByText(/Pick one candidate frame per panel/)).toBeTruthy();
  });

  it("keeps the global Clear disabled until the chat phase", () => {
    stubApi();

    render(<App />);

    const clear = screen.getByRole("button", { name: "Clear" });
    expect(clear).toHaveProperty("disabled", true);
    expect(screen.getByText("Available with the Chat tab.")).toBeTruthy();
  });

  it("loads the settings tab on navigation", async () => {
    stubApi();

    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "Settings" }));

    expect(await screen.findByLabelText("Local Whisper model")).toBeTruthy();
    expect(screen.getByLabelText("Candidate frames per panel")).toHaveProperty(
      "value",
      "5",
    );
  });

  it("collapses and expands the sidebar", () => {
    stubApi();

    render(<App />);
    const shell = document.querySelector(".app-shell")!;
    expect(shell.getAttribute("data-collapsed")).toBe("false");

    fireEvent.click(screen.getByRole("button", { name: "Collapse sidebar" }));
    expect(shell.getAttribute("data-collapsed")).toBe("true");
    expect(
      document.getElementById("app-sidebar")!.hasAttribute("inert"),
    ).toBe(true);
    expect(
      screen
        .getByRole("button", { name: "Expand sidebar" })
        .getAttribute("aria-expanded"),
    ).toBe("false");

    fireEvent.click(screen.getByRole("button", { name: "Expand sidebar" }));
    expect(shell.getAttribute("data-collapsed")).toBe("false");
    expect(
      document.getElementById("app-sidebar")!.hasAttribute("inert"),
    ).toBe(false);
  });

  it("toggles the theme and persists the choice", () => {
    stubApi();

    render(<App />);
    expect(document.documentElement.dataset.theme).toBe("dark");

    fireEvent.click(
      screen.getByRole("button", { name: "Switch to light theme" }),
    );
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(localStorage.getItem("kairo-theme")).toBe("light");

    fireEvent.click(
      screen.getByRole("button", { name: "Switch to dark theme" }),
    );
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(localStorage.getItem("kairo-theme")).toBe("dark");
  });

  it("starts from the saved theme", () => {
    localStorage.setItem("kairo-theme", "light");
    stubApi();

    render(<App />);

    expect(document.documentElement.dataset.theme).toBe("light");
    expect(
      screen.getByRole("button", { name: "Switch to dark theme" }),
    ).toBeTruthy();
  });
});
