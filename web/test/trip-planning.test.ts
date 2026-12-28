import { describe, expect, it } from "vitest";
import { guideFlights, guideMonths, topicName } from "../src/lib/guide-flights";
import { matchesReading, normalizedWords } from "../src/lib/reading-search";
import { budgetQuote, cents, estimate, difference, unpairedCost, type BudgetInput } from "../src/lib/trip-budget";
import { FIXTURES_DIR, loadSiteData } from "../src/lib/site-data";
import { page } from "./html";

const fixture = loadSiteData(FIXTURES_DIR);
const trip: BudgetInput = { people: "3", fare: "49,90", extras: "15.50", transfers: "10",
  nights: "2", accommodation: "70", other: "12,01" };

describe("the local travel budget", () => {
  it("uses the chosen airports and both dates, even across a clock or year change", () => {
    const fare = { obs: "358", origin: "FAO", arrival: "BVA", fare: "49.9",
      dep: "2027-03-27", ret: "2027-03-29" };
    expect(budgetQuote(fare)).toEqual({ obs: "358", fare: "49,90", nights: "2",
      label: "FAO → BVA · 27/03/2027 a 29/03/2027" });
    expect(budgetQuote({ ...fare, arrival: undefined, dep: "2026-12-30", ret: "2027-01-03" }))
      .toMatchObject({ label: "Partida de FAO · 30/12/2026 a 03/01/2027", nights: "4" });
    for (const bad of [{ obs: "" }, { obs: "-1" }, { origin: "X" }, { arrival: "null" },
      { dep: "2027-02-29" }, { ret: "2027-03-26" }, { fare: "0" }, { fare: "43abc" },
      { ret: "2028-03-28" }, { ret: "" }]) {                       // over a year, no way back
      expect(budgetQuote({ ...fare, ...bad })).toBeNull();
    }
  });
  it("offers a local comparison only for routes with dates and keeps each quote on its own row", () => {
    for (const r of fixture.routes.routes) {
      const doc = page(r.path);
      expect(!!doc.querySelector("[data-budget]"), r.key).toBe(r.calendar.length > 0);
      for (const row of doc.querySelectorAll(".calendar-month input[data-id]")) {
        const day = r.calendar.find((d) => String(d.obs) === row.getAttribute("data-id"))!;
        expect(row.getAttribute("data-fare")).toBe(String(day.price));
        expect(row.getAttribute("data-arrival") ?? null).toBe(day.arrival_airport ?? null);
      }
      for (const button of doc.querySelectorAll("[data-budget-fill]")) {
        expect(button.hasAttribute("hidden")).toBe(true);
      }
    }
  });
  it("counts flights and transport per person but the room once per night", () => {
    const a = estimate(trip)!;
    expect(a).toEqual({ people: 3, total: 37821, perPerson: 12607, outsideFare: 22851 });
    const b = estimate({ ...trip, transfers: "0", accommodation: "85.01" })!;
    expect(difference(a, b)).toBe(-2);
    expect(difference(b, a)).toBe(2);
    expect(difference(a, a)).toBe(0);
  });
  it("does not claim savings when only one option includes a cost", () => {
    for (const key of ["extras", "transfers", "accommodation", "other"]) {
      const missing = { ...trip, [key]: " " };
      expect(unpairedCost(trip, missing)).toEqual({ key, option: "B" });
      expect(unpairedCost(missing, trip)).toEqual({ key, option: "A" });
      expect(unpairedCost(missing, missing)).toBeNull();
      expect(unpairedCost({ ...trip, [key]: "0" }, trip)).toBeNull();
    }
    expect(unpairedCost({ ...trip, nights: "0", accommodation: "" }, trip)).toBeNull();
    expect(unpairedCost({ ...trip, nights: "0", accommodation: "", other: "" }, trip)).toEqual({ key: "other", option: "A" });
  });
  it("accepts Portuguese decimals and treats only optional blanks as zero", () => {
    expect(cents(" 7,1 ")).toBe(710);
    expect(estimate({ ...trip, fare: "0,01", nights: "0", extras: "", transfers: "", other: "" })?.total).toBe(3);
    for (const bad of ["", "4.", "12e3", "-5", "1.202,05", "4,400", "NaN", "2 500", "1000000"]) {
      expect(cents(bad)).toBeNull();
      expect(estimate({ ...trip, fare: bad })).toBeNull();
    }
    for (const bad of [{ people: "0" }, { people: "3,5" }, { nights: "-1" }, { nights: "366" }, { other: "-1" }]) {
      expect(estimate({ ...trip, ...bad })).toBeNull();
    }
    expect(estimate({ ...trip, nights: "365" })).not.toBeNull();
  });
  it("starts without a quote, a tracking script, or a request to an external calculator", () => {
    const ui = page("/dicas/").querySelector("[data-budget]")!;
    expect(ui.querySelector("form")!.hasAttribute("action")).toBe(false);
    expect(ui.querySelector("input[name=A-fare]")!.hasAttribute("value")).toBe(false);
    expect(ui.querySelector("script[src]")).toBeNull();
    expect(ui.querySelectorAll("output")).toHaveLength(2);
  });
});

