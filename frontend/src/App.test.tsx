import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "./App";
import type { RunState } from "./api";
import {
  emptyRenderState,
  emptyState,
  jsonResponse,
  readyState,
  settingsResponse,
} from "./test/fixtures";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  localStorage.clear();
  delete document.documentElement.dataset.theme;
});

function stubApi(initialState: RunState = emptyState) {
  let current = initialState;
  const fetchMock = vi.fn(
    async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      if (url === "/api/health") {
        return jsonResponse({ status: "ok" });
      }
      if (url === "/api/settings") {
        return jsonResponse(settingsResponse);
      }
      if (url === "/api/state" && method === "GET") {
        return jsonResponse(current);
      }
      if (url === "/api/chat" && method === "GET") {
        return jsonResponse({ messages: [] });
      }
      if (url === "/api/render" && method === "GET") {
        return jsonResponse(emptyRenderState);
      }
      if (url === "/api/clear" && method === "POST") {
        current = emptyState;
        return jsonResponse({ removed: [], state: current });
      }
      return jsonResponse(
        { error: { code: "not_found", message: "nope" } },
        false,
      );
    },
  );
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function manualStreamResponse() {
  const encoder = new TextEncoder();
  const queue: Array<{ done: boolean; value?: Uint8Array }> = [];
  let waiting:
    | ((result: { done: boolean; value?: Uint8Array }) => void)
    | null = null;
  const deliver = (result: { done: boolean; value?: Uint8Array }) => {
    if (waiting) {
      const resolve = waiting;
      waiting = null;
      resolve(result);
    } else {
      queue.push(result);
    }
  };
  const reader = {
    read: () =>
      queue.length
        ? Promise.resolve(queue.shift()!)
        : new Promise<{ done: boolean; value?: Uint8Array }>((resolve) => {
            waiting = resolve;
          }),
    releaseLock: vi.fn(),
    cancel: vi.fn(async () => {}),
  };
  return {
    response: {
      ok: true,
      status: 200,
      body: { getReader: () => reader },
    } as unknown as Response,
    push(event: unknown) {
      deliver({
        done: false,
        value: encoder.encode(`${JSON.stringify(event)}\n`),
      });
    },
    close() {
      deliver({ done: true });
    },
  };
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
      await screen.findByText(/Choose a file or drag it here/),
    ).toBeTruthy();
  });

  it("reports when the local API is unavailable", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false }));

    render(<App />);

    expect(
      await screen.findByText(/The local server is not responding/),
    ).toBeTruthy();
  });

  it("switches to the Previews tab", async () => {
    stubApi();

    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "Previews" }));

    expect(document.querySelector(".app-shell")!.getAttribute("data-tab")).toBe(
      "previews",
    );
    expect(screen.getByRole("heading", { name: "Previews" })).toBeTruthy();
    expect(
      await screen.findByText("Upload a video in the Chat tab first."),
    ).toBeTruthy();
  });

  it("disables Clear until a chat is started", async () => {
    stubApi();

    render(<App />);

    expect(await screen.findByText("Choose a file or drag it here")).toBeTruthy();
    expect(
      screen.getByRole("button", { name: "Clear" }),
    ).toHaveProperty("disabled", true);
  });

  it("confirms before clearing and returns to the start screen", async () => {
    const fetchMock = stubApi(readyState);

    render(<App />);
    await screen.findByLabelText("Message");
    await waitFor(() => {
      expect(
        screen.getByRole("button", { name: "Clear" }),
      ).toHaveProperty("disabled", false);
    });

    fireEvent.click(screen.getByRole("button", { name: "Clear" }));
    expect(screen.getByRole("dialog", { name: "Clear the chat?" })).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(
      fetchMock.mock.calls.filter(([url]) => String(url) === "/api/clear"),
    ).toHaveLength(0);

    fireEvent.click(screen.getByRole("button", { name: "Clear" }));
    fireEvent.click(screen.getByRole("button", { name: "Clear chat" }));

    expect(
      await screen.findByText("Choose a file or drag it here"),
    ).toBeTruthy();
    expect(
      fetchMock.mock.calls.filter(([url]) => String(url) === "/api/clear"),
    ).toHaveLength(1);
    expect(
      screen.getByRole("button", { name: "Clear" }),
    ).toHaveProperty("disabled", true);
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
    const main = document.querySelector(".app-main")!;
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
    expect(document.querySelector(".app-main")).toBe(main);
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

  it("explains an unavailable API and retries the health check", async () => {
    let healthy = false;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url === "/api/health") {
          if (!healthy) {
            throw new Error("connection refused");
          }
          return jsonResponse({ status: "ok" });
        }
        if (url === "/api/state") {
          return jsonResponse(emptyState);
        }
        return jsonResponse(
          { error: { code: "not_found", message: "nope" } },
          false,
        );
      }),
    );

    render(<App />);

    const banner = await screen.findByRole("alert");
    expect(banner.textContent).toContain("The local server is not responding");
    expect(banner.textContent).toContain("poetry run kairo-web");

    healthy = true;
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));

    await waitFor(() => {
      expect(
        screen.queryByText(/The local server is not responding/),
      ).toBeNull();
    });
  });

  it("announces a successful Clear", async () => {
    stubApi(readyState);

    render(<App />);
    await screen.findByLabelText("Message");
    await waitFor(() => {
      expect(
        screen.getByRole("button", { name: "Clear" }),
      ).toHaveProperty("disabled", false);
    });

    fireEvent.click(screen.getByRole("button", { name: "Clear" }));
    fireEvent.click(screen.getByRole("button", { name: "Clear chat" }));

    expect(
      await screen.findByText("Chat cleared. Video and transcript kept."),
    ).toBeTruthy();
  });

  it("keeps a streaming chat turn alive while other tabs are open", async () => {
    const stream = manualStreamResponse();
    const fetchMock = vi.fn(
      async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const method = init?.method ?? "GET";
        if (url === "/api/health") {
          return jsonResponse({ status: "ok" });
        }
        if (url === "/api/settings") {
          return jsonResponse(settingsResponse);
        }
        if (url === "/api/state" && method === "GET") {
          return jsonResponse(readyState);
        }
        if (url === "/api/chat" && method === "GET") {
          return jsonResponse({ messages: [] });
        }
        if (url === "/api/transcribe/status" && method === "GET") {
          return jsonResponse({ active: false, started_at_ms: null });
        }
        if (url === "/api/render" && method === "GET") {
          return jsonResponse(emptyRenderState);
        }
        if (
          url === "/api/render/previews/status" &&
          method === "GET"
        ) {
          return jsonResponse({
            active: false,
            completed_panels: 0,
            total_panels: 0,
            started_at_ms: null,
          });
        }
        if (url === "/api/chat/stream" && method === "POST") {
          return stream.response;
        }
        return jsonResponse(
          { error: { code: "not_found", message: "nope" } },
          false,
        );
      },
    );
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);
    const input = (await screen.findByLabelText("Message")) as HTMLTextAreaElement;
    fireEvent.change(input, { target: { value: "Find cuts" } });
    fireEvent.click(screen.getByRole("button", { name: "Send message" }));

    expect(screen.getByText("Find cuts")).toBeTruthy();
    expect(document.querySelector(".message.is-working")).toBeTruthy();
    const chatSection = document.querySelector(
      'section[aria-label="Conversation"]',
    ) as HTMLElement;
    expect(chatSection.hasAttribute("hidden")).toBe(false);

    fireEvent.click(screen.getByRole("button", { name: "Previews" }));
    expect(chatSection.hasAttribute("hidden")).toBe(true);
    expect(screen.getByRole("heading", { name: "Previews" })).toBeTruthy();

    stream.push({ type: "agent_start", member: "Find Agent" });
    stream.push({
      type: "done",
      reply: "Two cuts found.",
      member: "Find Agent",
      state: {},
      duration_ms: 12400,
    });
    stream.close();

    expect(await screen.findByText("Two cuts found.")).toBeTruthy();
    expect(screen.getByText("Worked for 12.4s")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Chat" }));
    expect(chatSection.hasAttribute("hidden")).toBe(false);
    expect(document.body.contains(chatSection)).toBe(true);
    expect(screen.getByText("Two cuts found.")).toBeTruthy();
    expect(document.querySelector(".message.is-working")).toBeNull();
    expect(input).toHaveProperty("disabled", false);
  });

  it("announces the selected tab", async () => {
    stubApi();

    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "Previews" }));

    expect(await screen.findByText("Previews tab selected.")).toBeTruthy();
  });

  it("guards unsaved settings when switching tabs", async () => {
    stubApi();

    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "Settings" }));

    const model = await screen.findByLabelText("OpenRouter model");
    fireEvent.change(model, { target: { value: "new/model" } });

    fireEvent.click(screen.getByRole("button", { name: "Previews" }));
    expect(
      screen.getByRole("dialog", { name: "Discard unsaved settings?" }),
    ).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Keep editing" }));
    expect(screen.getByRole("heading", { name: "Settings" })).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Previews" }));
    fireEvent.click(screen.getByRole("button", { name: "Discard and switch" }));

    expect(screen.getByRole("heading", { name: "Previews" })).toBeTruthy();
  });
});
