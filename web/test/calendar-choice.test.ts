// @vitest-environment jsdom
// @vitest-environment-options {"url": "https://site.test/"}
// The price calendar's script on a built route page (D92, D95, D107, D110): whatever the visitor
// picks, or the address asks for, the price, the dates, the links, the budget and the address
// belong to the same observation. Expected values come from the contract JSON, not from the page.
import { readFileSync } from "node:fs";
import { afterEach, describe, expect, inject, it, vi } from "vitest";
import type { CalendarDay } from "../src/lib/contract";
import { AIRLINE_REL, CTA_REL } from "../src/lib/cta";
import { setupCalendar } from "../src/lib/calendar-choice";
import { AIRLINE_WEEKS, CALENDAR_ROUTE, PARTNER_DAY, airlineLinkOn } from "./build-site";
import { address, one, scrolledTo, seen, visit } from "./dom";

const NOW = "2026-11-01T12:00:00Z";
const ROUTE = JSON.parse(readFileSync("../contract/site/v1/fixtures/routes.json", "utf8")).routes
  .find((r: { key: string }) => r.key === CALENDAR_ROUTE);
const DAYS: CalendarDay[] = ROUTE.calendar;
const PATH: string = ROUTE.path;
const day = (dep: string) => DAYS.find((d) => d.dep === dep)!;
const isAirline = (d: CalendarDay) => d.dep in AIRLINE_WEEKS;

function open(query = "", now = NOW) {
  visit(PATH + query, inject("configuredDistDir"), now);
  setupCalendar();
}
const input = (d: CalendarDay) => one<HTMLInputElement>(`input[data-id="${d.obs}"]`);
const month = (d: CalendarDay) => input(d).closest<HTMLElement>(".calendar-month")!;
function choose(d: CalendarDay) {
  input(d).checked = true;
  input(d).dispatchEvent(new Event("change", { bubbles: true }));
}
const links = (root: ParentNode) => Array.from(root.querySelectorAll<HTMLAnchorElement>(
  "[data-airline] a, [data-partner-choice] a, [data-transfer-choice] a"), (a) => a.href);
/** The month shows no trip at all: no price, no link to buy, nothing for the budget to read. */
function expectNoTrip(root: HTMLElement) {
  expect(root.querySelectorAll("input:checked").length).toBe(0);
  expect(one<HTMLOutputElement>("output", root).hidden).toBe(true);
  expect(links(root)).toEqual([]);
  for (const slot of root.querySelectorAll<HTMLElement>("[data-budget-buttons], [data-week-choice], [data-calendar-search]")) {
    expect(slot.hidden).toBe(true);
    expect([slot.dataset.obs, slot.dataset.fare, slot.dataset.dep, slot.dataset.ret]).toEqual(Array(4).fill(undefined));
  }
}

afterEach(() => { vi.useRealTimers(); });

