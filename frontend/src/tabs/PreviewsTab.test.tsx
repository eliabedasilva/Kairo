import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { RenderState } from "../api";
import {
  emptyRenderState,
  jsonResponse,
  makeRenderCut,
  readyRenderState,
} from "../test/fixtures";
import PreviewsTab from "./PreviewsTab";
import ToastProvider from "../components/ToastProvider";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  Reflect.deleteProperty(URL, "createObjectURL");
  Reflect.deleteProperty(URL, "revokeObjectURL");
});

function stubBrowserDownload() {
  Object.defineProperty(URL, "createObjectURL", {
    value: vi.fn(() => "blob:kairo"),
    configurable: true,
  });
  Object.defineProperty(URL, "revokeObjectURL", {
    value: vi.fn(),
    configurable: true,
  });
  return vi
    .spyOn(HTMLAnchorElement.prototype, "click")
    .mockImplementation(() => {});
}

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

function baseResponder(state: RenderState): Responder {
  return (url, init) => {
    const method = init?.method ?? "GET";
    if (url === "/api/render" && method === "GET") {
      return jsonResponse(state);
    }
    if (url === "/api/render/previews/status" && method === "GET") {
      return jsonResponse({
        active: false,
        completed_panels: 0,
        total_panels: 0,
        started_at_ms: null,
      });
    }
    return undefined;
  };
}

function withSelection(
  state: RenderState,
  panelIndex: number,
  selected: number,
): RenderState {
  return {
    ...state,
    cuts: state.cuts.map((cut) => ({
      ...cut,
      panels: cut.panels.map((panel) =>
        panel.panel_index === panelIndex ? { ...panel, selected } : panel,
      ),
    })),
  };
}

function markRendered(state: RenderState, cutId: string): RenderState {
  return {
    ...state,
    cuts: state.cuts.map((cut) =>
      cut.cut_id === cutId
        ? {
            ...cut,
            status: "rendered",
            output: `/api/render/cuts/${cutId}/image`,
            download: `/api/render/cuts/${cutId}/download`,
          }
        : cut,
    ),
  };
}

const noPreviewState: RenderState = {
  previews: { exists: false, outdated: false },
  panels: { exists: true },
  video: { exists: true },
  transcript: { exists: true },
  cuts: [makeRenderCut("C1", { status: "no_preview" })],
};

