import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import AgentAvatar, {
  AgentWave,
  agentDisplayName,
  agentKeyForName,
} from "./AgentAvatar";

describe("agentKeyForName", () => {
  it.each([
    [null, "team"],
    ["", "team"],
    ["Kairo Team", "team"],
    ["Transcript Review Agent", "transcript"],
    ["Find Agent", "find"],
    ["Panels Agent", "panels"],
  ] as const)("maps %p to %p", (member, expected) => {
    expect(agentKeyForName(member)).toBe(expected);
  });

  it("keeps the display name with a team fallback", () => {
    expect(agentDisplayName("Find Agent")).toBe("Find Agent");
    expect(agentDisplayName("  ")).toBe("Kairo Team");
    expect(agentDisplayName(null)).toBe("Kairo Team");
  });
});

describe("AgentAvatar", () => {
  it("renders the Drift Bot SVG with currentColor and the agent key", () => {
    const { container } = render(<AgentAvatar member="Find Agent" />);
    const root = container.querySelector(".agent-avatar");

    expect(root?.getAttribute("data-agent")).toBe("find");
    expect(root?.classList.contains("is-working")).toBe(false);
    expect(root?.querySelector(".agent-avatar-sheen")).toBeNull();
    const mark = container.querySelector("svg.agent-avatar-mark");
    expect(mark?.getAttribute("viewBox")).toBe("0 0 48 48");
    expect(mark?.querySelector("path")?.getAttribute("fill")).toBe("currentColor");
    expect(mark?.querySelector("path")?.getAttribute("fill-rule")).toBe("evenodd");
  });

  it("shows the light sheen layer only while working", () => {
    const { container, rerender } = render(
      <AgentAvatar member="Kairo Team" working />,
    );

    expect(container.querySelector(".agent-avatar")?.classList.contains("is-working")).toBe(
      true,
    );
    expect(container.querySelector(".agent-avatar-sheen")).toBeTruthy();

    rerender(<AgentAvatar member="Kairo Team" />);
    expect(container.querySelector(".agent-avatar-sheen")).toBeNull();
  });

  it("renders three wave dots for the working indicator", () => {
    const { container } = render(<AgentWave member="Panels Agent" />);
    const wave = container.querySelector(".agent-wave");

    expect(wave?.getAttribute("data-agent")).toBe("panels");
    expect(wave?.querySelectorAll("span")).toHaveLength(3);
  });
});
