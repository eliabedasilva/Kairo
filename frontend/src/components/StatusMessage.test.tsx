import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import StatusMessage from "./StatusMessage";

afterEach(cleanup);

describe("StatusMessage", () => {
  it("announces failures as an alert", () => {
    render(<StatusMessage tone="error">The image could not be generated.</StatusMessage>);

    const alert = screen.getByRole("alert");
    expect(alert.textContent).toContain("The image could not be generated.");
  });

  it("announces success politely and renders its action", () => {
    const onClick = vi.fn();

    render(
      <StatusMessage
        tone="success"
        action={{ label: "Open Settings", onClick }}
      >
        Transcript ready.
      </StatusMessage>,
    );

    expect(screen.getByRole("status").textContent).toContain("Transcript ready.");
    fireEvent.click(screen.getByRole("button", { name: "Open Settings" }));
    expect(onClick).toHaveBeenCalledOnce();
  });

  it("renders neutral guidance without an action", () => {
    render(<StatusMessage tone="info">Upload a video first.</StatusMessage>);

    expect(screen.getByRole("status").textContent).toContain("Upload a video first.");
    expect(screen.queryByRole("button")).toBeNull();
  });
});