describe("choosing a day in the price calendar", () => {
  it("opens each month on its cheapest day, with that day's own price", () => {
    open();
    const months = new Set(DAYS.map((d) => d.dep.slice(0, 7)));
    expect(document.querySelectorAll(".calendar-month").length).toBe(months.size);
    for (const m of months) {
      const inMonth = DAYS.filter((d) => d.dep.startsWith(m));
      const box = document.getElementById(`mes-${m}`)!;
      const chosen = inMonth.find((d) => String(d.obs) === one("output strong", box).dataset.obs)!;
      expect(chosen.price, m).toBe(Math.min(...inMonth.map((d) => d.price)));
      expect(input(chosen).checked && !input(chosen).disabled).toBe(true);
      expect(one("[data-day-list]", box).hidden).toBe(true);        // the list is for no JavaScript
    }
    expect(address()).toBe(PATH);                                   // nothing was chosen yet
    expect(one("[data-trip-unavailable]").hidden).toBe(true);
    expect(one("[data-week-help]").hidden).toBe(false);
  });

  it("shows one observation everywhere, whichever day is picked", () => {
    open();
    for (const d of [...DAYS, ...[...DAYS].reverse()]) {
      choose(d);
      const box = month(d);
      const price = one("output strong", box);
      expect([price.dataset.obs, seen(price)]).toEqual([String(d.obs), `${d.price} €`]);
      expect(one("output", box).hidden).toBe(false);
      const [, dep, ret] = one("output [data-trip]", box).textContent!.match(/, (\d+) \S+ → \S+, (\d+) /)!;
      expect([Number(dep), Number(ret)]).toEqual([Number(d.dep.slice(8)), Number(d.ret.slice(8))]);
      expect({ ...one("[data-budget-buttons]", box).dataset }).toMatchObject(
        { obs: String(d.obs), fare: String(d.price), dep: d.dep, ret: d.ret });
      expect(address()).toBe(`${PATH}?ida=${d.dep}&volta=${d.ret}#mes-${d.dep.slice(0, 7)}`);
      const buy = links(box).filter((href) => href.startsWith("https:") && !href.startsWith("https://site.test"));
      expect(buy, d.dep).toEqual(isAirline(d) ? [airlineLinkOn(d.dep)] : d.obs === PARTNER_DAY.obs ? [PARTNER_DAY.link] : []);
      expect(one("[data-calendar-search]", box).hidden).toBe(buy.length > 0);
    }
  });

  it("gives each seller its own link attributes, label and disclosure", () => {
    open();
    choose(day("2026-12-12"));
    const box = month(day("2026-12-12"));
    const airline = one<HTMLAnchorElement>("[data-airline] a", box);
    expect([airline.target, airline.rel, seen(airline)]).toEqual(["_blank", AIRLINE_REL, "Ver estas datas na Ryanair →"]);
    expect(one("[data-airline]", box).hidden).toBe(false);
    expect(one("[data-partner-choice]", box).hidden).toBe(true);
    const arrival = one<HTMLAnchorElement>("[data-transfer-choice] a", box);
    expect([arrival.getAttribute("href"), arrival.target]).toEqual(["#chegar-BCN", ""]);
    expect(document.querySelector("#chegar-BCN")).not.toBeNull();
    expect(seen(one("output [data-more]", box))).toContain("Chegada a El Prat (BCN)");

    choose(day(PARTNER_DAY.dep));
    const partner = one<HTMLAnchorElement>("[data-partner-choice] a", box);
    expect([partner.target, partner.rel]).toEqual(["_blank", CTA_REL]);
    expect(one("[data-airline]", box).hidden).toBe(true);
    expect(one("output [data-more]", box).textContent).not.toContain("El Prat");   // the other day's terms
    expect(box.querySelector("[data-transfer-choice] a")).toBeNull();  // this fare names no airport
    expect(one("[data-budget-buttons]", box).dataset.arrival).toBe("");
  });
});

describe("a trip in the address", () => {
  it("selects exactly that trip, not the month's cheapest, and goes to its month", () => {
    open("?ida=2026-12-05&volta=2026-12-08");
    const wanted = day("2026-12-05");
    expect(input(wanted).checked).toBe(true);
    expect(one("output strong", month(wanted)).dataset.obs).toBe(String(wanted.obs));
    expect(address()).toBe(`${PATH}?ida=2026-12-05&volta=2026-12-08#mes-2026-12`);
    expect(scrolledTo).toEqual([month(wanted)]);
    expect(one("[data-trip-unavailable]").hidden).toBe(true);
  });

  it.each(["#orcamento", "#titulo-pesquisa", "#chegar-BCN", "#mes-2026-12"])(
    "leaves a visitor who asked for %s where they are", (anchor) => {
      const url = `?ida=2026-12-05&volta=2026-12-08${anchor}`;
      open(url);
      expect(document.getElementById(anchor.slice(1))).not.toBeNull();
      expect(address()).toBe(PATH + url);
      expect(scrolledTo).toEqual([]);
    });

  it.each([
    ["another return", "?ida=2026-12-05&volta=2026-12-09"], ["no return", "?ida=2026-12-05"],
    ["only a return", "?volta=2026-12-08"], ["empty", "?ida=&volta="],
    ["two departures", "?ida=2026-12-05&ida=2026-12-12&volta=2026-12-08"],
    ["two returns", "?ida=2026-12-05&volta=2026-12-08&volta=2026-12-08"],
    ["not a date", "?ida=%3Cb%3E&volta=2026-12-08"],
  ])("never replaces an unavailable trip with another one: %s", (_, query) => {
    open(`${query}#mes-2026-12`);
    for (const box of document.querySelectorAll<HTMLElement>(".calendar-month")) expectNoTrip(box);
    const notice = one("[data-trip-unavailable]");
    expect(notice.hidden).toBe(false);
    expect(document.activeElement).toBe(notice);
    expect(scrolledTo).toEqual([notice]);
    expect(address()).toBe(`${PATH}${query}#outras-datas`);           // the request stays on a reload
    expect(one("[data-cheapest]").hidden).toBe(true);

    choose(day("2026-12-12"));                                        // the visitor picks another day
    expect(notice.hidden).toBe(true);
    expect(one("[data-cheapest]").hidden).toBe(false);
    expect(address()).toBe(`${PATH}?ida=2026-12-12&volta=2026-12-15#mes-2026-12`);
  });

  it("treats a departure today or earlier as unavailable, on Lisbon's day", () => {
    const trip = "?ida=2026-12-12&volta=2026-12-15";
    open(trip, "2026-12-11T23:59:00Z");                               // the eve in Lisbon too
    expect(input(day("2026-12-12")).checked).toBe(true);
    open(trip, "2026-12-12T00:01:00Z");
    expect(input(day("2026-12-12")).checked).toBe(false);
    expect(one("[data-trip-unavailable]").hidden).toBe(false);
    // One message is enough: "the departure day has come" is for a trip the page had selected.
    for (const past of document.querySelectorAll<HTMLElement>("[data-past-choice]")) expect(past.hidden).toBe(true);
  });
});

