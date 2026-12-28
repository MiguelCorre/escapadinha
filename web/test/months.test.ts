// D68: an origin's prices by departure month (/partidas/<origem>/meses/). The rule
// (months.pricesByMonth) on small made-up routes, then the built pages against the committed
// fixtures: every row is the route's cheapest calendar day of that month, on its observation,
// the cheapest destination first, with a verdict only where the month can judge; no booking
// link; the pages that link to it.
import { describe, expect, it } from "vitest";
import type { CalendarDay, Route, SiteData } from "../src/lib/contract";
import { eur, monthYear } from "../src/lib/format";
import { MONTH_ROWS_SHOWN, pricedDestinations, pricesByMonth } from "../src/lib/months";
import { navSection } from "../src/lib/nav";
import { priceInsight } from "../src/lib/price-insight";
import { FIXTURES_DIR, loadSiteData } from "../src/lib/site-data";
import { builtPages, page, text } from "./html";

const data = loadSiteData(FIXTURES_DIR);
const det = data.meta.detector;

function route(key: string, city: string, calendar: CalendarDay[], over: Partial<Route> = {}): Route {
  const [origin, destination] = key.split("-");
  return { ...data.routes.routes[0], key, origin, destination, city, path: `/voos/${key.toLowerCase()}/`,
    status: "active", months: [], cheapest: null, calendar, demand: null, ...over } as Route;
}
const day = (dep: string, ret: string, price: number, obs: number): CalendarDay => ({ dep, ret, price, obs });
const withRoutes = (routes: Route[]): SiteData => ({ ...data, routes: { version: 1, routes } });

describe("pricesByMonth (D68)", () => {
  const routes = [
    route("LIS-AAA", "Atenas", [day("2027-01-10", "2027-01-14", 90, 1), day("2027-01-20", "2027-01-23", 70, 2),
      day("2027-02-03", "2027-02-06", 60, 3)]),
    route("LIS-BBB", "Berlim", [day("2027-01-05", "2027-01-08", 70, 4), day("2027-01-06", "2027-01-09", 70, 5)],
      { demand: { pax_month: 500, period: "2026-09", months: [] } }),
    route("LIS-CCC", "Colónia", [day("2027-02-01", "2027-02-03", 40, 6)], { status: "dormant" }),
    route("OPO-AAA", "Atenas", [day("2027-01-02", "2027-01-05", 10, 7)]),
  ];
  const groups = pricesByMonth(withRoutes(routes), "LIS");

  it("has one group per departure month, in order, one row per destination at its cheapest day", () => {
    expect(groups.map((g) => g.month)).toEqual(["2027-01", "2027-02"]);
    expect(groups[0].rows.map((r) => [r.route.key, r.day.obs, r.day.price, r.nights])).toEqual([
      ["LIS-BBB", 4, 70, 3],        // equal prices: the busier route first; its earlier day
      ["LIS-AAA", 2, 70, 3],
    ]);
    expect(groups[1].rows.map((r) => [r.route.key, r.day.obs])).toEqual([["LIS-AAA", 3]]);
  });

  it("leaves out dormant routes and other origins, and counts the destinations once", () => {
    expect(groups.flatMap((g) => g.rows.map((r) => r.route.key))).not.toContain("LIS-CCC");
    expect(pricedDestinations(groups)).toBe(2);
    expect(pricesByMonth(withRoutes(routes), "FAO")).toEqual([]);
    expect(pricedDestinations([])).toBe(0);
  });

  it("judges a row only when its month can (D58)", () => {
    expect(groups[0].rows.every((r) => r.insight === null)).toBe(true);      // no months on these routes
    const judged = route("LIS-DDD", "Dublin", [day("2027-01-10", "2027-01-13", 50, 8)],
      { months: [{ month: "2027-01", typical_low: 80, average: 90, days: det.min_baseline_days, confidence: "medium" }] });
    const [row] = pricesByMonth(withRoutes([judged]), "LIS")[0].rows;
    expect(row.insight).toEqual({ verdict: "baixo", month: "2027-01", typicalLow: 80, days: det.min_baseline_days });
  });
});

