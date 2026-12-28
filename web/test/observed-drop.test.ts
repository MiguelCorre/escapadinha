// The route page's price-drop notice (D85), on the configured build: build-site.ts gives one
// route a drop, since no committed fixture has one. Every link of the drop feed must land on it.
import { parse } from "node-html-parser";
import { describe, expect, inject, it } from "vitest";
import type { PriceDrop } from "../src/lib/contract";
import { fareWeek } from "../src/lib/fare-week";
import { dropEntries } from "../src/lib/feed";
import { FIXTURES_DIR, loadSiteData } from "../src/lib/site-data";
import { DROP_PREVIOUS_OBS, DROP_PREVIOUS_PRICE, DROP_ROUTE, observedDrop } from "./build-site";
import { page, pageSource, text } from "./html";
import { traceableAmounts, untraceable } from "./trace";

const data = loadSiteData(FIXTURES_DIR);
const route = data.routes.routes.find((r) => r.key === DROP_ROUTE)!;
const current = route.cheapest!;
const built = (path: string) => parse(pageSource(path, inject("configuredDistDir")), { comment: false });
const notice = () => built(route.path).querySelector("[data-price-drop]")!;

describe("the price-drop notice on a route page (D85)", () => {
  it("binds the home card to both prices so an older tab cannot land on a different discount", () => {
    const link = built("/").querySelector(`[data-spot][data-route="${DROP_ROUTE}"] h3 a`)!;
    expect(link.getAttribute("href")).toBe(
      `${route.path}?descida=${current.obs}&anterior=${DROP_PREVIOUS_OBS}#descida`);
    const book = notice().querySelector("[data-cta]")!;
    expect(book.getAttribute("data-book-before")).toBe(current.departure);
  });

  it("is where the drop feed's links and the page's own jump link go", () => {
    const links = built("/alertas/descidas.xml").querySelectorAll("entry link").map((l) => new URL(l.getAttribute("href")!));
    expect(links.map((l) => l.pathname)).toEqual([route.path]);
    for (const link of links) {
      expect(link.hash).not.toBe("");
      expect(built(link.pathname).querySelector(`[data-price-drop] ${link.hash}`), link.href).not.toBeNull();
      expect(built(link.pathname).querySelector(`main a[href="${link.hash}"]`)).not.toBeNull();
    }
  });

  it("shows both prices on their own observations, the trip and the airline's link", () => {
    const prices = notice().querySelectorAll("s[data-obs], strong[data-obs]");
    expect(prices.map((p) => [p.getAttribute("data-obs"), text(p)])).toEqual([
      [String(DROP_PREVIOUS_OBS), `Mínimo anterior ${DROP_PREVIOUS_PRICE}\u00a0€`],
      [String(current.obs), `Preço observado ${current.price}\u00a0€`],
    ]);
    expect(text(notice().querySelector("h2")!)).toBe("O preço baixou 30%");
    expect(text(notice().querySelector("[data-arrival]")!)).toContain(`(${current.arrival_airport})`);
    expect(text(notice().querySelector("[data-cta]")!)).toContain(data.labels.disclosure.direct!);
    // A jump inside the page must have its target there.
    for (const a of notice().querySelectorAll('a[href^="#"]')) {
      expect(built(route.path).querySelector(a.getAttribute("href")!), a.getAttribute("href")).not.toBeNull();
    }
  });

  it("charts the seven recorded days and the current fare, and leaves the gaps blank", () => {
    const rows = notice().querySelectorAll("[data-fare-week] li");
    expect(rows).toHaveLength(8);
    expect(rows.map((r) => r.getAttribute("data-obs") ?? null)).toEqual(
      ["999102", null, "999103", String(DROP_PREVIOUS_OBS), null, "999104", null, String(current.obs)]);
    expect(rows.filter((r) => text(r).includes("Sem registo"))).toHaveLength(3);
    expect(rows.filter((r) => r.querySelector(".meter span"))).toHaveLength(5);
    const sample = structuredClone(data);
    sample.routes.routes.find((r) => r.key === DROP_ROUTE)!.drop = observedDrop(current);
    const chart = notice().querySelector("[data-fare-week]")!;
    expect(untraceable(chart.toString(), traceableAmounts(sample))).toEqual({ checked: 5, problems: [] });
  });

  it("is not on a route without a drop", () => {
    expect(page(route.path).querySelector("[data-price-drop]")).toBeNull();
    expect(page(route.path).querySelector('a[href="#descida"]')).toBeNull();
    expect(dropEntries(data)).toEqual([]);
  });

  it("refuses a chart whose week does not hold the reference price", () => {
    const day = (n: number) => `2026-10-${n}`;
    const previous = { ...current, obs: 7, price: 2 * current.price, fetched_at: `${day(28)}T15:00:00Z` };
    const week = [25, 26, 27, 28, 29, 30, 31].map((n) => ({ day: day(n),
      quote: { obs: n === 28 ? 7 : n, price: previous.price * (n === 28 ? 1 : 2), seen_at: `${day(n)}T15:00:00Z` } }));
    const drop: PriceDrop = { current, previous, week, days: 7, percent: 50, source: "ryanair",
      seen_at: current.fetched_at, booking_link: "https://www.ryanair.com/" };
    expect(fareWeek(drop).map((r) => r.width)).toEqual([100, 100, 100, 50, 100, 100, 100, 25]);
    expect(fareWeek({ ...drop, week: undefined })).toEqual([]);
    expect(() => fareWeek({ ...drop, previous: { ...previous, obs: 999 } })).toThrow("reference week");
    expect(() => fareWeek({ ...drop, week: week.toReversed() })).toThrow("reference week");
  });
});