describe("a page that stays open", () => {
  const late = "2026-12-11T23:58:30Z";
  const wake: Record<string, () => void> = {
    "the clock passes midnight": () => vi.advanceTimersByTime(120_000),
    "the page comes back from the history": () => {
      vi.setSystemTime("2026-12-12T09:00:00Z");
      window.dispatchEvent(new Event("pageshow"));
    },
    "the visitor returns to the tab": () => {
      vi.setSystemTime("2026-12-12T09:00:00Z");
      document.dispatchEvent(new Event("visibilitychange"));
    },
  };
  it.each(Object.keys(wake))("drops a trip that departs today when %s", (how) => {
    open("?ida=2026-12-12&volta=2026-12-15", late);
    const box = month(day("2026-12-12"));
    expect(links(box)).toContain(airlineLinkOn("2026-12-12"));
    expect(one("[data-past-choice]", box).hidden).toBe(true);
    wake[how]();
    expectNoTrip(box);
    expect(input(day("2026-12-12")).disabled).toBe(true);
    expect(one("[data-past-choice]", box).hidden).toBe(false);
    choose(day("2026-12-19"));
    expect(one("[data-past-choice]", box).hidden).toBe(true);
    expect(links(box)).toContain(airlineLinkOn("2026-12-19"));
  });

  it("looks at the clock again when a day is picked", () => {
    open("", late);
    vi.setSystemTime("2026-12-12T09:00:00Z");                         // no timer or event in between
    choose(day("2026-12-12"));
    expectNoTrip(month(day("2026-12-12")));
    expect(address()).toBe(PATH);
  });

  it("changes nothing while it is still the same day", () => {
    open("?ida=2026-12-12&volta=2026-12-15", "2026-12-11T09:00:00Z");
    vi.advanceTimersByTime(3_600_000);
    expect(input(day("2026-12-12")).checked).toBe(true);
  });

  it("never offers a day that has gone", () => {
    open("", "2026-12-12T09:00:00Z");
    for (const d of DAYS) {
      expect([input(d).disabled, input(d).hasAttribute("data-past")], d.dep).toEqual(Array(2).fill(d.dep <= "2026-12-12"));
    }
    expectNoTrip(document.getElementById("mes-2026-11")!);
  });
});

describe("the cheaper week with the same flights (D107)", () => {
  const box = () => one("[data-week-choice]", month(day("2026-12-05")));

  it.each([
    ["2026-12-05", "Uma semana depois · 34% menos"], ["2026-12-19", "Uma semana antes · 38% menos"],
  ])("shows the other trip's own price, dates and link next to %s", (dep, label) => {
    open();
    choose(day(dep));
    expect(box().hidden).toBe(false);
    expect(seen(one("[data-week-label]", box()))).toBe(label);
    expect(seen(one("[data-week-price]", box()))).toBe("49 €");
    expect(seen(one("[data-week-dates]", box()))).toMatch(/12 dez.* → .*15 dez/);
    expect({ ...box().dataset }).toMatchObject(
      { obs: "72959", fare: "49", dep: "2026-12-12", ret: "2026-12-15", arrival: "BCN", origin: "LIS" });
    expect(one("[data-week-link] a", box()).getAttribute("href"))
      .toBe(`${PATH}?ida=2026-12-12&volta=2026-12-15#mes-2026-12`);
  });

  it("goes away with a day that has none, and never offers a week that has departed", () => {
    open();
    choose(day("2026-12-05"));
    for (const dep of ["2026-12-12", PARTNER_DAY.dep]) {
      choose(day(dep));
      expect(box().hidden).toBe(true);
      expect(box().dataset.obs).toBeUndefined();
      expect(box().querySelector("[data-week-link] a")).toBeNull();
    }
    open("?ida=2026-12-19&volta=2026-12-22", "2026-12-12T09:00:00Z");
    expect(input(day("2026-12-19")).checked).toBe(true);
    expect(box().hidden).toBe(true);
  });
});
