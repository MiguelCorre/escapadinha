// SVG build dependency check. Keep while SVGO needs the scoped selector
// overrides in package.json. These tests use its CSS parsing and matching.
import { readFileSync } from "node:fs";
import { create } from "fontkit";
import { optimize } from "svgo";
import { it, expect } from "vitest";
import sharp from "sharp";
import { entries } from "./content-entries";
import { tipSchema } from "../src/lib/content";
import { ILLUSTRATED_TIPS } from "../src/lib/article-art";

it("keeps a smaller matching AVIF variant and the glyphs required for the italic title", async () => {
  for (const id of ["1280", "2172", "movel-800"]) {
    const avif = readFileSync(`public/costa-${id}.avif`);
    const webp = readFileSync(`public/costa-${id}.webp`);
    const a = await sharp(avif).metadata();
    const w = await sharp(webp).metadata();
    expect([a.width, a.height]).toEqual([w.width, w.height]);
    expect(avif.length).toBeLessThan(webp.length);
  }
  const subset = create(readFileSync("../assets/fonts/Fraunces-Capa.woff2"));
  const cover = readFileSync("src/pages/index.astro", "utf8").match(/<em>([^<]+)<\/em>/)![1];
  if (!("layout" in subset)) throw new Error("Missing cover font");
  expect(subset.layout(cover).glyphs.every((g) => g.id !== 0)).toBe(true);
});

it("optimizes both brand marks and resolves CSS inside an SVG", () => {
  for (const file of ["../assets/logo-light.svg", "../assets/logo-dark.svg", "public/favicon.svg"]) {
    const svg = optimize(readFileSync(file, "utf8"), { multipass: true }).data;
    expect(svg).toContain("<svg");
    expect(svg).toContain("viewBox=");
    expect(svg).toMatch(/<(path|circle)/);
  }
  const input = '<svg xmlns="http://www.w3.org/2000/svg"><style>g .flight { stroke: navy; }</style><g><circle r="4" class="flight"/></g></svg>';
  expect(optimize(input).data).toContain('style="stroke:navy"');
});

it("ships the compact AVIF and both WebP versions for each illustrated tip", async () => {
  const tips = entries("tips", tipSchema);
  expect(ILLUSTRATED_TIPS.size).toBeGreaterThanOrEqual(9);
  for (const id of ILLUSTRATED_TIPS) {
    expect(tips.some((entry) => entry.id === id)).toBe(true);
    const base = `public/ilustracoes/${id}`;
    const small = await sharp(`${base}-640.webp`).metadata();
    const large = await sharp(`${base}.webp`).metadata();
    const avif = await sharp(`${base}.avif`).metadata();
    expect([avif.width, avif.height]).toEqual([864, 392]);
    expect([small.width, small.height]).toEqual([640, 291]);
    expect([large.width, large.height]).toEqual([1200, 545]);
  }
});
