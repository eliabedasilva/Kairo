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

function baseResponder(state: RenderState): Responder {
  return (url, init) => {
    const method = init?.method ?? "GET";
    if (url === "/api/render" && method === "GET") {
      return jsonResponse(state);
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
  it("points to the Chat tab when there are no confirmed panels", async () => {
    stubFetch(baseResponder(emptyRenderState));

    render(<PreviewsTab />);

    expect(
      await screen.findByText(
        /Confirm the cuts in the Chat tab before generating previews/,
      ),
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

    render(<PreviewsTab />);
    fireEvent.click(
      await screen.findByRole("button", { name: "Generate previews" }),
    );

    expect(await screen.findByText("line 1")).toBeTruthy();
    expect(screen.getAllByAltText(/panel 1, frame 1/)).toHaveLength(1);
    expect(
      fetchMock.mock.calls.filter(([url]) => String(url) === "/api/render/previews"),
    ).toHaveLength(1);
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

    render(<PreviewsTab />);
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

    render(<PreviewsTab />);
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

    render(<PreviewsTab />);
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

    render(<PreviewsTab />);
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
      return undefined;
    });

    render(<PreviewsTab />);
    fireEvent.click(
      await screen.findByRole("button", { name: "Generate images" }),
    );

    const download = await screen.findByRole("link", {
      name: "Download 2 images (.zip)",
    });
    expect(renders).toEqual(["C1", "C2"]);
    expect(download.getAttribute("href")).toBe(
      "/api/render/download?cut_ids=C1,C2",
    );
    expect(download.getAttribute("download")).toBe("kairo-previews.zip");
    expect(
      within(screen.getByLabelText("Confirmed cuts")).getAllByText("Generated"),
    ).toHaveLength(2);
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
      return undefined;
    });

    render(<PreviewsTab />);
    fireEvent.click(
      await screen.findByLabelText("Include C2 in generation"),
    );
    fireEvent.click(screen.getByRole("button", { name: "Generate images" }));

    const download = await screen.findByRole("link", {
      name: "Download image",
    });
    expect(renders).toEqual(["C1"]);
    expect(download.getAttribute("href")).toBe(
      "/api/render/download?cut_ids=C1",
    );
    expect(download.getAttribute("download")).toBe("C1.png");
  });

  it("blocks generation when the previews are outdated", async () => {
    stubFetch(
      baseResponder({
        ...readyRenderState,
        previews: { exists: true, outdated: true },
      }),
    );

    render(<PreviewsTab />);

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

    render(<PreviewsTab />);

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

    render(<PreviewsTab />);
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

    render(<PreviewsTab />);
    fireEvent.click(
      await screen.findByRole("button", { name: "Generate images" }),
    );

    const cuts = await screen.findByLabelText("Confirmed cuts");
    await waitFor(() => {
      expect(within(cuts).getByText("Render failed.")).toBeTruthy();
    });
    expect(within(cuts).getByText("Failed")).toBeTruthy();
  });
});
