import { describe, expect, it } from "vitest";
import { calendarHtml, calendarSearch } from "../src/lib/calendar-search";
import { type CalendarRoute, type IslandConfig } from "../src/lib/explorer-data";
import { explore, fridayTrip, hasPartner, NO_FILTERS } from "../src/lib/explorer";
import { searchQuery } from "../src/lib/explorer-island";
import { fareWeek } from "../src/lib/fare-week";
import { fridayHighlights, highlightedFare, spotlight } from "../src/lib/spotlight";
import { FIXTURES_DIR, loadSiteData } from "../src/lib/site-data";
import type { LowPriceRow, PriceDrop } from "../src/lib/contract";
import { page } from "./html";

const routes: CalendarRoute[] = [
  { key: "LIS-AMS", city: "Amesterdão", path: "/voos/lisboa-amesterdao/", days: [
    { obs: 43, dep: "2027-01-19", ret: "2027-01-23", price: 64, stops: 0 },
    { obs: 47, dep: "2027-01-22", ret: "2027-01-24", price: 48, stops: 1 },
  ] },
  { key: "LIS-MAD", city: "Madrid", path: "/voos/lisboa-madrid/", days: [
    { obs: 41, dep: "2027-01-08", ret: "2027-01-10", price: 50, stops: null },
  ] },
];
const config: IslandConfig = {
  generatedAt: "2026-11-02T10:00:00Z",
  defaultOrigin: "LIS", origins: [], pontes: [],
  ferias: [{ slug: "jan", window: { start: "2027-01-18", end: "2027-01-23" } }],
};

describe("calendar mode", () => {
  it("names the actual airport, warns for distant arrivals and escapes its name", () => {
    const day = { ...routes[0].days[1], arrival_airport: "BVA" };
    const results = [{ route: routes[0], day, dates: 1 }];
    const html = calendarHtml(results, { BVA: { name: "Beauvais & <Paris>", remote: true } });
    expect(html).toContain("Beauvais &amp; &lt;Paris&gt; (BVA)");
    expect(html).toContain("longe do centro");
    expect(calendarHtml(results)).toContain("Chegada a BVA");
    expect(calendarHtml(results)).not.toContain("longe do centro");
  });
  it("only calls the same Friday-to-Sunday pair with both late departures a match", () => {
    const friday = { dep: "2027-01-22", ret: "2027-01-24" };
    expect(fridayTrip(friday)).toBe(false);
    expect(fridayTrip({ ...friday, times: ["16:59", "22:30"] })).toBe(false);
    expect(fridayTrip({ ...friday, times: ["18:00", "15:59"] })).toBe(false);
    expect(fridayTrip({ ...friday, ret: "2027-01-31", times: ["17:00", "16:00"] })).toBe(false);
    expect(fridayTrip({ dep: "2027-01-23", ret: "2027-01-25", times: ["17:00", "16:00"] })).toBe(false);
    const filter = { ...NO_FILTERS, fridayEvening: true };
    const route: CalendarRoute = { ...routes[0], days: [{ ...routes[0].days[1], times: ["17:00", "16:00"] }] };
    const matches = calendarSearch([route, routes[1]], filter, config, "preco");
    expect(matches.map((m) => m.day.obs)).toEqual([47]);
    expect(calendarHtml(matches)).toContain("Ida às 17:00 · Volta às 16:00");
    const row: LowPriceRow = [47, "AMS", 48, friday.dep, friday.ret, null, "2026-12-19T10:27:00Z",
      "FR", 0, "AMS", 108, null];
    expect(explore([row], filter, [], {}, [], "preco", { 44: ["17:00", "16:00"] })).toEqual([]);
    expect(explore([row], filter, [], {}, [], "preco", { 47: ["17:00", "16:00"] })).toHaveLength(1);
  });
  it("uses the cheapest matching day per route, with the same trip filters as the usual list", () => {
    const found = calendarSearch(routes, NO_FILTERS, config, "preco");
    expect(found.map((r) => [r.day.obs, r.dates])).toEqual([[47, 2], [41, 1]]);
    expect(calendarSearch(routes, { ...NO_FILTERS, directOnly: true }, config, "preco").map((r) => r.day.obs)).toEqual([43]);
    expect(calendarSearch(routes, { ...NO_FILTERS, ferias: "jan" }, config, "preco").map((r) => r.day.obs)).toEqual([43]);
    expect(calendarSearch(routes, { ...NO_FILTERS, maxPrice: 49, weekendOnly: true }, config, "preco"))
      .toEqual([{ ...found[0], dates: 1 }]);
    expect(calendarSearch(routes, NO_FILTERS, config, "data")).toEqual(found.slice().reverse());
    const html = calendarHtml(found);
    expect(html).toContain('data-obs="47"');
    expect(html).toContain('/voos/lisboa-amesterdao/?ida=2027-01-22&amp;volta=2027-01-24#mes-2027-01');
    expect(html).not.toContain("sponsored");
    expect(html).not.toContain("%");
  });
  it("serialises filters only, without sending cookies or links to a third party", () => {
    const form = new FormData();
    for (const [k, v] of [["origem", "OPO"], ["mostrar", "baixos"], ["mes", ""], ["diretos", "on"], ["ordem", "preco"]]) {
      form.set(k, v);
    }
    expect(searchQuery(form)).toBe("origem=OPO&diretos=1");
    form.set("ida", "2027-01-19");
    form.set("volta", "2027-01-23");
    expect(searchQuery(form)).toBe("origem=OPO&diretos=1&ida=2027-01-19&volta=2027-01-23");
  });
  it("applies both inclusive bounds before choosing a cheaper date, in both modes", () => {
    const days = { ...NO_FILTERS, earliest: "2027-01-19", latest: "2027-01-23" };
    const hits = (filters: typeof NO_FILTERS) => calendarSearch(routes, filters, config, "preco").map((r) => r.day.obs);
    expect(hits(days)).toEqual([43]);
    expect(hits({ ...days, latest: null })).toEqual([47]);
    expect(hits({ ...days, earliest: null })).toEqual([41, 43]);
    const rows = routes.flatMap((r) => r.days.map((d): LowPriceRow =>
      [d.obs, r.key.slice(4), d.price, d.dep, d.ret, null, "2026-12-27T00:00Z", "FR", d.stops ?? null, null, 85, null]));
    expect(explore(rows, days, []).map((r) => r.row[0])).toEqual([43]);
  });
});

