import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiRequestError, downloadRender, streamChat } from "./api";
import type { ChatStreamEvent } from "./api";

interface DownloadEnvironment {
  download: () => string | null;
  click: ReturnType<typeof vi.spyOn>;
  revoke: ReturnType<typeof vi.fn>;
}

function stubBrowserDownload(): DownloadEnvironment {
  let filename: string | null = null;
  Object.defineProperty(URL, "createObjectURL", {
    value: vi.fn(() => "blob:kairo"),
    configurable: true,
  });
  const revoke = vi.fn();
  Object.defineProperty(URL, "revokeObjectURL", {
    value: revoke,
    configurable: true,
  });
  const click = vi
    .spyOn(HTMLAnchorElement.prototype, "click")
    .mockImplementation(function (this: HTMLAnchorElement) {
      filename = this.download;
    });
  return { download: () => filename, click, revoke };
}

function responseStub(options: {
  ok: boolean;
  status?: number;
  disposition?: string;
  body?: unknown;
}): Response {
  return {
    ok: options.ok,
    status: options.status ?? 200,
    headers: {
      get: (name: string) =>
        name.toLowerCase() === "content-disposition"
          ? (options.disposition ?? null)
          : null,
    },
    json: async () => options.body,
    blob: async () => new Blob(["png"]),
  } as unknown as Response;
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  Reflect.deleteProperty(URL, "createObjectURL");
  Reflect.deleteProperty(URL, "revokeObjectURL");
});

describe("downloadRender", () => {
  it("downloads a single PNG with the server filename", async () => {
    const env = stubBrowserDownload();
    const fetchMock = vi.fn(async () =>
      responseStub({
        ok: true,
        disposition: 'attachment; filename="C1.png"',
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(downloadRender(["C1"])).resolves.toBe("C1.png");

    expect(fetchMock).toHaveBeenCalledWith(
      "/api/render/download?cut_ids=C1",
    );
    expect(env.click).toHaveBeenCalledOnce();
    expect(env.download()).toBe("C1.png");
    expect(env.revoke).toHaveBeenCalledWith("blob:kairo");
  });

  it("falls back to a ZIP name for several cuts", async () => {
    const env = stubBrowserDownload();
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => responseStub({ ok: true })),
    );

    await expect(downloadRender(["C1", "C2"])).resolves.toBe(
      "kairo-previews.zip",
    );
    expect(env.download()).toBe("kairo-previews.zip");
  });

  it("surfaces the API error instead of downloading", async () => {
    const env = stubBrowserDownload();
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        responseStub({
          ok: false,
          status: 409,
          body: {
            error: {
              code: "missing_output",
              message: "Generate the final image first.",
            },
          },
        }),
      ),
    );

    await expect(downloadRender(["C1"])).rejects.toBeInstanceOf(ApiRequestError);
    expect(env.click).not.toHaveBeenCalled();
    expect(env.revoke).not.toHaveBeenCalled();
  });

  it("maps a missing endpoint to restart guidance", async () => {
    stubBrowserDownload();
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        responseStub({ ok: false, status: 404, body: {} }),
      ),
    );

    await expect(downloadRender(["C1"])).rejects.toThrow(/Restart kairo-web/);
  });

  it("keeps a meaningful 404 message from the API", async () => {
    stubBrowserDownload();
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        responseStub({
          ok: false,
          status: 404,
          body: {
            error: { code: "unknown_cut", message: "Unknown cut: C9." },
          },
        }),
      ),
    );

    await expect(downloadRender(["C9"])).rejects.toThrow("Unknown cut: C9.");
  });
});

function streamResponse(chunks: string[]): Response {
  const encoder = new TextEncoder();
  let index = 0;
  const reader = {
    read: async () => {
      if (index >= chunks.length) {
        return { done: true, value: undefined };
      }
      return { done: false, value: encoder.encode(chunks[index++]) };
    },
    releaseLock: vi.fn(),
    cancel: vi.fn(async () => {}),
  };
  return {
    ok: true,
    status: 200,
    body: { getReader: () => reader },
  } as unknown as Response;
}

describe("streamChat", () => {
  it("parses NDJSON events split across chunks and returns the done payload", async () => {
    const fetchMock = vi.fn(async () =>
      streamResponse([
        '{"type":"agent_start","member":"Kairo Team"}\n{"type":"agent_st',
        'art","member":"Find Agent"}\n',
        '{"type":"done","reply":"ok","member":"Find Agent","state":{"x":1},"duration_ms":12400}\n',
      ]),
    );
    vi.stubGlobal("fetch", fetchMock);
    const events: ChatStreamEvent[] = [];

    const result = await streamChat("Find cuts", (event) => events.push(event));

    expect(result).toEqual({
      reply: "ok",
      member: "Find Agent",
      state: { x: 1 },
      duration_ms: 12400,
    });
    expect(events.map((event) => event.type)).toEqual([
      "agent_start",
      "agent_start",
      "done",
    ]);
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/chat/stream",
      expect.objectContaining({ method: "POST" }),
    );
  });

  it("reports the error event and throws an API error", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        streamResponse([
          '{"type":"agent_start","member":"Kairo Team"}\n',
          '{"type":"error","code":"provider_error","message":"Provider down."}\n',
        ]),
      ),
    );
    const events: ChatStreamEvent[] = [];

    await expect(
      streamChat("hello", (event) => events.push(event)),
    ).rejects.toMatchObject({
      status: 502,
      code: "provider_error",
      message: "Provider down.",
    });
    expect(events.map((event) => event.type)).toEqual([
      "agent_start",
      "error",
    ]);
  });

  it("fails when the stream ends before the done event", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        streamResponse(['{"type":"agent_start","member":"Kairo Team"}\n']),
      ),
    );

    await expect(streamChat("hello", () => {})).rejects.toMatchObject({
      code: "stream_interrupted",
    });
  });
});