describe("PreviewsTab", () => {
  it("explains the missing prerequisite in order", async () => {
    stubFetch(baseResponder(emptyRenderState));

    render(<ToastProvider><PreviewsTab /></ToastProvider>);

    expect(
      await screen.findByText("Upload a video in the Chat tab first."),
    ).toBeTruthy();

    cleanup();
    stubFetch(
      baseResponder({
        ...emptyRenderState,
        video: { exists: true },
      }),
    );
    render(<ToastProvider><PreviewsTab /></ToastProvider>);
    expect(
      await screen.findByText("Transcribe the video in the Chat tab first."),
    ).toBeTruthy();

    cleanup();
    stubFetch(
      baseResponder({
        ...emptyRenderState,
        video: { exists: true },
        transcript: { exists: true },
      }),
    );
    render(<ToastProvider><PreviewsTab /></ToastProvider>);
    expect(
      await screen.findByText(
        "Confirm the cuts and panels in the Chat tab first.",
      ),
    ).toBeTruthy();
  });

  it("points to the Chat tab when there are no confirmed panels", async () => {
    stubFetch(
      baseResponder({
        ...emptyRenderState,
        video: { exists: true },
        transcript: { exists: true },
        panels: { exists: true },
      }),
    );

    render(<ToastProvider><PreviewsTab /></ToastProvider>);

    expect(
      await screen.findByText(/No cuts are confirmed yet/),
    ).toBeTruthy();
  });

  it("generates previews and shows the candidate grid", async () => {
    const fetchMock = stubFetch((url, init) => {
      const method = init?.method ?? "GET";
      if (url === "/api/render" && method === "GET") {
        return jsonResponse(noPreviewState);
      }
      if (url === "/api/render/previews" && method === "POST") {
        return jsonResponse(readyRenderState);
      }
      return undefined;
    });

    render(<ToastProvider><PreviewsTab /></ToastProvider>);
    fireEvent.click(
      await screen.findByRole("button", { name: "Generate previews" }),
    );

    expect(await screen.findByText("line 1")).toBeTruthy();
    expect(screen.getAllByAltText(/panel 1, frame 1/)).toHaveLength(1);
    expect(
      screen.getByText("Previews ready: 1 cut, 18 candidate frames."),
    ).toBeTruthy();
    expect(
      fetchMock.mock.calls.filter(([url]) => String(url) === "/api/render/previews"),
    ).toHaveLength(1);
  });

  it("reattaches to preview progress when previews are already generating", async () => {
    const started = Date.now() - 65_000;
    stubFetch((url, init) => {
      const method = init?.method ?? "GET";
      if (url === "/api/render" && method === "GET") {
        return jsonResponse(noPreviewState);
      }
      if (url === "/api/render/previews/status" && method === "GET") {
        return jsonResponse({
          active: true,
          completed_panels: 12,
          total_panels: 30,
          started_at_ms: started,
        });
      }
      return undefined;
    });

    render(<ToastProvider><PreviewsTab /></ToastProvider>);

    expect(
      await screen.findByText("Previews are already being generated."),
    ).toBeTruthy();
    expect(
      screen.getAllByText("Generating previews (12 of 30 panels)").length,
    ).toBeGreaterThan(0);
    expect(await screen.findByText("1:05 elapsed")).toBeTruthy();
    expect(
      screen.getByRole("button", { name: "Generating previews…" }),
    ).toHaveProperty("disabled", true);
  });

  it("shows running progress instead of a busy error when previews are already generating", async () => {
    let posted = false;
    stubFetch((url, init) => {
      const method = init?.method ?? "GET";
      if (url === "/api/render" && method === "GET") {
        return jsonResponse(noPreviewState);
      }
      if (url === "/api/render/previews/status" && method === "GET") {
        return jsonResponse(
          posted
            ? {
                active: true,
                completed_panels: 3,
                total_panels: 30,
                started_at_ms: Date.now() - 12_000,
              }
            : {
                active: false,
                completed_panels: 0,
                total_panels: 0,
                started_at_ms: null,
              },
        );
      }
      if (url === "/api/render/previews" && method === "POST") {
        posted = true;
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

    render(<ToastProvider><PreviewsTab /></ToastProvider>);
    fireEvent.click(
      await screen.findByRole("button", { name: "Generate previews" }),
    );

    expect(
      await screen.findByText("Previews are already being generated."),
    ).toBeTruthy();
    expect(
      screen.getAllByText("Generating previews (3 of 30 panels)").length,
    ).toBeGreaterThan(0);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("polls preview progress and refreshes the grid when generation finishes", async () => {
    let statusCalls = 0;
    stubFetch((url, init) => {
      const method = init?.method ?? "GET";
      if (url === "/api/render" && method === "GET") {
        return jsonResponse(statusCalls >= 2 ? readyRenderState : noPreviewState);
      }
      if (url === "/api/render/previews/status" && method === "GET") {
        statusCalls += 1;
        if (statusCalls === 1) {
          return jsonResponse({
            active: true,
            completed_panels: 29,
            total_panels: 30,
            started_at_ms: Date.now() - 5_000,
          });
        }
        return jsonResponse({
          active: false,
          completed_panels: 0,
          total_panels: 0,
          started_at_ms: null,
        });
      }
      return undefined;
    });

    render(<ToastProvider><PreviewsTab /></ToastProvider>);

    await waitFor(() => {
      expect(
        screen.getAllByText("Generating previews (29 of 30 panels)").length,
      ).toBeGreaterThan(0);
    });
    await waitFor(
      () => {
        expect(screen.getByText("line 1")).toBeTruthy();
      },
      { timeout: 2_500 },
    );
    expect(
      screen.queryByText("Previews are already being generated."),
    ).toBeNull();
  });

  it("shows the elapsed step while previews are generated", async () => {
    let resolvePreview: ((response: Response) => void) | undefined;
    stubFetch((url, init) => {
      const method = init?.method ?? "GET";
      if (url === "/api/render" && method === "GET") {
        return jsonResponse(noPreviewState);
      }
      if (url === "/api/render/previews" && method === "POST") {
        return new Promise<Response>((resolve) => {
          resolvePreview = resolve;
        });
      }
      return undefined;
    });

    render(<ToastProvider><PreviewsTab /></ToastProvider>);
    fireEvent.click(
      await screen.findByRole("button", { name: "Generate previews" }),
    );

    const status = screen
      .getAllByRole("status")
      .find((element) => element.textContent === "Generating candidate frames");
    expect(status).toBeTruthy();
    expect(screen.getByText("0s elapsed")).toBeTruthy();
    expect(
      screen.getByRole("button", { name: "Generating previews…" }),
    ).toHaveProperty("disabled", true);

    resolvePreview!(jsonResponse(readyRenderState));
    expect(
      await screen.findByText("Previews ready: 1 cut, 18 candidate frames."),
    ).toBeTruthy();
  });

  it("regenerates previews after confirmation", async () => {
    const fetchMock = stubFetch((url, init) => {
      const method = init?.method ?? "GET";
      if (url === "/api/render" && method === "GET") {
        return jsonResponse(readyRenderState);
      }
      if (url === "/api/render/previews" && method === "POST") {
        return jsonResponse(readyRenderState);
      }
      return undefined;
    });

    render(<ToastProvider><PreviewsTab /></ToastProvider>);
    fireEvent.click(
      await screen.findByRole("button", { name: "Regenerate previews" }),
    );

    const dialog = screen.getByRole("dialog", {
      name: "Regenerate previews?",
    });
    expect(
      within(dialog).getByText(/replaces every candidate frame/),
    ).toBeTruthy();
    fireEvent.click(
      within(dialog).getByRole("button", { name: "Regenerate previews" }),
    );

    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
    expect(
      fetchMock.mock.calls.filter(
        ([url]) => String(url) === "/api/render/previews",
      ),
    ).toHaveLength(1);
  });

  it("does not regenerate previews when the dialog is cancelled", async () => {
    const fetchMock = stubFetch(baseResponder(readyRenderState));

    render(<ToastProvider><PreviewsTab /></ToastProvider>);
    fireEvent.click(
      await screen.findByRole("button", { name: "Regenerate previews" }),
    );

    const dialog = screen.getByRole("dialog", {
      name: "Regenerate previews?",
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));

    expect(screen.queryByRole("dialog")).toBeNull();
    expect(
      fetchMock.mock.calls.filter(
        ([url]) => String(url) === "/api/render/previews",
      ),
    ).toHaveLength(0);
  });

  it("switches candidates with the arrows and persists each click", async () => {
    let current = readyRenderState;
    const fetchMock = stubFetch((url, init) => {
      const method = init?.method ?? "GET";
      if (url === "/api/render" && method === "GET") {
        return jsonResponse(current);
      }
      if (
        url === "/api/render/cuts/C1/panels/1/selection" &&
        method === "PUT"
      ) {
        const body = JSON.parse(String(init?.body)) as {
          candidate_index: number;
        };
        current = withSelection(current, 1, body.candidate_index);
        return jsonResponse(current);
      }
      return undefined;
    });

    render(<ToastProvider><PreviewsTab /></ToastProvider>);
    fireEvent.click(
      await screen.findByRole("button", { name: "Next frame for panel 1" }),
    );

    expect(await screen.findByText("2/3")).toBeTruthy();
    const call = fetchMock.mock.calls.find(
      ([url]) => String(url) === "/api/render/cuts/C1/panels/1/selection",
    );
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({ candidate_index: 1 });

    fireEvent.click(screen.getByRole("button", { name: "Previous frame for panel 1" }));
    await waitFor(() => {
      const image = screen.getByAltText("C1 panel 1, frame 1");
      expect(within(image.closest("article")!).getByText("1/3")).toBeTruthy();
    });
  });

  it("shows action rail stats and centered chevron icons without the frame strip", async () => {
    stubFetch(baseResponder(readyRenderState));

    render(<ToastProvider><PreviewsTab /></ToastProvider>);
    const rail = await screen.findByLabelText("Preview actions");
    expect(within(rail).getByText("Output")).toBeTruthy();
    expect(within(rail).getByText("1 of 1 cuts selected")).toBeTruthy();

    const next = screen.getByRole("button", {
      name: "Next frame for panel 1",
    });
    const icon = next.querySelector("svg");
    expect(icon).toBeTruthy();
    expect(icon?.getAttribute("aria-hidden")).toBe("true");
    expect(screen.queryByLabelText(/Candidate frames for panel/)).toBeNull();
  });

  it("wraps to the last candidate when going previous from the first", async () => {
    let current = readyRenderState;
    stubFetch((url, init) => {
      const method = init?.method ?? "GET";
      if (url === "/api/render" && method === "GET") {
        return jsonResponse(current);
      }
      if (
        url === "/api/render/cuts/C1/panels/1/selection" &&
        method === "PUT"
      ) {
        const body = JSON.parse(String(init?.body)) as {
          candidate_index: number;
        };
        current = withSelection(current, 1, body.candidate_index);
        return jsonResponse(current);
      }
      return undefined;
    });

    render(<ToastProvider><PreviewsTab /></ToastProvider>);
    fireEvent.click(
      await screen.findByRole("button", {
        name: "Previous frame for panel 1",
      }),
    );

    expect(await screen.findByText("3/3")).toBeTruthy();
  });

  it("generates every checked cut and offers a ZIP download", async () => {
    let current: RenderState = {
      ...readyRenderState,
      cuts: [makeRenderCut("C1"), makeRenderCut("C2")],
    };
    const renders: string[] = [];
    const fetchMock = stubFetch((url, init) => {
      const method = init?.method ?? "GET";
      if (url === "/api/render" && method === "GET") {
        return jsonResponse(current);
      }
      const match = url.match(/^\/api\/render\/cuts\/([^/]+)\/render$/);
      if (match && method === "POST") {
        const cutId = decodeURIComponent(match[1]);
        renders.push(cutId);
        current = markRendered(current, cutId);
        return jsonResponse(current);
      }
      if (url === "/api/render/download?cut_ids=C1,C2") {
        return {
          ok: true,
          headers: {
            get: () => 'attachment; filename="kairo-previews.zip"',
          },
          blob: async () => new Blob(["zip"]),
        } as unknown as Response;
      }
      return undefined;
    });
    const click = stubBrowserDownload();

    render(<ToastProvider><PreviewsTab /></ToastProvider>);
    fireEvent.click(
      await screen.findByRole("button", { name: "Generate images" }),
    );

    const download = await screen.findByRole("button", {
      name: "Download 2 images (.zip)",
    });
    expect(renders).toEqual(["C1", "C2"]);
    expect(
      within(screen.getByLabelText("Confirmed cuts")).getAllByText("Generated"),
    ).toHaveLength(2);

    fireEvent.click(download);

    expect(
      await screen.findByText("Downloaded kairo-previews.zip."),
    ).toBeTruthy();
    expect(click).toHaveBeenCalledOnce();
    expect(
      fetchMock.mock.calls.filter(
        ([url]) => String(url) === "/api/render/download?cut_ids=C1,C2",
      ),
    ).toHaveLength(1);
  });

  it("only generates checked cuts and downloads a single PNG", async () => {
    let current: RenderState = {
      ...readyRenderState,
      cuts: [makeRenderCut("C1"), makeRenderCut("C2")],
    };
    const renders: string[] = [];
    stubFetch((url, init) => {
      const method = init?.method ?? "GET";
      if (url === "/api/render" && method === "GET") {
        return jsonResponse(current);
      }
      const match = url.match(/^\/api\/render\/cuts\/([^/]+)\/render$/);
      if (match && method === "POST") {
        const cutId = decodeURIComponent(match[1]);
        renders.push(cutId);
        current = markRendered(current, cutId);
        return jsonResponse(current);
      }
      if (url === "/api/render/download?cut_ids=C1") {
        return {
          ok: true,
          headers: { get: () => 'attachment; filename="C1.png"' },
          blob: async () => new Blob(["png"]),
        } as unknown as Response;
      }
      return undefined;
    });
    stubBrowserDownload();

    render(<ToastProvider><PreviewsTab /></ToastProvider>);
    fireEvent.click(
      await screen.findByLabelText("Include C2 in generation"),
    );
    fireEvent.click(screen.getByRole("button", { name: "Generate images" }));

    const download = await screen.findByRole("button", {
      name: "Download image",
    });
    expect(renders).toEqual(["C1"]);

    fireEvent.click(download);
    expect(await screen.findByText("Downloaded C1.png.")).toBeTruthy();
  });

  it("blocks generation when the previews are outdated", async () => {
    stubFetch(
      baseResponder({
        ...readyRenderState,
        previews: { exists: true, outdated: true },
      }),
    );

    render(<ToastProvider><PreviewsTab /></ToastProvider>);

    expect(
      await screen.findByText(/The confirmed cuts changed/),
    ).toBeTruthy();
    expect(
      screen.getByRole("button", { name: "Generate images" }),
    ).toHaveProperty("disabled", true);
    expect(
      screen.getByRole("button", { name: "Next frame for panel 1" }),
    ).toHaveProperty("disabled", true);
    expect(
      screen.getByRole("button", { name: "Generate previews" }),
    ).toHaveProperty("disabled", false);
  });

  it("flags incomplete cuts and disables their checkbox", async () => {
    stubFetch(
      baseResponder({
        ...readyRenderState,
        cuts: [
          makeRenderCut("C1", {
            status: "incomplete",
            detail: "expected 6 panels",
            panels: [],
          }),
        ],
      }),
    );

    render(<ToastProvider><PreviewsTab /></ToastProvider>);

    const cuts = await screen.findByLabelText("Confirmed cuts");
    expect(within(cuts).getByText("Panels incomplete")).toBeTruthy();
    expect(screen.getByText("expected 6 panels")).toBeTruthy();
    expect(
      screen.getByLabelText("Include C1 in generation"),
    ).toHaveProperty("disabled", true);
    expect(
      screen.getByRole("button", { name: "Generate images" }),
    ).toHaveProperty("disabled", true);
  });

  it("shows a selection error from the API", async () => {
    stubFetch((url, init) => {
      const method = init?.method ?? "GET";
      if (url === "/api/render" && method === "GET") {
        return jsonResponse(readyRenderState);
      }
      if (
        url === "/api/render/cuts/C1/panels/1/selection" &&
        method === "PUT"
      ) {
        return jsonResponse(
          { error: { code: "invalid_candidate", message: "Bad candidate." } },
          false,
        );
      }
      return undefined;
    });

    render(<ToastProvider><PreviewsTab /></ToastProvider>);
    fireEvent.click(
      await screen.findByRole("button", { name: "Next frame for panel 1" }),
    );

    expect(await screen.findByText("Bad candidate.")).toBeTruthy();
  });

  it("shows a per-cut error when the final render fails", async () => {
    stubFetch((url, init) => {
      const method = init?.method ?? "GET";
      if (url === "/api/render" && method === "GET") {
        return jsonResponse(readyRenderState);
      }
      if (url === "/api/render/cuts/C1/render" && method === "POST") {
        return jsonResponse(
          { error: { code: "internal_error", message: "Render failed." } },
          false,
        );
      }
      return undefined;
    });

    render(<ToastProvider><PreviewsTab /></ToastProvider>);
    fireEvent.click(
      await screen.findByRole("button", { name: "Generate images" }),
    );

    const cuts = await screen.findByLabelText("Confirmed cuts");
    await waitFor(() => {
      expect(within(cuts).getByText("Render failed.")).toBeTruthy();
    });
    expect(within(cuts).getByText("Failed")).toBeTruthy();
  });

  it("shows a preview generation error with a retry action", async () => {
    stubFetch((url, init) => {
      const method = init?.method ?? "GET";
      if (url === "/api/render" && method === "GET") {
        return jsonResponse(noPreviewState);
      }
      if (url === "/api/render/previews" && method === "POST") {
        return jsonResponse(
          {
            error: {
              code: "invalid_panels",
              message: "The confirmed panels are invalid.",
            },
          },
          false,
        );
      }
      return undefined;
    });

    render(<ToastProvider><PreviewsTab /></ToastProvider>);
    fireEvent.click(
      await screen.findByRole("button", { name: "Generate previews" }),
    );

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("The confirmed panels are invalid.");
    expect(
      within(alert).getByRole("button", { name: "Generate previews" }),
    ).toBeTruthy();
  });

  it("reports partial generation and retries only the failed cut", async () => {
    let current: RenderState = {
      ...readyRenderState,
      cuts: [makeRenderCut("C1"), makeRenderCut("C2")],
    };
    let c2Attempts = 0;
    stubFetch((url, init) => {
      const method = init?.method ?? "GET";
      if (url === "/api/render" && method === "GET") {
        return jsonResponse(current);
      }
      const match = url.match(/^\/api\/render\/cuts\/([^/]+)\/render$/);
      if (match && method === "POST") {
        const cutId = decodeURIComponent(match[1]);
        if (cutId === "C2" && c2Attempts++ === 0) {
          return jsonResponse(
            { error: { code: "internal_error", message: "Render failed." } },
            false,
          );
        }
        current = markRendered(current, cutId);
        return jsonResponse(current);
      }
      return undefined;
    });

    render(<ToastProvider><PreviewsTab /></ToastProvider>);
    fireEvent.click(
      await screen.findByRole("button", { name: "Generate images" }),
    );

    expect(
      await screen.findByText(
        "Generated 1 of 2 images. 1 cut failed; use Retry in the cut list.",
      ),
    ).toBeTruthy();

    const cuts = screen.getByLabelText("Confirmed cuts");
    fireEvent.click(within(cuts).getByRole("button", { name: "Retry" }));

    expect(
      await screen.findByText("Generated 1 of 1 image."),
    ).toBeTruthy();
    expect(within(cuts).getAllByText("Generated")).toHaveLength(2);
  });

  it("shows a download error instead of opening the file", async () => {
    const click = stubBrowserDownload();
    stubFetch((url, init) => {
      const method = init?.method ?? "GET";
      if (url === "/api/render" && method === "GET") {
        return jsonResponse(markRendered(readyRenderState, "C1"));
      }
      if (url === "/api/render/download?cut_ids=C1") {
        return jsonResponse(
          {
            error: {
              code: "missing_output",
              message: "Generate the final image first.",
            },
          },
          false,
        );
      }
      return undefined;
    });

    render(<ToastProvider><PreviewsTab /></ToastProvider>);
    fireEvent.click(
      await screen.findByRole("button", { name: "Download image" }),
    );

    expect((await screen.findByRole("alert")).textContent).toContain(
      "Generate the final image first.",
    );
    expect(click).not.toHaveBeenCalled();
  });

  it("replaces a broken candidate image with a placeholder", async () => {
    stubFetch(baseResponder(readyRenderState));

    render(<ToastProvider><PreviewsTab /></ToastProvider>);
    const image = await screen.findByAltText("C1 panel 1, frame 1");

    fireEvent.error(image);

    expect(await screen.findByText("Frame unavailable")).toBeTruthy();
  });
});
