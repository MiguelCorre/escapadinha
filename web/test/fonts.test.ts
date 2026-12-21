// The brand fonts (D28, D66, D79): every page has Fraunces, the itineraries and tips Source Serif 4
// too (their long text), and nothing else is downloaded: the rest is the device's own sans. A page
// preloads the roman file of each family it has, never an italic, and every web font stays
// font-display: optional, so a preloaded font shows on a first visit and a late one never moves
// the layout.
import { describe, expect, it } from "vitest";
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
  it("preload the roman files a page uses and no italic", () => {
    expect(builtPages().some((p) => LONG_READ.test(p))).toBe(true);
    for (const path of builtPages()) {
      const web = faces(pageSource(path)).filter((f) => f.url);
      const roman = web.filter((f) => f.style === "normal").map((f) => f.url);
      const preloads = page(path).querySelectorAll('link[rel="preload"][as="font"]')
        .map((l) => l.getAttribute("href"));
      expect(roman, path).toHaveLength(LONG_READ.test(path) ? 2 : 1);   // Fraunces; Source Serif 4
      expect(preloads.sort(), path).toEqual(roman.sort());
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
