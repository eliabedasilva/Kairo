import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import BusySteps, { formatElapsed } from "./BusySteps";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("BusySteps", () => {
  it("announces the active step and counts elapsed seconds", () => {
    vi.useFakeTimers();

    render(
      <BusySteps
        steps={["Saving video", "Transcribing", "Starting the chat"]}
        active={1}
      />,
    );

    expect(screen.getByRole("status").textContent).toBe("Transcribing");
    expect(screen.getByText("0s elapsed")).toBeTruthy();

    act(() => {
      vi.advanceTimersByTime(65_000);
    });

    expect(screen.getByText("1:05 elapsed")).toBeTruthy();
  });

  it("hides the step list and timer from assistive tech", () => {
    render(<BusySteps steps={["Saving video", "Transcribing"]} active={0} />);

    const list = screen.getByRole("status").parentElement?.querySelector("ol");
    expect(list?.getAttribute("aria-hidden")).toBe("true");
    expect(screen.getByText("0s elapsed").getAttribute("aria-hidden")).toBe(
      "true",
    );
  });

  it("clamps an out-of-range active step", () => {
    render(<BusySteps steps={["Saving video", "Transcribing"]} active={9} />);

    expect(screen.getByRole("status").textContent).toBe("Transcribing");
  });

  it("formats short and long durations", () => {
    expect(formatElapsed(0)).toBe("0s");
    expect(formatElapsed(59.9)).toBe("59s");
    expect(formatElapsed(60)).toBe("1:00");
    expect(formatElapsed(3_725)).toBe("1:02:05");
  });

  it("derives elapsed time from the wall clock when timer ticks are delayed", () => {
    vi.useFakeTimers();
    const start = 1_700_000_000_000;
    vi.setSystemTime(start);
    render(<BusySteps steps={["Transcribing"]} active={0} />);

    expect(screen.getByText("0s elapsed")).toBeTruthy();

    const now = vi.spyOn(Date, "now").mockReturnValue(start + 296_000);
    act(() => {
      vi.advanceTimersByTime(1_000);
    });

    expect(screen.getByText("4:56 elapsed")).toBeTruthy();
    now.mockRestore();
  });

  it("accepts a server-provided start time for reattached operations", () => {
    vi.useFakeTimers();
    const start = 1_700_000_000_000;
    vi.setSystemTime(start + 65_000);

    render(
      <BusySteps steps={["Generating previews"]} active={0} startedAt={start} />,
    );

    expect(screen.getByText("1:05 elapsed")).toBeTruthy();
  });
});
