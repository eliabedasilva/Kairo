import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import SettingsTab from "./SettingsTab";
import ToastProvider from "../components/ToastProvider";
import {
  defaultSettings,
  jsonResponse,
  settingsResponse,
} from "../test/fixtures";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function stubFetch(
  handler: (url: string, init?: RequestInit) => Response | Promise<Response>,
) {
  const fetchMock = vi.fn(
    async (input: RequestInfo | URL, init?: RequestInit) =>
      handler(String(input), init),
  );
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function settingsStub(overrides: Partial<typeof settingsResponse> = {}) {
  return stubFetch((url, init) => {
    if (url === "/api/settings" && (!init || init.method === undefined)) {
      return jsonResponse({ ...settingsResponse, ...overrides });
    }
    throw new Error(`unexpected ${init?.method ?? "GET"} ${url}`);
  });
}

async function renderLoaded() {
  render(<ToastProvider><SettingsTab /></ToastProvider>);
  await screen.findByLabelText("Local Whisper model");
}

describe("SettingsTab", () => {
  it("loads settings and never renders a stored key", async () => {
    settingsStub();

    render(<ToastProvider><SettingsTab /></ToastProvider>);

    expect(
      (await screen.findByLabelText("Local Whisper model")) as HTMLInputElement,
    ).toHaveProperty("value", "medium");
    expect(
      (screen.getByLabelText("OpenRouter API key") as HTMLInputElement).value,
    ).toBe("");
    expect(
      screen.getByText("Configured in data/settings.json."),
    ).toBeTruthy();
    expect(screen.getAllByText("Not set.").length).toBeGreaterThanOrEqual(2);
    expect(
      (screen.getByLabelText("Google AI Studio API key") as HTMLInputElement)
        .value,
    ).toBe("");
  });

  it("saves the edited form and shows a confirmation", async () => {
    let putBody: Record<string, unknown> | null = null;
    stubFetch((url, init) => {
      if (!init || init.method === undefined) {
        return jsonResponse(settingsResponse);
      }
      putBody = JSON.parse(String(init.body));
      return jsonResponse({
        settings: { ...defaultSettings, render_candidate_count: 3 },
        keys: settingsResponse.keys,
      });
    });

    await renderLoaded();
    fireEvent.change(screen.getByLabelText("Candidate frames per panel"), {
      target: { value: "3" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save settings" }));

    expect(await screen.findByText("Settings saved.")).toBeTruthy();
    expect(putBody).toMatchObject({
      render_candidate_count: 3,
      autonomous_tool_call_limit: 4,
      clear_keys: [],
    });
    expect(putBody).not.toHaveProperty("openrouter_api_key");
  });

  it("saves the autonomous tool call limit and blocks values outside 1 to 10", async () => {
    let putBody: Record<string, unknown> | null = null;
    stubFetch((url, init) => {
      if (!init || init.method === undefined) {
        return jsonResponse(settingsResponse);
      }
      putBody = JSON.parse(String(init.body));
      return jsonResponse({
        ...settingsResponse,
        settings: { ...defaultSettings, autonomous_tool_call_limit: 6 },
      });
    });

    await renderLoaded();
    const input = screen.getByLabelText("Autonomous tool call limit");
    expect((input as HTMLInputElement).value).toBe("4");
    expect(
      screen.getByText(/Maximum coordinator delegations per autonomous turn/),
    ).toBeTruthy();

    fireEvent.change(input, { target: { value: "11" } });
    expect(screen.getByText("Use a whole number from 1 to 10.")).toBeTruthy();
    expect(
      screen.getByRole("button", { name: "Save settings" }),
    ).toHaveProperty("disabled", true);

    fireEvent.change(input, { target: { value: "6" } });
    expect(screen.queryByText("Use a whole number from 1 to 10.")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Save settings" }));

    expect(await screen.findByText("Settings saved.")).toBeTruthy();
    expect(putBody).toMatchObject({ autonomous_tool_call_limit: 6 });
  });

  it("accepts 10 candidate frames and blocks values above it", async () => {
    const fetchMock = settingsStub();

    await renderLoaded();
    const input = screen.getByLabelText("Candidate frames per panel");
    const save = screen.getByRole("button", {
      name: "Save settings",
    }) as HTMLButtonElement;

    fireEvent.change(input, { target: { value: "10" } });
    expect(screen.queryByText("Use a whole number from 1 to 10.")).toBeNull();
    expect(save.disabled).toBe(false);

    fireEvent.change(input, { target: { value: "11" } });
    expect(screen.getByText("Use a whole number from 1 to 10.")).toBeTruthy();
    expect(save.disabled).toBe(true);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("accepts 600 seconds of video and blocks values above it", async () => {
    settingsStub();

    await renderLoaded();
    const input = screen.getByLabelText("Maximum video length (s)");
    const save = screen.getByRole("button", {
      name: "Save settings",
    }) as HTMLButtonElement;

    fireEvent.change(input, { target: { value: "600" } });
    expect(
      screen.queryByText("Use a whole number from 1 to 600."),
    ).toBeNull();
    expect(save.disabled).toBe(false);

    fireEvent.change(input, { target: { value: "601" } });
    expect(screen.getByText("Use a whole number from 1 to 600.")).toBeTruthy();
    expect(save.disabled).toBe(true);
  });

  it("supports the Google AI Studio provider, model, and key", async () => {
    let putBody: Record<string, unknown> | null = null;
    stubFetch((url, init) => {
      if (!init || init.method === undefined) {
        return jsonResponse(settingsResponse);
      }
      putBody = JSON.parse(String(init.body));
      return jsonResponse({
        settings: {
          ...defaultSettings,
          llm_provider: "google",
          google_model: "gemini-test",
        },
        keys: {
          ...settingsResponse.keys,
          google_api_key: { configured: true, source: "settings" },
        },
      });
    });

    await renderLoaded();
    fireEvent.change(document.getElementById("llm_provider") as HTMLElement, {
      target: { value: "google" },
    });
    expect(
      screen.getByText("Google AI Studio needs the Google AI Studio API key."),
    ).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Google AI Studio model"), {
      target: { value: "gemini-test" },
    });
    fireEvent.change(screen.getByLabelText("Google AI Studio API key"), {
      target: { value: "google-draft-key" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save settings" }));

    expect(await screen.findByText("Settings saved.")).toBeTruthy();
    expect(putBody).toMatchObject({
      llm_provider: "google",
      google_model: "gemini-test",
      google_api_key: "google-draft-key",
    });
  });

  it("requires a Google AI Studio model value", async () => {
    settingsStub();

    await renderLoaded();
    fireEvent.change(screen.getByLabelText("Google AI Studio model"), {
      target: { value: "   " },
    });
    expect(screen.getByText("Enter a Google AI Studio model.")).toBeTruthy();
    expect(
      screen.getByRole("button", { name: "Save settings" }),
    ).toHaveProperty("disabled", true);
  });

  it("tests the draft settings and shows both check results", async () => {
    let testBody: Record<string, unknown> | null = null;
    stubFetch((url, init) => {
      if (!init || init.method === undefined) {
        return jsonResponse(settingsResponse);
      }
      if (url === "/api/settings/test" && init.method === "POST") {
        testBody = JSON.parse(String(init.body));
        return jsonResponse({
          llm: { ok: true, message: "openrouter responded." },
          transcription: { ok: false, message: "The Groq API key is not set." },
        });
      }
      throw new Error(`unexpected ${init.method} ${url}`);
    });

    await renderLoaded();
    fireEvent.change(screen.getByLabelText("Groq API key"), {
      target: { value: "draft-key" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Test connection" }));

    expect(await screen.findByText("LLM: openrouter responded.")).toBeTruthy();
    expect(
      screen.getByText("Transcription: The Groq API key is not set."),
    ).toBeTruthy();
    expect(testBody).toMatchObject({ groq_api_key: "draft-key" });
  });

  it("marks a saved key for removal and sends clear_keys", async () => {
    let putBody: Record<string, unknown> | null = null;
    stubFetch((url, init) => {
      if (!init || init.method === undefined) {
        return jsonResponse(settingsResponse);
      }
      putBody = JSON.parse(String(init.body));
      return jsonResponse({
        settings: defaultSettings,
        keys: {
          openrouter_api_key: { configured: false, source: null },
          groq_api_key: { configured: false, source: null },
        },
      });
    });

    await renderLoaded();
    fireEvent.click(screen.getByRole("button", { name: "Clear saved key" }));

    expect(
      screen.getByText("The saved key will be removed when you save."),
    ).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Save settings" }));

    expect(await screen.findByText("Settings saved.")).toBeTruthy();
    await waitFor(() => {
      expect(putBody).toMatchObject({ clear_keys: ["openrouter_api_key"] });
    });
    expect(screen.getAllByText("Not set.").length).toBeGreaterThan(0);
  });

  it("does not offer to clear a key that comes from .env", async () => {
    stubFetch(() =>
      jsonResponse({
        settings: defaultSettings,
        keys: {
          openrouter_api_key: { configured: true, source: "env" },
          groq_api_key: { configured: false, source: null },
        },
      }),
    );

    render(<ToastProvider><SettingsTab /></ToastProvider>);
    await screen.findByLabelText("Local Whisper model");

    expect(screen.getByText(/Configured from \.env/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Clear saved key" })).toBeNull();
  });

  it("shows a load error with a retry action", async () => {
    stubFetch(() =>
      jsonResponse(
        { error: { code: "internal_error", message: "Settings failed." } },
        false,
      ),
    );

    render(<ToastProvider><SettingsTab /></ToastProvider>);

    expect((await screen.findByRole("alert")).textContent).toContain(
      "Settings failed.",
    );
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
  });

  it("marks unsaved changes and clears the badge after saving", async () => {
    stubFetch((url, init) => {
      if (!init || init.method === undefined) {
        return jsonResponse(settingsResponse);
      }
      return jsonResponse(settingsResponse);
    });

    await renderLoaded();
    expect(screen.queryByText("Unsaved changes")).toBeNull();

    fireEvent.change(screen.getByLabelText("OpenRouter model"), {
      target: { value: "new/model" },
    });
    expect(screen.getByText("Unsaved changes")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
    expect(await screen.findByText("Settings saved.")).toBeTruthy();
    expect(screen.queryByText("Unsaved changes")).toBeNull();
  });

  it("only guards the window close while the form is dirty", async () => {
    settingsStub();

    await renderLoaded();
    const clean = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(clean);
    expect(clean.defaultPrevented).toBe(false);

    fireEvent.change(screen.getByLabelText("Language"), {
      target: { value: "pt" },
    });
    const dirty = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(dirty);
    expect(dirty.defaultPrevented).toBe(true);
  });

  it("clears the connection results when the form changes", async () => {
    stubFetch((url, init) => {
      if (!init || init.method === undefined) {
        return jsonResponse(settingsResponse);
      }
      if (url === "/api/settings/test" && init.method === "POST") {
        return jsonResponse({
          llm: { ok: true, message: "openrouter responded." },
          transcription: { ok: true, message: "Groq is configured." },
        });
      }
      throw new Error(`unexpected ${init?.method} ${url}`);
    });

    await renderLoaded();
    fireEvent.click(screen.getByRole("button", { name: "Test connection" }));
    expect(await screen.findByText("LLM: openrouter responded.")).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Language"), {
      target: { value: "pt" },
    });

    expect(screen.queryByText(/LLM:/)).toBeNull();
  });
});
