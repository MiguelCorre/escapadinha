import { parse } from "node-html-parser";
import { describe, expect, inject, it } from "vitest";
import type { PriceDrop } from "../src/lib/contract";
import { changedAlert } from "../src/lib/drop-alert";
import { dropEntries, dropFeed, dropFeedXml } from "../src/lib/feed";
import { eur } from "../src/lib/format";
import { FIXTURES_DIR, loadSiteData } from "../src/lib/site-data";
import { DROP_PREVIOUS_OBS, DROP_ROUTE } from "./build-site";
import { page, pageSource, text } from "./html";

const data = loadSiteData(FIXTURES_DIR);
const configured = (path: string) => parse(pageSource(path, inject("configuredDistDir")));
const route = data.routes.routes.find((r) => r.key === DROP_ROUTE)!;
const fixture = route.cheapest!;
const general = dropFeed();
const base = data.meta.base_url;

describe("independent price drop subscriptions", () => {
  it("serves a national feed and an exact partition by departure, even when empty", () => {
    const alerts = configured("/alertas/");
    const national = configured(general.path).querySelectorAll("entry");
    expect(national).toHaveLength(1);
    expect(text(alerts.querySelector("[data-drop-address]")!)).toBe(base + general.path);
    expect(text(alerts.querySelector("[data-drop-count]")!)).toContain("1 descida recente");
    expect(alerts.querySelector('[data-drop-open]')!.getAttribute("href")).toBe(general.path);
    expect(national[0].getAttribute("pn:obs")).toBe(String(fixture.obs));
    expect(national[0].getAttribute("pn:previous-obs")).toBe(String(DROP_PREVIOUS_OBS));
    const seen: string[] = [];
    for (const origin of data.origins.origins) {
      const feed = dropFeed(origin);
      const xml = configured(feed.path);
      const entries = xml.querySelectorAll("entry");
      expect(text(xml.querySelector("feed > id")!)).toBe(base + feed.path);
      expect(entries).toHaveLength(origin.iata === route.origin ? 1 : 0);
      expect(text(alerts.querySelector(`[data-origin-drops="${origin.iata}"]`)!)).toBe(base + feed.path);
      expect(page(origin.path).querySelector(`head link[rel="alternate"][href="${feed.path}"]`)).not.toBeNull();
      seen.push(...entries.map((e) => e.toString()));
    }
    expect(seen).toEqual(national.map((e) => e.toString()));
    expect(pageSource(general.path, inject("distDir"))).toBe(dropFeedXml(data));
  });

  it("escapes both HTML and XML, names a distant airport and preserves both observations", () => {
    const source = structuredClone(data);
    const item = source.routes.routes.find((r) => r.key === DROP_ROUTE)!;
    const current = { ...fixture, arrival_airport: "BVA", price: 39.98, airline: "FR" };
    const previous = { ...current, price: 60, obs: DROP_PREVIOUS_OBS };
    const drop: PriceDrop = { current, previous, days: 5, percent: 33, source: "ryanair",
      seen_at: current.fetched_at, booking_link: "https://www.ryanair.com/" };
    item.drop = drop;
    item.city = "A & B <teste>";
    source.labels.airports.BVA = { name: "Beauvais & Oise", remote: true };
    const [entry] = dropEntries(source);
    expect(entry.html).toContain("Beauvais &amp; Oise (BVA) · longe do centro");
    for (const o of [current, previous]) {
      expect(entry.html).toContain(`<span data-obs="${o.obs}">${eur(o.price)}</span>`);
    }
    const xml = dropFeedXml(source);
    expect(xml).toContain("A &amp; B &lt;teste&gt;");
    expect(xml).toContain("Beauvais &amp;amp; Oise");
    expect(xml).toContain(`?descida=${current.obs}&amp;anterior=${previous.obs}#descida`);
    expect(xml).not.toContain("pn:deal=");
    drop.seen_at = "2026-11-02T18:00:00Z";
    drop.previous = { ...previous, obs: previous.obs + 1 };
    const [again] = dropEntries(source);
    expect(again.id).toBe(entry.id);
    expect(again.url).not.toBe(entry.url);
    expect(again.updated).toBe(drop.seen_at);
    item.status = "dormant";
    expect(dropEntries(source)).toHaveLength(0);
  });
});

describe("a reader returning from a saved comparison", () => {
  it("verifies the exact two ids, and leaves a fragment target after the drop disappears", () => {
    const link = new URL(configured(general.path).querySelector("entry link")!.getAttribute("href")!);
    const current = configured(link.pathname).querySelector("[data-drop-alert]")!;
    expect(changedAlert(link.searchParams, current.getAttribute("data-current"), current.getAttribute("data-previous"))).toBe(false);
    const gone = page(link.pathname).querySelector("#descida[data-drop-alert]")!;
    expect(text(gone)).toContain("já não está em destaque");
    expect(changedAlert(link.searchParams)).toBe(true);
    expect(gone.querySelector("a")!.getAttribute("href")).toBe(route.path + "#titulo-calendario");
  });

  it("keeps ordinary visits and current matches intact", () => {
    for (const search of ["", "utm_campaign=test", "ida=2026-10-12&volta=2026-10-14",
      "anterior=2&descida=3&utm_source=rss"]) {
      expect(changedAlert(new URLSearchParams(search), "3", "2")).toBe(false);
    }
  });

  it.each(["descida=3", "anterior=2", "descida=1&anterior=2", "descida=3&anterior=1",
    "descida=3&anterior=2&descida=3", "anterior=2&anterior=1&descida=3", "descida=03&anterior=2",
    "descida=&anterior=2", "descida=2&anterior=3",
  ])("warns before showing another comparison for %s", (search) => {
    expect(changedAlert(new URLSearchParams(search), "3", "2")).toBe(true);
  });
});
