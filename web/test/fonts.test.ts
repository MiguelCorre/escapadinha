// The brand fonts (D28, D66, D79): every page has Fraunces, the itineraries and tips Source Serif 4
// too (their long text), and nothing else is downloaded: the rest is the device's own sans. A page
// preloads the roman file of each family it has, plus a small italic subset on the home page.
// No full italic file is preloaded, and every web font stays
// font-display: optional, so a preloaded font shows on a first visit and a late one never moves
// the layout.
import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { create } from "fontkit";
import { builtPages, page, pageSource } from "./html";

interface Face { family: string; url: string | null; style: string; display: string }

function faces(source: string): Face[] {
  return [...source.matchAll(/@font-face\{([^}]*)\}/g)].map(([, body]) => ({
    family: /font-family:([^;]+);/.exec(body)![1].replace(/"/g, ""),
    url: /src:url\("([^"]+)"\)/.exec(body)?.[1] ?? null,
    style: /font-style:([^;]+);/.exec(body)![1],
    display: /font-display:([^;]+);/.exec(body)![1],
  }));
}

// The article pages: /roteiros/<slug>/ and /dicas/<slug>/.
const LONG_READ = /^\/(roteiros|dicas)\/[a-z0-9-]+\/$/;

describe("brand fonts", () => {
  it("keeps every display character while reducing the two cover font files", () => {
    const original = readFileSync("../assets/fonts/Fraunces-Roman.woff2");
    const titles = readFileSync("../assets/fonts/Fraunces-Titulos.woff2");
    const italic = readFileSync("../assets/fonts/Fraunces-Capa.woff2");
    expect(titles.length + italic.length).toBeLessThan(60_000);
    const full = create(original);
    const web = create(titles);
    const cover = create(italic);
    if (!("characterSet" in full && "characterSet" in web && "characterSet" in cover)) {
      throw new Error("Missing display font");
    }
    expect(web.characterSet).toEqual(full.characterSet);
    for (const letter of "desde Portugal") expect(cover.characterSet).toContain(letter.codePointAt(0));
  });
  it("keeps all article characters in the lighter reading font", () => {
    const original = readFileSync("../assets/fonts/SourceSerif4-Roman.woff2");
    const reading = readFileSync("../assets/fonts/SourceSerif4-Leitura.woff2");
    expect(reading.length).toBeLessThan(original.length / 2);
    const full = create(original);
    const web = create(reading);
    if (!("characterSet" in full && "characterSet" in web)) throw new Error("Missing reading font");
    expect(web.characterSet).toEqual(full.characterSet);
  });
  it("preload the roman files a page uses and the title subset on the home page only", () => {
    expect(builtPages().some((p) => LONG_READ.test(p))).toBe(true);
    for (const path of builtPages()) {
      const web = faces(pageSource(path)).filter((f) => f.url);
      const roman = web.filter((f) => f.style === "normal").map((f) => f.url);
      const preloads = page(path).querySelectorAll('link[rel="preload"][as="font"]')
        .map((l) => l.getAttribute("href"));
      expect(roman, path).toHaveLength(LONG_READ.test(path) ? 2 : 1);   // Fraunces; Source Serif 4
      const subset = page(path).querySelectorAll('link[rel="preload"][data-cover-italic]')
        .map((l) => l.getAttribute("href"));
      expect(subset, path).toHaveLength(path === "/" ? 1 : 0);
      if (path === "/") {
        expect(subset[0]).toMatch(/Fraunces-Capa\..+\.woff2$/);
        expect(pageSource(path)).toContain(`url(${subset[0]})`);
      }
      expect(preloads.sort(), path).toEqual([...roman, ...subset].sort());
      for (const link of page(path).querySelectorAll('link[rel="preload"][as="font"]')) {
        expect(link.getAttribute("type"), path).toBe("font/woff2");
        expect(link.hasAttribute("crossorigin"), path).toBe(true);
      }
    }
  });

  it("keep font-display: optional on every web font, so a late file never swaps in", () => {
    const article = builtPages().find((p) => LONG_READ.test(p))!;
    const web = faces(pageSource(article)).filter((f) => f.url);
    expect(web).toHaveLength(4);
    for (const face of web) expect(face.display, face.family).toBe("optional");
  });
});
