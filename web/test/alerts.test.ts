// The alerts page (D72, /alertas/), built from the committed fixtures: it explains the Atom
// feed, gives its full address to copy, counts the live promotions as the feed does, shows no
// price, runs no script of its own, and every page's footer links it.
import { existsSync, readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { ALERTS_LINK_TEXT, ALERTS_PATH, ALERTS_TITLE } from "../src/lib/alerts";
import { FEED_PATH, feedEntries, originFeed } from "../src/lib/feed";
import { FIXTURES_DIR, loadSiteData } from "../src/lib/site-data";
import { builtPages, distDir, page, text } from "./html";

const WEB = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const data = loadSiteData(FIXTURES_DIR);
const doc = () => page(ALERTS_PATH);
const main = () => doc().querySelector("main")!;

describe("the alerts page (D72)", () => {
  it("is built, indexable, in the Promoções section, with one heading", () => {
    expect(builtPages()).toContain(ALERTS_PATH);
    expect(doc().querySelector('meta[name="robots"]')).toBeNull();
    expect(text(main().querySelector("h1")!)).toBe(ALERTS_TITLE);
    expect(main().querySelectorAll("h1")).toHaveLength(1);
    expect(doc().querySelector('link[rel="canonical"]')!.getAttribute("href")).toBe(`${data.meta.base_url}${ALERTS_PATH}`);
    const marked = doc().querySelectorAll('nav[aria-label="Principal"] a').filter((a) => a.classList.contains("decoration-accent"));
    expect(marked.map((a) => a.getAttribute("href"))).toEqual(["/#promocoes"]);
  });

  it("gives the feed's full address to copy and the feed itself as a link", () => {
    expect(text(main().querySelector("[data-feed-address]")!)).toBe(`${data.meta.base_url}${FEED_PATH}`);
    expect(main().querySelector("[data-feed-open]")!.getAttribute("href")).toBe(FEED_PATH);
    expect(main().querySelectorAll("ol li")).toHaveLength(3);
  });

  it("counts the live promotions as the feed does", () => {
    const live = feedEntries(data).length;
    expect(live).toBeGreaterThan(1);                       // the fixtures have two live promotion pages
    expect(text(main().querySelector("[data-feed-count]")!)).toBe(`Agora o feed tem ${live} promoções ativas.`);
  });

  it("gives a stable address for each departure, linked from its origin page", () => {
    expect(main().querySelectorAll("[data-origin-feed]")).toHaveLength(data.origins.origins.length);
    for (const origin of data.origins.origins) {
      const id = `partida-${origin.slug}`;
      const address = main().querySelector(`#${id} code[data-origin-feed="${origin.iata}"]`)!;
      expect(text(address)).toBe(data.meta.base_url + originFeed(origin).path);
      expect(page(origin.path).querySelector(`main a[href="${ALERTS_PATH}#${id}"]`)).not.toBeNull();
    }
  });

  it("shows no price, no booking link and no form", () => {
    expect(text(main())).not.toMatch(/€|EUR/);
    expect(main().querySelectorAll("[data-obs], [data-deal], [data-route]")).toHaveLength(0);
    expect(main().querySelectorAll('a[rel~="sponsored"]')).toHaveLength(0);
    expect(main().querySelectorAll("form, input, button")).toHaveLength(0);
  });

  it("sends to pages that exist and says what the site does not send", () => {
    const built = builtPages();
    for (const a of main().querySelectorAll('a[href^="/"]')) {
      const href = a.getAttribute("href")!;
      // The feeds are files, not pages: builtPages lists HTML only.
      if (href.endsWith(".xml")) expect(existsSync(join(distDir(), href)), href).toBe(true);
      else expect(built, href).toContain(href);
    }
    expect(text(main())).toContain("Ainda não enviamos avisos por e-mail nem por aplicações de mensagens.");
  });

  it("is linked from every page's footer by name", () => {
    for (const path of builtPages()) {
      const link = page(path).querySelector(`footer a[data-alerts-link][href="${ALERTS_PATH}"]`);
      expect(link !== null && text(link) === ALERTS_LINK_TEXT, path).toBe(true);
    }
  });

  it("has no script of its own: the page source stores nothing and calls nobody", () => {
    const source = readFileSync(join(WEB, "src/pages/alertas/index.astro"), "utf8");
    expect(/<script|localStorage|sessionStorage|document\.cookie|fetch\(|navigator\./.test(source)).toBe(false);
  });
});
