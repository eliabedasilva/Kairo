// @ts-expect-error - Node builtin available in Vitest, not in the browser app types.
import { readFileSync } from "node:fs";

import { describe, expect, it } from "vitest";

const appCss = readFileSync("src/app.css", "utf-8");

type Theme = "dark" | "light";

function themeTokens(theme: Theme): Record<string, string> {
  const marker = `[data-theme="${theme}"]`;
  const start = appCss.indexOf(marker);
  expect(start).toBeGreaterThanOrEqual(0);
  const open = appCss.indexOf("{", start);
  const close = appCss.indexOf("}", open);
  const block = appCss.slice(open + 1, close);
  const tokens: Record<string, string> = {};
  for (const match of block.matchAll(/(--[\w-]+):\s*([^;]+);/g)) {
    tokens[match[1]] = match[2].trim();
  }
  return tokens;
}

function luminance(hex: string): number {
  const channels = [1, 3, 5]
    .map((index) => parseInt(hex.slice(index, index + 2), 16) / 255)
    .map((channel) =>
      channel <= 0.04045
        ? channel / 12.92
        : ((channel + 0.055) / 1.055) ** 2.4,
    );
  return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2];
}

function contrast(foreground: string, background: string): number {
  const first = luminance(foreground);
  const second = luminance(background);
  const lighter = Math.max(first, second);
  const darker = Math.min(first, second);
  return (lighter + 0.05) / (darker + 0.05);
}

describe.each<Theme>(["dark", "light"])("%s theme contrast", (theme) => {
  const tokens = themeTokens(theme);

  it("keeps white text readable on accent surfaces", () => {
    expect(
      contrast(tokens["--accent-text"], tokens["--accent-surface"]),
    ).toBeGreaterThanOrEqual(4.5);
    expect(
      contrast(tokens["--accent-text"], tokens["--accent-surface-hover"]),
    ).toBeGreaterThanOrEqual(4.5);
  });

  it("keeps accent text readable on the page background", () => {
    expect(
      contrast(tokens["--accent"], tokens["--bg"]),
    ).toBeGreaterThanOrEqual(4.5);
  });
});

describe.each<Theme>(["dark", "light"])("%s agent colors", (theme) => {
  const tokens = themeTokens(theme);

  it.each(["team", "transcript", "find", "panels"])(
    "keeps %s readable on the page background",
    (agent) => {
      expect(
        contrast(tokens[`--agent-${agent}`], tokens["--bg"]),
      ).toBeGreaterThanOrEqual(4.5);
    },
  );
});

it("uses accent surface tokens for filled controls and white text in the dark theme", () => {
  expect(themeTokens("dark")["--accent-text"].toLowerCase()).toBe("#fbfaf8");
  expect(themeTokens("light")["--accent-text"].toLowerCase()).toBe("#fbfaf8");
  expect(appCss).not.toContain("background: var(--accent);");
  expect(appCss).not.toContain("border: 1px solid var(--accent);");
  expect(appCss).toContain("background: var(--accent-surface);");
});
