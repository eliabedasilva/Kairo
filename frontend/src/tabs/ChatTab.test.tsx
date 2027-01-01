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
import ToastProvider from "../components/ToastProvider";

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
    if (url === "/api/chat/stream" && method === "POST") {
      return jsonResponse(
        { error: { code: "busy", message: "Stream unavailable." } },
        false,
      );
    }
    return undefined;
  };
}

type StreamStep =
  | { kind: "chunk"; value: Uint8Array }
  | { kind: "done" }
  | { kind: "error"; error: unknown };

function manualStreamResponse() {
  const encoder = new TextEncoder();
  const queue: Array<
    () => Promise<{ done: boolean; value?: Uint8Array }>
  > = [];
  let waiting: {
    resolve: (result: { done: boolean; value?: Uint8Array }) => void;
    reject: (error: unknown) => void;
  } | null = null;

  function deliver(step: StreamStep) {
    if (step.kind === "done") {
      if (waiting) {
        const pending = waiting;
        waiting = null;
        pending.resolve({ done: true });
      } else {
        queue.push(() => Promise.resolve({ done: true }));
      }
      return;
    }
    if (step.kind === "error") {
      if (waiting) {
        const pending = waiting;
        waiting = null;
        pending.reject(step.error);
      } else {
        queue.push(() => Promise.reject(step.error));
      }
      return;
    }
    if (waiting) {
      const pending = waiting;
      waiting = null;
      pending.resolve({ done: false, value: step.value });
    } else {
      queue.push(() => Promise.resolve({ done: false, value: step.value }));
    }
  }

  const reader = {
    read: () => {
      const next = queue.shift();
      if (next) {
        return next();
      }
      return new Promise<{ done: boolean; value?: Uint8Array }>(
        (resolve, reject) => {
          waiting = { resolve, reject };
        },
      );
    },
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
        kind: "chunk",
        value: encoder.encode(`${JSON.stringify(event)}\n`),
      });
    },
    close() {
      deliver({ kind: "done" });
    },
    fail(error: unknown = new Error("connection lost")) {
      deliver({ kind: "error", error });
    },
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

    const { container } = render(
      <ToastProvider>
        <ChatTab />
      </ToastProvider>,
    );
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
    expect(
      screen.getByText(
        "Video saved. Transcript ready (12 segments). Chat started.",
      ),
    ).toBeTruthy();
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

    expect((await screen.findByRole("alert")).textContent).toContain(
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
    const startBodies: Array<{ language?: string }> = [];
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
        startBodies.push(JSON.parse(String(init?.body ?? "{}")));
        current = readyState;
        return jsonResponse({ state: current });
      }
      return undefined;
    });

    render(
      <ToastProvider>
        <ChatTab />
      </ToastProvider>,
    );
    const stored = await screen.findByRole("button", {
      name: "Use Video and Transcript Stored",
    });
    expect(stored).toHaveProperty("disabled", false);

    fireEvent.click(stored);

    expect(await screen.findByLabelText("Message")).toBeTruthy();
    expect(calls).toEqual(["start"]);
    expect(startBodies[0]?.language).toBe(navigator.language);
    expect(screen.queryByText(/Transcript ready/)).toBeNull();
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

  it("reattaches to transcription progress after a reload and refreshes when it finishes", async () => {
    let statusCalls = 0;
    let finished = false;
    stubFetch((url, init) => {
      const method = init?.method ?? "GET";
      if (url === "/api/state" && method === "GET") {
        return jsonResponse(finished ? storedState : videoOnlyState);
      }
      if (url === "/api/transcribe/status" && method === "GET") {
        statusCalls += 1;
        if (statusCalls === 1) {
          return jsonResponse({
            active: true,
            started_at_ms: Date.now() - 65_000,
          });
        }
        finished = true;
        return jsonResponse({ active: false, started_at_ms: null });
      }
      return undefined;
    });

    render(
      <ToastProvider>
        <ChatTab />
      </ToastProvider>,
    );

    expect(
      await screen.findByText("A transcription is already running."),
    ).toBeTruthy();
    await waitFor(() => {
      expect(screen.getByText("1:05 elapsed")).toBeTruthy();
    });
    expect(
      screen.getByRole("button", { name: "Transcribing…" }),
    ).toHaveProperty("disabled", true);
    expect(
      screen.getByRole("button", { name: "Use Video and Transcript Stored" }),
    ).toHaveProperty("disabled", true);

    await waitFor(
      () => {
        expect(
          screen.getByRole("button", {
            name: "Use Video and Transcript Stored",
          }),
        ).toHaveProperty("disabled", false);
      },
      { timeout: 2_500 },
    );
    expect(
      screen.queryByText("A transcription is already running."),
    ).toBeNull();
    expect(
      await screen.findByText("Transcript ready (12 segments)."),
    ).toBeTruthy();
  });

  it("attaches to a running transcription instead of showing a busy error", async () => {
    let postTried = false;
    stubFetch((url, init) => {
      const method = init?.method ?? "GET";
      if (url === "/api/state" && method === "GET") {
        return jsonResponse(videoOnlyState);
      }
      if (url === "/api/transcribe/status" && method === "GET") {
        return jsonResponse(
          postTried
            ? { active: true, started_at_ms: Date.now() - 12_000 }
            : { active: false, started_at_ms: null },
        );
      }
      if (url === "/api/transcribe" && method === "POST") {
        postTried = true;
        return jsonResponse(
          {
            error: {
              code: "busy",
              message: "Another run operation is in progress.",
            },
          },
          false,
        );
      }
      return undefined;
    });

    render(
      <ToastProvider>
        <ChatTab />
      </ToastProvider>,
    );
    fireEvent.click(
      await screen.findByRole("button", { name: "Transcribe video" }),
    );

    expect(
      await screen.findByText("A transcription is already running."),
    ).toBeTruthy();
    expect(
      screen.getByRole("button", { name: "Transcribing…" }),
    ).toHaveProperty("disabled", true);
    expect(screen.queryByRole("alert")).toBeNull();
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

  it("wraps markdown tables in the scroll container", async () => {
    const history: ChatHistoryResponse = {
      messages: [
        {
          role: "assistant",
          content:
            "| Segment | Text |\n| --- | --- |\n| 1 | Hello |\n| 2 | World |",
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

    const table = await screen.findByRole("table");
    const wrapper = table.parentElement;
    expect(wrapper?.classList.contains("table-scroll")).toBe(true);
    expect(wrapper?.querySelectorAll("table")).toHaveLength(1);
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

    const thinking = screen.getByText(/Thinking…/);
    const pending = thinking.closest("li");
    expect(pending?.getAttribute("data-agent")).toBe("team");
    expect(pending?.querySelector(".agent-avatar.is-working")).toBeTruthy();
    expect(pending?.querySelector(".agent-avatar-sheen")).toBeTruthy();
    expect(pending?.querySelectorAll(".agent-wave > span")).toHaveLength(3);
    expect(screen.getByText("Find cuts")).toBeTruthy();
    await waitFor(() => {
      expect(sentMessage).toBe("Find cuts");
    });

    resolveChat!(
      jsonResponse({
        reply: "Two **cuts** found.",
        member: "Find Agent",
        state: {},
      }),
    );

    const bold = await screen.findByText("cuts");
    expect(bold.tagName).toBe("STRONG");
    const author = screen.getByText("Find Agent");
    const reply = author.closest("li");
    expect(author.closest(".message-header")).toBeTruthy();
    expect(reply?.getAttribute("data-agent")).toBe("find");
    expect(reply?.querySelector(".agent-avatar")).toBeTruthy();
    expect(reply?.querySelector(".agent-avatar.is-working")).toBeNull();
    expect(reply?.querySelector(".agent-wave")).toBeNull();
    expect(screen.queryByText(/Thinking…/)).toBeNull();
    expect(input.value).toBe("");
  });

  it("colors persisted assistant messages by their agent member", async () => {
    stubFetch((url, init) => {
      const method = init?.method ?? "GET";
      if (url === "/api/state" && method === "GET") {
        return jsonResponse(readyState);
      }
      if (url === "/api/chat" && method === "GET") {
        return jsonResponse({
          messages: [
            { role: "user", content: "Review panels", created_at: 1 },
            {
              role: "assistant",
              content: "Panels confirmed.",
              created_at: 1,
              member: "Panels Agent",
            },
          ],
        });
      }
      return undefined;
    });

    render(
      <ToastProvider>
        <ChatTab />
      </ToastProvider>,
    );

    const author = await screen.findByText("Panels Agent");
    expect(author.closest("li")?.getAttribute("data-agent")).toBe("panels");
    expect(
      author.closest("li")?.querySelector(".agent-avatar")?.getAttribute("data-agent"),
    ).toBe("panels");
  });

  it("keeps the draft and shows a banner when the turn fails", async () => {
    const fetchMock = stubFetch((url, init) => {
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
    const onOpenSettings = vi.fn();

    render(<ChatTab onOpenSettings={onOpenSettings} />);
    const input = (await screen.findByLabelText("Message")) as HTMLTextAreaElement;

    fireEvent.change(input, { target: { value: "Find cuts" } });
    fireEvent.click(screen.getByRole("button", { name: "Send message" }));

    expect((await screen.findByRole("alert")).textContent).toContain(
      "The chat provider failed. Check Settings and try again.",
    );
    expect(input.value).toBe("Find cuts");
    expect(screen.queryByText(/Thinking…/)).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Open Settings" }));
    expect(onOpenSettings).toHaveBeenCalledOnce();

    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => {
      expect(
        fetchMock.mock.calls.filter(
          ([url, init]) => String(url) === "/api/chat" && init?.method === "POST",
        ),
      ).toHaveLength(2);
    });
  });

  it("shows a load error with a retry action", async () => {
    stubFetch(() =>
      jsonResponse(
        { error: { code: "internal_error", message: "State failed." } },
        false,
      ),
    );

    render(<ChatTab />);

    expect((await screen.findByRole("alert")).textContent).toContain(
      "State failed.",
    );
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
  });

  it("shows the blocking steps while a save and transcription runs", async () => {
    let resolveTranscribe: ((response: Response) => void) | undefined;
    let current: RunState = emptyState;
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
        return new Promise<Response>((resolve) => {
          resolveTranscribe = resolve;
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

    const dialog = screen.getByRole("dialog");
    const summary = await within(dialog).findByRole("status");
    expect(summary.textContent).toBe("Transcribing");
    expect(within(dialog).getByText("Saving video")).toBeTruthy();

    resolveTranscribe!(
      jsonResponse({
        transcript: "data/transcripts/transcript.json",
        state: storedState,
      }),
    );

    expect(await screen.findByLabelText("Message")).toBeTruthy();
  });

  it("shows an Open Previews action on the latest assistant message once panels are finalized", async () => {
    const onOpenPreviews = vi.fn();
    stubFetch((url, init) => {
      const method = init?.method ?? "GET";
      if (url === "/api/state" && method === "GET") {
        return jsonResponse(readyState);
      }
      if (url === "/api/chat" && method === "GET") {
        return jsonResponse({
          messages: [
            { role: "user", content: "Confirm panels", created_at: 1 },
            {
              role: "assistant",
              content: "Panels finalized. Open the Previews tab.",
              created_at: 2,
            },
          ],
        });
      }
      return undefined;
    });

    render(<ChatTab onOpenPreviews={onOpenPreviews} />);

    const button = await screen.findByRole("button", {
      name: "Open Previews",
    });
    expect(
      screen.getAllByRole("button", { name: "Open Previews" }),
    ).toHaveLength(1);
    fireEvent.click(button);
    expect(onOpenPreviews).toHaveBeenCalledOnce();
  });

  it("hides the Open Previews action before panels are finalized", async () => {
    const withoutPanels: RunState = {
      ...readyState,
      panels: { finalized: 0, cut_ids: [] },
    };
    stubFetch((url, init) => {
      const method = init?.method ?? "GET";
      if (url === "/api/state" && method === "GET") {
        return jsonResponse(withoutPanels);
      }
      if (url === "/api/chat" && method === "GET") {
        return jsonResponse({
          messages: [
            {
              role: "assistant",
              content: "Panels proposed.",
              created_at: 2,
            },
          ],
        });
      }
      return undefined;
    });

    render(<ChatTab onOpenPreviews={vi.fn()} />);

    expect(await screen.findByText("Panels proposed.")).toBeTruthy();
    expect(
      screen.queryByRole("button", { name: "Open Previews" }),
    ).toBeNull();
  });

  it("streams the active agent into the pending header and shows the reply duration", async () => {
    const stream = manualStreamResponse();
    let syncPosts = 0;
    stubFetch((url, init) => {
      const method = init?.method ?? "GET";
      if (url === "/api/state" && method === "GET") {
        return jsonResponse(readyState);
      }
      if (url === "/api/chat" && method === "GET") {
        return jsonResponse({ messages: [] });
      }
      if (url === "/api/chat/stream" && method === "POST") {
        return stream.response;
      }
      if (url === "/api/chat" && method === "POST") {
        syncPosts += 1;
        return jsonResponse({
          reply: "sync reply",
          member: "Find Agent",
          state: {},
          duration_ms: 1,
        });
      }
      return undefined;
    });

    render(<ChatTab />);
    const input = (await screen.findByLabelText("Message")) as HTMLTextAreaElement;
    fireEvent.change(input, { target: { value: "Find cuts" } });
    fireEvent.click(screen.getByRole("button", { name: "Send message" }));

    expect(
      screen.getByText(/Thinking…/).closest("li")?.getAttribute("data-agent"),
    ).toBe("team");

    stream.push({ type: "agent_start", member: "Kairo Team" });
    stream.push({ type: "agent_end", member: "Kairo Team" });
    stream.push({ type: "agent_start", member: "Find Agent" });

    await waitFor(() => {
      const working = screen
        .getByText(/Thinking…/)
        .closest("li") as HTMLElement | null;
      expect(working?.getAttribute("data-agent")).toBe("find");
      expect(working?.querySelector(".message-author")?.textContent).toBe(
        "Find Agent",
      );
      expect(
        working
          ?.querySelector(".agent-avatar.is-working")
          ?.getAttribute("data-agent"),
      ).toBe("find");
      expect(working?.querySelector(".agent-avatar-sheen")).toBeTruthy();
      expect(
        working?.querySelector(".agent-wave")?.getAttribute("data-agent"),
      ).toBe("find");
    });

    stream.push({ type: "agent_start", member: "Panels Agent" });
    await waitFor(() => {
      expect(
        screen
          .getByText(/Thinking…/)
          .closest("li")
          ?.getAttribute("data-agent"),
      ).toBe("panels");
    });

    stream.push({
      type: "done",
      reply: "Two **cuts** found.",
      member: "Find Agent",
      state: {},
      duration_ms: 12400,
    });
    stream.close();

    const bold = await screen.findByText("cuts");
    expect(bold.tagName).toBe("STRONG");
    expect(screen.queryByText(/Thinking…/)).toBeNull();
    const replyItem = screen.getByText("Find Agent").closest("li");
    expect(replyItem?.getAttribute("data-agent")).toBe("find");
    expect(
      replyItem?.querySelector(".message-worked")?.textContent,
    ).toBe("Worked for 12.4s");
    expect(syncPosts).toBe(0);
  });

  it("falls back to the sync chat endpoint when the stream fails before the first event", async () => {
    let streamPosts = 0;
    let syncPosts = 0;
    stubFetch((url, init) => {
      const method = init?.method ?? "GET";
      if (url === "/api/state" && method === "GET") {
        return jsonResponse(readyState);
      }
      if (url === "/api/chat" && method === "GET") {
        return jsonResponse({ messages: [] });
      }
      if (url === "/api/chat/stream" && method === "POST") {
        streamPosts += 1;
        return jsonResponse(
          { error: { code: "busy", message: "Stream unavailable." } },
          false,
        );
      }
      if (url === "/api/chat" && method === "POST") {
        syncPosts += 1;
        return jsonResponse({
          reply: "Sync reply.",
          member: "Panels Agent",
          state: {},
          duration_ms: 65000,
        });
      }
      return undefined;
    });

    render(<ChatTab />);
    const input = (await screen.findByLabelText("Message")) as HTMLTextAreaElement;
    fireEvent.change(input, { target: { value: "Confirm panels" } });
    fireEvent.click(screen.getByRole("button", { name: "Send message" }));

    expect(await screen.findByText("Sync reply.")).toBeTruthy();
    expect(streamPosts).toBe(1);
    expect(syncPosts).toBe(1);
    expect(screen.getByText("Worked for 1m 05s")).toBeTruthy();
    expect(
      screen.getByText("Panels Agent").closest("li")?.getAttribute("data-agent"),
    ).toBe("panels");
  });

  it("shows an error and reloads history without retrying when the stream fails after events", async () => {
    const stream = manualStreamResponse();
    let syncPosts = 0;
    let stateCalls = 0;
    let historyCalls = 0;
    let persisted = false;
    stubFetch((url, init) => {
      const method = init?.method ?? "GET";
      if (url === "/api/state" && method === "GET") {
        stateCalls += 1;
        return jsonResponse(readyState);
      }
      if (url === "/api/chat" && method === "GET") {
        historyCalls += 1;
        return jsonResponse({
          messages: persisted
            ? [
                {
                  role: "assistant",
                  content: "Persisted answer.",
                  created_at: 2,
                  member: "Find Agent",
                  duration_ms: 12400,
                },
              ]
            : [],
        });
      }
      if (url === "/api/chat/stream" && method === "POST") {
        return stream.response;
      }
      if (url === "/api/chat" && method === "POST") {
        syncPosts += 1;
        return jsonResponse({
          reply: "should not retry",
          member: "Find Agent",
          state: {},
          duration_ms: 1,
        });
      }
      return undefined;
    });

    render(<ChatTab />);
    const input = (await screen.findByLabelText("Message")) as HTMLTextAreaElement;
    fireEvent.change(input, { target: { value: "Find cuts" } });
    fireEvent.click(screen.getByRole("button", { name: "Send message" }));

    stream.push({ type: "agent_start", member: "Find Agent" });
    await waitFor(() => {
      expect(
        screen
          .getByText(/Thinking…/)
          .closest("li")
          ?.getAttribute("data-agent"),
      ).toBe("find");
    });

    persisted = true;
    stream.push({
      type: "error",
      code: "provider_error",
      message: "The chat provider failed. Check Settings and try again.",
    });

    expect((await screen.findByRole("alert")).textContent).toContain(
      "The chat provider failed. Check Settings and try again.",
    );
    expect(await screen.findByText("Persisted answer.")).toBeTruthy();
    expect(screen.getByText("Worked for 12.4s")).toBeTruthy();
    expect(syncPosts).toBe(0);
    expect(stateCalls).toBe(2);
    expect(historyCalls).toBe(2);
    expect(input.value).toBe("Find cuts");
    expect(screen.queryByText(/Thinking…/)).toBeNull();
  });

  it("does not retry when the stream connection drops after events start", async () => {
    const stream = manualStreamResponse();
    let syncPosts = 0;
    let historyCalls = 0;
    stubFetch((url, init) => {
      const method = init?.method ?? "GET";
      if (url === "/api/state" && method === "GET") {
        return jsonResponse(readyState);
      }
      if (url === "/api/chat" && method === "GET") {
        historyCalls += 1;
        return jsonResponse({ messages: [] });
      }
      if (url === "/api/chat/stream" && method === "POST") {
        return stream.response;
      }
      if (url === "/api/chat" && method === "POST") {
        syncPosts += 1;
        return jsonResponse({
          reply: "should not retry",
          member: "Find Agent",
          state: {},
          duration_ms: 1,
        });
      }
      return undefined;
    });

    render(<ChatTab />);
    const input = (await screen.findByLabelText("Message")) as HTMLTextAreaElement;
    fireEvent.change(input, { target: { value: "Find cuts" } });
    fireEvent.click(screen.getByRole("button", { name: "Send message" }));

    stream.push({ type: "agent_start", member: "Find Agent" });
    await waitFor(() => {
      expect(
        screen
          .getByText(/Thinking…/)
          .closest("li")
          ?.getAttribute("data-agent"),
      ).toBe("find");
    });
    stream.fail();

    expect((await screen.findByRole("alert")).textContent).toContain(
      "The chat stream was interrupted. Try again.",
    );
    await waitFor(() => {
      expect(historyCalls).toBe(2);
    });
    expect(syncPosts).toBe(0);
    expect(screen.queryByText(/Thinking…/)).toBeNull();
  });

  it("shows the persisted worked-for footer and omits it when duration is absent", async () => {
    stubFetch((url, init) => {
      const method = init?.method ?? "GET";
      if (url === "/api/state" && method === "GET") {
        return jsonResponse(readyState);
      }
      if (url === "/api/chat" && method === "GET") {
        return jsonResponse({
          messages: [
            { role: "assistant", content: "Opening message", created_at: 1 },
            { role: "user", content: "Find cuts", created_at: 2 },
            {
              role: "assistant",
              content: "Done.",
              created_at: 3,
              member: "Find Agent",
              duration_ms: 65000,
            },
          ],
        });
      }
      return undefined;
    });

    render(<ChatTab />);

    expect(await screen.findByText("Done.")).toBeTruthy();
    const footers = document.querySelectorAll(".message-worked");
    expect(footers).toHaveLength(1);
    expect(footers[0].textContent).toBe("Worked for 1m 05s");
  });
});
