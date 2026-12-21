// The wave pavement (D79, src/lib/calcada.ts): pure geometry, one tile that repeats sideways.
import { describe, expect, it } from "vitest";
import { waves } from "../src/lib/calcada";
import { page } from "./html";

/** Every absolute y a path starts from ("M-136 16…"). */
const startY = (path: string) => Number(/^M-?[\d.]+ (-?[\d.]+)/.exec(path)![1]);

describe("waves", () => {
  it("draws one closed path per band, each lower than the one before", () => {
    const { paths, width } = waves({ bands: [10, 6, 2], step: 14, period: 120 });
    expect(width).toBe(120);
    expect(paths).toHaveLength(3);
    expect(paths.every((p) => p.endsWith("z"))).toBe(true);
    expect(paths.map(startY)).toEqual([0, 14, 28]);
  });

  it("is a whole number of pixels high and holds the last band's trough", () => {
    const { height } = waves({ bands: [10, 6, 2.5], step: 14, amplitude: 7 });
    expect(Number.isInteger(height)).toBe(true);
    expect(height).toBeGreaterThanOrEqual(2 * 14 + 2 * 7 + 2.5);
  });

  it("never asks for an impossible swell, however thick a band is", () => {
    expect(waves({ bands: [90], amplitude: 4, swell: 1 }).paths[0]).not.toContain("NaN");
  });
});

describe("on the pages", () => {
  it("is an ornament: hidden from assistive technology, one pattern id each", () => {
    const drawings = page("/").querySelectorAll("[data-calcada]");
    expect(drawings).toHaveLength(2);                       // under the hero, over the footer
    expect(drawings.map((s) => s.getAttribute("aria-hidden"))).toEqual(["true", "true"]);
    const ids = drawings.map((s) => s.querySelector("pattern")!.getAttribute("id"));
    expect(new Set(ids).size).toBe(2);
    expect(page("/sobre/").querySelectorAll("[data-calcada]")).toHaveLength(1);
  });
});
