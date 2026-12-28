// The promotions' Atom feed (D67, /promos/feed.xml), built from the committed fixtures: one entry
// per live promotion page, the most recently published first, every price an amount of the
// entry's own observation (D2), and every page linking it. Expected values are read off the
// fixture JSON by hand (412 = OPO-MIL, 58 € on obs 71428, approved 2026-11-02T06:20:47Z; 408 =
// OPO-PAR, whose page is /promos/405-porto-paris/).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { parse } from "node-html-parser";
import { FEED_PATH, feedEntries, feedXml, originFeed } from "../src/lib/feed";
import { pagePromotions } from "../src/lib/promotion";
import { FIXTURES_DIR, loadSiteData } from "../src/lib/site-data";
import { builtPages, distDir, page, text } from "./html";
import { traceableAmounts } from "./trace";

const data = loadSiteData(FIXTURES_DIR);
const BASE = "https://pontonomada.pt";
const built = () => readFileSync(join(distDir(), "promos", "feed.xml"), "utf8");
const PRICE = /(\d+(?:,\d{1,2})?)[  ]?€/g;

describe("the promotions feed (D67)", () => {
  it("partitions the same live, traceable entries into one subscribable feed per airport", () => {
    const observed: number[] = [];
    for (const origin of data.origins.origins) {
      const { path, title } = originFeed(origin);
      const entries = feedEntries(data, origin);
      const xml = readFileSync(join(distDir(), path.slice(1)), "utf8");
      expect(xml).toBe(feedXml(data, origin));
      const feed = parse(xml).querySelector("feed")!;
      expect(text(feed.querySelector("id")!)).toBe(BASE + path);
      expect(text(feed.querySelector("title")!)).toBe(title);
      expect(feed.querySelector('link[rel="self"]')!.getAttribute("href")).toBe(BASE + path);
      expect(feed.querySelector('link[rel="alternate"]')!.getAttribute("href")).toBe(BASE + origin.path);
      expect(feed.querySelectorAll("entry")).toHaveLength(entries.length);
      expect(page(origin.path).querySelector(`head link[rel="alternate"][href="${path}"]`)).not.toBeNull();
      expect(entries).toEqual(feedEntries(data).filter((entry) => pagePromotions(data)
        .some((p) => p.id === entry.deal && p.route.split("-")[0] === origin.iata)));
      for (const item of entries) {
        expect(xml).toContain(`<entry pn:deal="${item.deal}" pn:obs="${item.obs}">`);
        observed.push(item.deal);
      }
    }
    expect(observed.sort()).toEqual(feedEntries(data).map((e) => e.deal).sort());
  });

  it("is built as the document the module writes, a well-formed Atom feed on the base URL", () => {
    const xml = built();
    expect(xml).toBe(feedXml(data));
    expect(xml.startsWith('<?xml version="1.0" encoding="UTF-8"?>\n<feed xmlns="http://www.w3.org/2005/Atom"')).toBe(true);
    const feed = parse(xml).querySelector("feed")!;
    expect(text(feed.querySelector("id")!)).toBe(`${BASE}${FEED_PATH}`);
    expect(feed.querySelector('link[rel="self"]')!.getAttribute("href")).toBe(`${BASE}/promos/feed.xml`);
    expect(feed.querySelector('link[rel="alternate"]')!.getAttribute("href")).toBe(`${BASE}/promos/`);
    expect(text(feed.querySelector("title")!)).toBe("Ponto Nómada: promoções de voos desde Portugal");
    // Every tag opened is closed (a cheap well-formedness check on a hand-written serializer).
    const opened = [...xml.matchAll(/<([a-z]+)[ >]/g)].map((m) => m[1]).filter((t) => t !== "link").sort();
    const closed = [...xml.matchAll(/<\/([a-z]+)>/g)].map((m) => m[1]).sort();
    expect(opened).toEqual(closed);
  });

  it("has one entry per live promotion page, the most recently published first", () => {
    const live = pagePromotions(data).filter((p) => p.live);
    const entries = feedEntries(data);
    expect(entries.map((e) => e.deal).sort()).toEqual(live.map((p) => p.id).sort());
    expect(entries.map((e) => e.updated)).toEqual([...entries.map((e) => e.updated)].sort().reverse());
    const first = entries.find((e) => e.deal === 412)!;
    expect(first.title).toBe("Porto → Milão (Malpensa) por 58 € ida e volta");
    expect(first.url).toBe(`${BASE}/promos/412-porto-milao/`);
    expect(first.updated).toBe("2026-11-02T06:20:47Z");
    expect(first.html).toContain('<span data-obs="71428">58 €</span>');
    expect(first.html).toContain("12 a 15 de fevereiro (3 noites).");
    expect(first.html).toContain("Encontrado por um viajante a 01/11/2026 às 21:53.");
    // The grouped promotion's entry is its page (D53), and no expired promotion is in the feed.
    expect(entries.find((e) => e.deal === 408)!.url).toBe(`${BASE}/promos/405-porto-paris/`);
    expect(built()).not.toContain("397-lisboa-paris");
    // The feed's own date is its newest entry's.
    expect(built()).toContain(`<updated>${entries[0].updated}</updated>`);
  });

  it("traces every price to the entry's own observation or promotion", () => {
    const amounts = traceableAmounts(data);
    const entries = parse(built()).querySelectorAll("entry");
    expect(entries.length).toBe(feedEntries(data).length);
    let checked = 0;
    for (const e of entries) {
      const ok = new Set([...amounts.obs.get(Number(e.getAttribute("pn:obs")))!, ...amounts.deal.get(Number(e.getAttribute("pn:deal")))!]);
      const shown = amounts.obs.get(Number(e.getAttribute("pn:obs")))!;
      for (const m of e.textContent.matchAll(PRICE)) {
        checked += 1;
        expect(shown.has(Math.round(Number(m[1].replace(",", ".")) * 100)), `${m[0]} in entry ${e.getAttribute("pn:deal")}`).toBe(true);
      }
      expect(ok.size).toBeGreaterThan(0);
      // The summary's price sits on data-obs, as on the page.
      const summary = parse(e.querySelector("summary")!.textContent);
      expect(summary.querySelector("[data-obs]")!.getAttribute("data-obs")).toBe(e.getAttribute("pn:obs"));
    }
    expect(checked).toBe(entries.length * 2);              // the title and the summary
    // Outside the entries the feed shows no price.
    const head = built().split("<entry")[0];
    expect(head).not.toMatch(/€/);
  });

  it("is empty, and dated by the data, when no promotion is live", () => {
    const none = { ...data, promotions: { ...data.promotions, promotions: data.promotions.promotions.map((p) => ({ ...p, live: false })) } };
    const xml = feedXml(none);
    expect(xml).not.toContain("<entry");
    expect(xml).toContain(`<updated>${data.meta.generated_at}</updated>`);
  });

  it("is linked from every page's head and footer; the home page and the record send to the page that explains it (D72)", () => {
    for (const path of builtPages()) {
      const doc = page(path);
      const link = doc.querySelector('head link[rel="alternate"][type="application/atom+xml"]');
      expect(link !== null && link.getAttribute("href") === FEED_PATH, path).toBe(true);
      expect(doc.querySelector(`footer a[data-feed-link][href="${FEED_PATH}"]`) !== null, path).toBe(true);
    }
    for (const path of ["/", "/promos/"]) {
      expect(text(page(path).querySelector('main [data-follow] a[href="/alertas/"]')!)).toBe("Como receber alertas");
    }
  });
});