describe("reading a guide", () => {
  it("matches an airport code or separate words regardless of accents and intersects filters", () => {
    const text = normalizedWords("São Miguel em 3 dias, Sete Cidades e lagoas · PDL");
    expect(matchesReading(text, "pdl SAO cidades", "3", "3", ["OPO"], "OPO")).toBe(true);
    expect(matchesReading(text, "lagoas", "3", "2", ["OPO"], "")).toBe(false);
    expect(matchesReading(text, "", "3", "", ["OPO"], "LIS")).toBe(false);
    expect(matchesReading(text, "Londres", "3", "", [], "")).toBe(false);
    expect(topicName("telemovel")).toBe("Telemóvel");
  });
  it("links to an affordable relevant stay, never a much longer fare, a dormant route or a different airport", () => {
    const r = fixture.routes.routes.find((r) => r.key === "LIS-PAR")!;
    const sample = { ...r, status: "active" as const, calendar: [
      { dep: "2027-01-11", ret: "2027-01-18", obs: 7, price: 19 },
      { dep: "2027-01-11", ret: "2027-01-12", obs: 1, price: 29 },
      { dep: "2027-01-23", ret: "2027-01-25", obs: 2, price: 49 },
      { dep: "2027-02-11", ret: "2027-02-15", obs: 4, price: 42 },
    ] };
    const data = { ...fixture, routes: { ...fixture.routes, routes: [sample,
      { ...sample, status: "dormant" as const, origin: "FAO" }, { ...sample, destination: "OPO" }] } };
    expect(guideFlights(data, "PAR", 3)).toEqual([
      { day: sample.calendar[3], origin: "LIS", from: "De Lisboa", nights: 4,
        path: r.path + "?ida=2027-02-11&volta=2027-02-15#mes-2027-02" },
    ]);
    expect(guideFlights(data, "PAR", 12)).toEqual([]);
    // One night less or more than the itinerary still fits it: 2 to 4 nights above, 1 night here.
    expect(guideFlights(data, "PAR", 2).map((f) => [f.nights, f.day.price])).toEqual([[1, 29]]);
    expect(guideFlights(data, "OPO", 3).map((f) => f.day.obs)).toEqual([4]);
  });
  it("keeps all reviewed entries and all article anchors reachable without the search script", () => {
    const listing = page("/roteiros/").querySelector("[data-reading-search]")!;
    expect(listing.querySelectorAll("[data-reading]").length).toBeGreaterThan(1);
    expect(listing.querySelectorAll("[data-reading][hidden]")).toHaveLength(0);
    expect(listing.querySelector('input[type="search"]')).not.toBeNull();
    const card = listing.querySelector("[data-flight]")!;
    expect(card.getAttribute("data-obs")).toBeTruthy();
    expect(card.getAttribute("href")).toMatch(/\?ida=[\d-]+&volta=[\d-]+#mes-[\d-]+$/);
  });

  it("compares only full future months from the same origin with enough evidence", () => {
    const r = fixture.routes.routes.find((route) => route.key === "LIS-PAR")!;
    const month = (month: string, value: number) => ({
      month, typical_low: value, average: value + 5, days: 12, confidence: "medium" as const,
    });
    const months = [
      month("2026-06", 19), month("2026-07", 24), month("2026-08", 70),
      { ...month("2026-09", 32), confidence: "low" as const },
      { ...month("2026-10", 50), typical_low: null }, month("2026-11", 55),
    ];
    const sample = { ...r, status: "active" as const, months };
    const data = {
      ...fixture, meta: { ...fixture.meta, generated_at: "2026-06-30T23:15:00Z" }, // July in Lisbon
      routes: { ...fixture.routes, routes: [sample,
        { ...sample, status: "dormant" as const, origin: "FAO" },
        { ...sample, origin: "OPO", months: months.slice(0, -1) }] },
    };
    expect(guideMonths(data, "PAR")).toEqual([{
      key: r.key, from: "De Lisboa", path: `${r.path}#titulo-meses`,
      months: [
        { month: "2026-11", label: "novembro de 2026", typicalLow: "55 €" },
        { month: "2026-08", label: "agosto de 2026", typicalLow: "70 €" },
      ],
    }]);
    expect(guideMonths(data, "XXX")).toEqual([]);
    // The exported fixture is already in November. Both origins only have December left.
    expect(guideMonths(fixture, "PAR")).toEqual([]);
    expect(page("/roteiros/paris-em-3-dias/").querySelector("[data-guide-months]")).toBeNull();
  });
});
