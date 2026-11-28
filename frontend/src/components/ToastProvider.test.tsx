import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import ToastProvider, { useToast } from "./ToastProvider";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

function Demo() {
  const { showToast } = useToast();
  return (
    <button type="button" onClick={() => showToast("Saved.")}>
      Show
    </button>
  );
}

describe("ToastProvider", () => {
  it("shows a toast and closes it on demand", () => {
    render(
      <ToastProvider>
        <Demo />
      </ToastProvider>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Show" }));
    expect(screen.getByText("Saved.")).toBeTruthy();

    fireEvent.click(
      screen.getByRole("button", { name: "Dismiss notification" }),
    );
    expect(screen.queryByText("Saved.")).toBeNull();
  });

  it("dismisses itself after five seconds", () => {
    vi.useFakeTimers();

    render(
      <ToastProvider>
        <Demo />
      </ToastProvider>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Show" }));
    expect(screen.getByText("Saved.")).toBeTruthy();

    act(() => {
      vi.advanceTimersByTime(4_999);
    });
    expect(screen.getByText("Saved.")).toBeTruthy();

    act(() => {
      vi.advanceTimersByTime(1);
    });
    expect(screen.queryByText("Saved.")).toBeNull();
  });

  it("pauses the timer while the pointer is over the toast", () => {
    vi.useFakeTimers();

    render(
      <ToastProvider>
        <Demo />
      </ToastProvider>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Show" }));
    const toast = screen.getByText("Saved.").parentElement as HTMLElement;

    act(() => {
      vi.advanceTimersByTime(4_000);
    });
    fireEvent.mouseEnter(toast);

    act(() => {
      vi.advanceTimersByTime(10_000);
    });
    expect(screen.getByText("Saved.")).toBeTruthy();

    fireEvent.mouseLeave(toast);
    act(() => {
      vi.advanceTimersByTime(1_000);
    });
    expect(screen.queryByText("Saved.")).toBeNull();
  });

  it("keeps at most three toasts", () => {
    render(
      <ToastProvider>
        <Demo />
      </ToastProvider>,
    );

    const show = screen.getByRole("button", { name: "Show" });
    fireEvent.click(show);
    fireEvent.click(show);
    fireEvent.click(show);
    fireEvent.click(show);

    expect(screen.getAllByText("Saved.")).toHaveLength(3);
  });

  it("does nothing when rendered without a provider", () => {
    render(<Demo />);

    fireEvent.click(screen.getByRole("button", { name: "Show" }));

    expect(screen.queryByText("Saved.")).toBeNull();
  });
});
