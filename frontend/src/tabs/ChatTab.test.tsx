import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ChatHistoryResponse, RunState } from "../api";
import {
  chatHistory,
  emptyState,
  jsonResponse,
  readyState,
  storedState,
  videoOnlyState,
} from "../test/fixtures";
import ChatTab from "./ChatTab";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

type Responder = (
  url: string,
  init?: RequestInit,
) => Response | undefined | Promise<Response>;

function stubFetch(responder: Responder) {
  const fetchMock = vi.fn(
    async (input: RequestInfo | URL, init?: RequestInit) => {
      const result = await responder(String(input), init);
      if (!result) {
        throw new Error(`unexpected ${init?.method ?? "GET"} ${String(input)}`);
      }
      return result;
    },
  );
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function baseResponder(state: RunState): Responder {
  return (url, init) => {
    const method = init?.method ?? "GET";
    if (url === "/api/state" && method === "GET") {
      return jsonResponse(state);
    }
    if (url === "/api/chat" && method === "GET") {
      return jsonResponse({ messages: [] });
    }
    return undefined;
  };
}

function chooseFile(container: HTMLElement, name = "clip.mp4") {
  const input = container.querySelector(
    'input[type="file"]',
  ) as HTMLInputElement;
  fireEvent.change(input, {
    target: { files: [new File(["video"], name, { type: "video/mp4" })] },
  });
}

describe("ChatTab", () => {
  it("shows the simple start screen with stored actions disabled", async () => {
    stubFetch(baseResponder(emptyState));

    render(<ChatTab />);

    expect(
      await screen.findByText("Choose a file or drag it here"),
    ).toBeTruthy();
    expect(
      screen.getByRole("button", { name: "Use Video and Transcript Stored" }),
    ).toHaveProperty("disabled", true);
    expect(
      screen.getByText("Upload a video to reuse it in a new chat later."),
    ).toBeTruthy();
    expect(screen.queryByLabelText("Message")).toBeNull();
  });

  it("confirms the upload, transcribes, and starts the chat", async () => {
    let current: RunState = emptyState;
    const calls: string[] = [];
    stubFetch((url, init) => {
      const method = init?.method ?? "GET";
      if (url === "/api/state" && method === "GET") {
        return jsonResponse(current);
      }
      if (url === "/api/chat" && method === "GET") {
        return jsonResponse({ messages: [] });
      }
      if (url === "/api/video" && method === "POST") {
        calls.push("video");
        const form = init?.body as FormData;
        expect(form.get("replace")).toBe("false");
        expect(form.get("file")).toBeInstanceOf(File);
        current = videoOnlyState;
        return jsonResponse({
          video: "data/videos/current.mp4",
          state: current,
        });
      }
      if (url === "/api/transcribe" && method === "POST") {
        calls.push("transcribe");
        current = storedState;
        return jsonResponse({
          transcript: "data/transcripts/transcript.json",
          state: current,
        });
      }
      if (url === "/api/chat/start" && method === "POST") {
        calls.push("start");
        current = readyState;
        return jsonResponse({ state: current });
      }
      return undefined;
    });

    const { container } = render(<ChatTab />);
    await screen.findByText("Choose a file or drag it here");

    chooseFile(container);

    const dialog = screen.getByRole("dialog", {
      name: "Save this video and start transcription?",
    });
    expect(calls).toEqual([]);
    fireEvent.click(
      within(dialog).getByRole("button", { name: "Save and transcribe" }),
    );

    expect(await screen.findByLabelText("Message")).toBeTruthy();
    expect(calls).toEqual(["video", "transcribe", "start"]);
    expect(screen.queryByText("Choose a file or drag it here")).toBeNull();
  });

  it("does nothing when the upload confirmation is cancelled", async () => {
    const fetchMock = stubFetch(baseResponder(emptyState));
    const { container } = render(<ChatTab />);
    await screen.findByText("Choose a file or drag it here");

    chooseFile(container);
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));

    expect(screen.queryByRole("dialog")).toBeNull();
    expect(
      fetchMock.mock.calls.some(([url]) => String(url) === "/api/video"),
    ).toBe(false);
  });

  it("warns before replacing the stored video", async () => {
    let replaceValue: FormDataEntryValue | null = null;
    stubFetch((url, init) => {
      const method = init?.method ?? "GET";
      if (url === "/api/state" && method === "GET") {
        return jsonResponse(videoOnlyState);
      }
      if (url === "/api/chat" && method === "GET") {
        return jsonResponse({ messages: [] });
      }
      if (url === "/api/video" && method === "POST") {
        replaceValue = (init?.body as FormData).get("replace");
        return jsonResponse({
          video: "data/videos/current.mp4",
          state: videoOnlyState,
        });
      }
      if (url === "/api/transcribe" && method === "POST") {
        return jsonResponse({
          transcript: "data/transcripts/transcript.json",
          state: storedState,
        });
      }
      if (url === "/api/chat/start" && method === "POST") {
        return jsonResponse({ state: readyState });
      }
      return undefined;
    });

    const { container } = render(<ChatTab />);
    await screen.findByText("Choose a file or drag it here");

    chooseFile(container, "other.mov");

    const dialog = screen.getByRole("dialog", {
      name: "Save this video and start transcription?",
    });
    expect(dialog.textContent).toContain("replaces the current video");
    fireEvent.click(
      within(dialog).getByRole("button", { name: "Save and transcribe" }),
    );

    await waitFor(() => {
      expect(replaceValue).toBe("true");
    });
  });

  it("keeps the uploaded video and offers a retry when transcription fails", async () => {
    let current: RunState = emptyState;
    let failTranscription = true;
    stubFetch((url, init) => {
      const method = init?.method ?? "GET";
      if (url === "/api/state" && method === "GET") {
        return jsonResponse(current);
      }
      if (url === "/api/chat" && method === "GET") {
        return jsonResponse({ messages: [] });
      }
      if (url === "/api/video" && method === "POST") {
        current = videoOnlyState;
        return jsonResponse({
          video: "data/videos/current.mp4",
          state: current,
        });
      }
      if (url === "/api/transcribe" && method === "POST") {
        if (failTranscription) {
          return jsonResponse(
            {
              error: {
                code: "transcription_failed",
                message: "Transcription failed. Check the provider settings.",
              },
            },
            false,
          );
        }
        current = storedState;
        return jsonResponse({
          transcript: "data/transcripts/transcript.json",
          state: current,
        });
      }
      if (url === "/api/chat/start" && method === "POST") {
        current = readyState;
        return jsonResponse({ state: current });
      }
      return undefined;
    });

    const { container } = render(<ChatTab />);
    await screen.findByText("Choose a file or drag it here");
    chooseFile(container);
    fireEvent.click(
      within(screen.getByRole("dialog")).getByRole("button", {
        name: "Save and transcribe",
      }),
    );

    expect(await screen.findByRole("alert")).toHaveProperty(
      "textContent",
      "Transcription failed. Check the provider settings.",
    );
    expect(screen.getByRole("button", { name: "Transcribe video" })).toBeTruthy();
    expect(screen.queryByLabelText("Message")).toBeNull();

    failTranscription = false;
    fireEvent.click(screen.getByRole("button", { name: "Transcribe video" }));

    expect(await screen.findByLabelText("Message")).toBeTruthy();
  });

  it("starts a new chat from the stored video and transcript", async () => {
    let current: RunState = storedState;
    const calls: string[] = [];
    stubFetch((url, init) => {
      const method = init?.method ?? "GET";
      if (url === "/api/state" && method === "GET") {
        return jsonResponse(current);
      }
      if (url === "/api/chat" && method === "GET") {
        return jsonResponse({ messages: [] });
      }
      if (url === "/api/chat/start" && method === "POST") {
        calls.push("start");
        current = readyState;
        return jsonResponse({ state: current });
      }
      return undefined;
    });

    render(<ChatTab />);
    const stored = await screen.findByRole("button", {
      name: "Use Video and Transcript Stored",
    });
    expect(stored).toHaveProperty("disabled", false);

    fireEvent.click(stored);

    expect(await screen.findByLabelText("Message")).toBeTruthy();
    expect(calls).toEqual(["start"]);
  });

  it("re-transcribes from the start screen and restarts the chat", async () => {
    let current: RunState = storedState;
    let forceSeen = false;
    stubFetch((url, init) => {
      const method = init?.method ?? "GET";
      if (url === "/api/state" && method === "GET") {
        return jsonResponse(current);
      }
      if (url === "/api/chat" && method === "GET") {
        return jsonResponse({ messages: [] });
      }
      if (url.startsWith("/api/transcribe") && method === "POST") {
        forceSeen = url.includes("force=true");
        current = storedState;
        return jsonResponse({
          transcript: "data/transcripts/transcript.json",
          state: current,
        });
      }
      if (url === "/api/chat/start" && method === "POST") {
        current = readyState;
        return jsonResponse({ state: current });
      }
      return undefined;
    });

    render(<ChatTab />);
    fireEvent.click(
      await screen.findByRole("button", {
        name: "Transcribe stored video again",
      }),
    );
    const dialog = screen.getByRole("dialog", {
      name: "Transcribe the stored video again?",
    });
    fireEvent.click(
      within(dialog).getByRole("button", { name: "Transcribe again" }),
    );

    expect(await screen.findByLabelText("Message")).toBeTruthy();
    expect(forceSeen).toBe(true);
  });

  it("renders markdown replies with links and lists", async () => {
    const history: ChatHistoryResponse = {
      messages: [
        {
          role: "assistant",
          content:
            "**Bold answer**\n\n- first cut\n- second cut\n\n[Open docs](https://example.com)",
          created_at: null,
        },
      ],
    };
    stubFetch((url, init) => {
      const method = init?.method ?? "GET";
      if (url === "/api/state" && method === "GET") {
        return jsonResponse(readyState);
      }
      if (url === "/api/chat" && method === "GET") {
        return jsonResponse(history);
      }
      return undefined;
    });

    render(<ChatTab />);

    const bold = await screen.findByText("Bold answer");
    expect(bold.tagName).toBe("STRONG");
    const markdown = document.querySelector(".message-markdown") as HTMLElement;
    expect(within(markdown).getAllByRole("listitem")).toHaveLength(2);
    const link = screen.getByRole("link", { name: "Open docs" });
    expect(link.getAttribute("href")).toBe("https://example.com");
    expect(link.getAttribute("target")).toBe("_blank");
  });

  it("loads the persisted conversation when the chat is started", async () => {
    stubFetch((url, init) => {
      const method = init?.method ?? "GET";
      if (url === "/api/state" && method === "GET") {
        return jsonResponse(readyState);
      }
      if (url === "/api/chat" && method === "GET") {
        return jsonResponse(chatHistory);
      }
      return undefined;
    });

    render(<ChatTab />);

    expect(await screen.findByText("Review the transcript")).toBeTruthy();
    expect(screen.getByText("I found three deletions.")).toBeTruthy();
  });

  it("sends a message, shows the pending bubble, then the reply", async () => {
    let resolveChat: ((response: Response) => void) | undefined;
    let sentMessage: string | null = null;
    stubFetch((url, init) => {
      const method = init?.method ?? "GET";
      if (url === "/api/state" && method === "GET") {
        return jsonResponse(readyState);
      }
      if (url === "/api/chat" && method === "GET") {
        return jsonResponse({ messages: [] });
      }
      if (url === "/api/chat" && method === "POST") {
        sentMessage = JSON.parse(String(init?.body)).message;
        return new Promise<Response>((resolve) => {
          resolveChat = resolve;
        });
      }
      return undefined;
    });

    render(<ChatTab />);
    const input = (await screen.findByLabelText("Message")) as HTMLTextAreaElement;

    fireEvent.change(input, { target: { value: "Find cuts" } });
    fireEvent.click(screen.getByRole("button", { name: "Send message" }));

    expect(screen.getByText("Thinking…")).toBeTruthy();
    expect(screen.getByText("Find cuts")).toBeTruthy();
    expect(sentMessage).toBe("Find cuts");

    resolveChat!(
      jsonResponse({
        reply: "Two **cuts** found.",
        member: "Find Agent",
        state: {},
      }),
    );

    const bold = await screen.findByText("cuts");
    expect(bold.tagName).toBe("STRONG");
    expect(screen.getByText("Find Agent")).toBeTruthy();
    expect(screen.queryByText("Thinking…")).toBeNull();
    expect(input.value).toBe("");
  });

  it("keeps the draft and shows a banner when the turn fails", async () => {
    stubFetch((url, init) => {
      const method = init?.method ?? "GET";
      if (url === "/api/state" && method === "GET") {
        return jsonResponse(readyState);
      }
      if (url === "/api/chat" && method === "GET") {
        return jsonResponse({ messages: [] });
      }
      if (url === "/api/chat" && method === "POST") {
        return jsonResponse(
          {
            error: {
              code: "provider_error",
              message: "The chat provider failed. Check Settings and try again.",
            },
          },
          false,
        );
      }
      return undefined;
    });

    render(<ChatTab />);
    const input = (await screen.findByLabelText("Message")) as HTMLTextAreaElement;

    fireEvent.change(input, { target: { value: "Find cuts" } });
    fireEvent.click(screen.getByRole("button", { name: "Send message" }));

    expect(await screen.findByRole("alert")).toHaveProperty(
      "textContent",
      "The chat provider failed. Check Settings and try again.",
    );
    expect(input.value).toBe("Find cuts");
    expect(screen.queryByText("Thinking…")).toBeNull();
  });

  it("shows a load error with a retry action", async () => {
    stubFetch(() =>
      jsonResponse(
        { error: { code: "internal_error", message: "State failed." } },
        false,
      ),
    );

    render(<ChatTab />);

    expect(await screen.findByRole("alert")).toHaveProperty(
      "textContent",
      "State failed.",
    );
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
  });
});