it("only indicates partner links when at least one of the visible buttons is a partner link", () => {
  const a: LowPriceRow = [11, "BCN", 50, "2027-01-23", "2027-01-26", null, "2026-12-27T00:00Z",
    "FR", 0, "BCN", 60, "https://www.ryanair.com/", false, null, "airline"];
  const b: LowPriceRow = [12, "PAR", 55, "2027-01-11", "2027-01-16", null, "2026-12-27T00:00Z",
    "TP", 0, "ORY", 95, "https://example.com/partner"];
  const res = explore([a, b], NO_FILTERS, []);
  expect(hasPartner(res)).toBe(true);
  expect(hasPartner([res[0]])).toBe(false);
  expect(hasPartner([])).toBe(false);
  expect(explore([a, b], NO_FILTERS, [], {}, [], "data")[0].row[0]).toBe(12);
  expect(explore([a, b], NO_FILTERS, [], {}, [], "desconto")[0].row[0]).toBe(12);
});

it("distinguishes calendar highlights from measured drops and avoids repeating a destination", () => {
  const data = loadSiteData(FIXTURES_DIR);
  const items = spotlight(data);
  expect(items.length).toBe(6);
  expect(new Set(items.map((x) => x.route.destination)).size).toBe(items.length);
  expect(items.every((x) => !x.drop && x.route.cheapest === x.offer)).toBe(true);
  const home = page("/");
  for (const { route, offer } of items) {
    const link = home.querySelector(`[data-spot][data-route="${route.key}"] h3 a`)!;
    expect(link.getAttribute("href")).toBe(
      `${route.path}?ida=${offer.departure}&volta=${offer.return}#mes-${offer.departure.slice(0, 7)}`);
  }
  const stale = structuredClone(data);
  const lost = items[0].route.key;
  stale.routes.routes.find((r) => r.key === lost)!.calendar = [];
  expect(spotlight(stale).some((item) => item.route.key === lost)).toBe(false);
  // The card's link opens one calendar entry: the same observation, at the same price, on the same days.
  const { calendar } = items[0].route;
  const mine = calendar.findIndex((d) => d.obs === items[0].offer.obs);
  for (const change of [{ price: 1 }, { obs: 1 }, { dep: "2027-01-01" }, { ret: "2027-12-31" }]) {
    const moved = { ...items[0].route, calendar: calendar.map((d, i) => i === mine ? { ...d, ...change } : d) };
    expect(highlightedFare(moved), JSON.stringify(change)).toBeUndefined();
  }
  expect(highlightedFare(items[0].route)!.href).toContain(`ida=${items[0].offer.departure}`);
  const current = items[0].offer;
  const drop: PriceDrop = { current, previous: { ...current, obs: 6, price: current.price * 2 },
    days: 5, percent: 50, source: "ryanair", seen_at: current.fetched_at, booking_link: "https://www.ryanair.com/" };
  const routes = data.routes.routes.map((r) => r.key === current.route ? { ...r, drop } : r);
  expect(spotlight({ ...data, routes: { ...data.routes, routes } }).map((x) => x.drop)).toEqual([drop]);
});