describe("the prices-by-month pages (D68)", () => {
  it("builds one page per origin at the contract's path, in the Partidas section", () => {
    for (const origin of data.origins.origins) {
      expect(origin.months_path).toBe(`${origin.path}meses/`);
      expect(builtPages()).toContain(origin.months_path);
      const doc = page(origin.months_path!);
      expect(text(doc.querySelector("h1")!)).toContain("mês a mês");
      expect(navSection(origin.months_path!)).toBe("partidas");
      expect(text(doc.querySelector('nav[aria-label="Caminho"]')!)).toBe(`Partidas › ${origin.name} › Mês a mês`);
    }
  });

  it("lists every month's destinations as the rule gives them, each price on its observation", () => {
    let rows = 0;
    for (const origin of data.origins.origins) {
      const groups = pricesByMonth(data, origin.iata);
      const doc = page(origin.months_path!);
      const sections = doc.querySelectorAll("[data-month]");
      expect(sections.map((s) => s.getAttribute("data-month"))).toEqual(groups.map((g) => g.month));
      groups.forEach((g, i) => {
        expect(text(sections[i].querySelector("h2")!).toLowerCase()).toBe(monthYear(g.month));
        const items = sections[i].querySelectorAll("[data-month-price]");
        expect(items.map((li) => li.getAttribute("data-route"))).toEqual(g.rows.map((r) => r.route.key));
        g.rows.forEach((r, j) => {
          const li = items[j];
          expect(li.querySelector("a")!.getAttribute("href")).toBe(
            `${r.route.path}?ida=${r.day.dep}&volta=${r.day.ret}#mes-${g.month}`);
          expect(text(li.querySelector(`[data-obs="${r.day.obs}"]`)!)).toBe(eur(r.day.price));
          // The row is the route's cheapest calendar day of the month.
          const inMonth = r.route.calendar.filter((d) => d.dep.startsWith(g.month));
          expect(Math.min(...inMonth.map((d) => d.price))).toBe(r.day.price);
          // A verdict only where price-insight gives one, its typical low on data-route.
          const insight = priceInsight(r.day.price, r.route, r.day.dep, det);
          const tag = li.querySelector("[data-verdict]");
          expect(tag?.getAttribute("data-verdict") ?? null, r.route.key).toBe(insight?.verdict ?? null);
          if (insight) expect(text(tag!.querySelector(`[data-route="${r.route.key}"]`)!)).toBe(eur(insight.typicalLow));
          rows += 1;
        });
        // Past the first rows the month folds into a native <details>, nothing lost.
        const folded = sections[i].querySelectorAll("[data-month-more] [data-month-price]").length;
        expect(folded).toBe(Math.max(0, g.rows.length - MONTH_ROWS_SHOWN));
      });
      expect(doc.querySelector('meta[name="robots"]')?.getAttribute("content")?.includes("noindex") ?? false)
        .toBe(groups.length === 0);
      if (groups.length === 0) expect(doc.querySelector("[data-no-month-prices]") !== null).toBe(true);
    }
    expect(rows).toBeGreaterThan(0);
  });

  it("has no booking link and says these are the prices of now, not promotions", () => {
    for (const origin of data.origins.origins) {
      const doc = page(origin.months_path!);
      expect(doc.querySelectorAll('a[rel~="sponsored"]')).toHaveLength(0);
      for (const a of doc.querySelectorAll("main a")) expect(a.getAttribute("href")!.startsWith("/") || a.getAttribute("href")!.startsWith("#")).toBe(true);
      if (pricesByMonth(data, origin.iata).length > 0) expect(text(doc.querySelector("main header")!)).toContain("Os preços mudam depressa. Confirma o valor antes de reservar.");
    }
  });

  it("only links to month pages with current fares from every navigation surface", () => {
    for (const origin of data.origins.origins) {
      const href = origin.months_path!;
      const offered = pricesByMonth(data, origin.iata).length > 0;
      expect(page(origin.path).querySelector(`[data-months-link] a[href="${href}"]`) !== null, origin.iata).toBe(offered);
      expect(page("/partidas/").querySelector(`a[data-months-link][href="${href}"]`) !== null, origin.iata).toBe(offered);
      expect(page("/").querySelector(`[data-origin-lows="${origin.iata}"] a[data-months-link][href="${href}"]`) !== null, origin.iata).toBe(offered);
      expect(page("/explorar/").querySelector(`[data-month-pages] a[href="${href}"]`) !== null, origin.iata).toBe(offered);
      const others = page(href).querySelectorAll("[data-other-origins] a").map((a) => a.getAttribute("href"));
      expect(others).toEqual(data.origins.origins.filter((o) => o.iata !== origin.iata && pricesByMonth(data, o.iata).length).map((o) => o.months_path));
    }
  });
});