it("offers Friday filters only for origins with a qualifying observation", () => {
  const data = loadSiteData(FIXTURES_DIR);
  expect(fridayHighlights(data)).toEqual({ origins: [], items: [] });
  const eligible = data.routes.routes.filter((r) => r.status === "active");
  const first = eligible[0];
  const other = eligible.find((r) => r.origin !== first.origin && r.destination !== first.destination)!;
  const day = { ...routes[0].days[1], times: ["18:25", "17:45"] as [string, string] };
  const active = [{ ...first, calendar: [{ ...day, price: 99 }, day] }, { ...other, calendar: [day] },
    { ...other, calendar: [{ ...day, price: 1 }], status: "dormant" as const }];
  const { origins, items } = fridayHighlights({ ...data, routes: { ...data.routes, routes: active } });
  expect(origins.map((o) => o.iata).sort()).toEqual([first.origin, other.origin].sort());
  expect(items.map((item) => item.day.price)).toEqual([48, 48]);
});

it("charts only the seven recorded UTC days and a distinct current fare, keeping gaps", () => {
  const [item] = spotlight(loadSiteData(FIXTURES_DIR));
  const current = item.offer;
  const prior = { ...current, obs: 7, price: 2 * current.price, fetched_at: "2026-10-28T15:00:00Z" };
  const week = [26, 27, 28, 29, 30, 31, 1].map((n, i) => {
    const day = n === 1 ? "2026-11-01" : "2026-10-" + n;
    return { day, quote: i % 2 ? null : { obs: 5 + i, price: i === 2 ? prior.price : 2 * prior.price,
      seen_at: day + "T15:00:00Z" } };
  });
  const drop: PriceDrop = { current, previous: prior, week, days: 4, percent: 50, source: "ryanair",
    seen_at: "2026-11-03T08:30:00Z", booking_link: "https://www.ryanair.com/" };
  expect(fareWeek(drop).map((r) => r.width)).toEqual([100, null, 50, null, 100, null, 100, 25]);
  expect(fareWeek({ ...drop, week: undefined })).toEqual([]);
  expect(() => fareWeek({ ...drop, days: 5 })).toThrow("reference week");
  expect(() => fareWeek({ ...drop, week: week.toReversed() })).toThrow("reference week");
  expect(() => fareWeek({ ...drop, previous: { ...prior, obs: 999 } })).toThrow("reference week");
  expect(() => fareWeek({ ...drop, previous_seen_at: "2026-10-28T15:00:01Z" })).toThrow("reference week");
});
