import { describe, expect, it } from "vitest";
import type { CalendarDay } from "../src/lib/contract";
import { alternativeWeeks } from "../src/lib/alternative-week";

const day: CalendarDay = {
  dep: "2026-12-30", ret: "2027-01-03", obs: 123, price: 50, airline: "FR", arrival_airport: "BVA",
  times: ["09:35", "15:50"], stops: 0, baggage: false, airline_link: "https://example.test/123",
};
const next: CalendarDay = {
  ...day, dep: "2027-01-06", ret: "2027-01-10", obs: 124, price: 45, airline_link: "https://example.test/124",
};
const previous: CalendarDay = {
  ...day, dep: "2026-12-23", ret: "2026-12-27", obs: 122, price: 44.01, airline_link: "https://example.test/122",
};

describe("flexible dates one week either side", () => {
  it("uses the cheapest matching return across the year and rounds the percentage down", () => {
    expect(alternativeWeeks([next, day, previous])).toEqual(new Map([[day.obs, { obs: 122, percent: 11 }]]));
    expect(alternativeWeeks([previous, day, { ...next, price: 44.01 }]).get(day.obs)?.obs).toBe(124);
    expect(alternativeWeeks([day, next]).get(day.obs)).toEqual({ obs: 124, percent: 10 });
  });

  it("needs both five euros and ten percent, with no rounding across either threshold", () => {
    expect(alternativeWeeks([{ ...day, price: 10 }, { ...next, price: 5.01 }]).size).toBe(0);
    expect(alternativeWeeks([{ ...day, price: 100 }, { ...next, price: 90.01 }]).size).toBe(0);
    expect(alternativeWeeks([{ ...day, price: 57.9 }, { ...next, price: 52.11 }]).get(123)?.percent).toBe(10);
  });

  it("will not trade a different airport, stay, schedule or uncertain terms for a lower fare", () => {
    const changes: Partial<CalendarDay>[] = [
      { dep: "2027-01-05" }, { ret: "2027-01-11" }, { obs: day.obs }, { arrival_airport: "ORY" },
      { airline: "TO" }, { times: ["09:30", "15:50"] }, { times: ["09:35", "15:40"] },
      { baggage: true }, { stops: 1 }, { price: 0 }, { price: Number.NaN }, { price: -1 },
    ];
    for (const change of changes) expect(alternativeWeeks([day, { ...next, ...change }]).size).toBe(0);
    const missing: Partial<CalendarDay>[] = [
      { baggage: null }, { stops: null }, { airline: null }, { arrival_airport: null },
      { airline_link: undefined }, { partner_link: "https://example.test/trip" },
      { times: undefined }, { times: ["25:88", "19:00"] },
    ];
    for (const change of missing) {
      expect(alternativeWeeks([{ ...day, ...change }, { ...next, ...change }]).size).toBe(0);
    }
  });

  it("keeps local hours across a clock change, with no mutation or cascading comparison", () => {
    const days = [
      { ...day, dep: "2027-03-26", ret: "2027-03-28", price: 99 },
      { ...next, dep: "2027-04-02", ret: "2027-04-04", price: 75 },
      { ...previous, dep: "2027-04-09", ret: "2027-04-11", price: 55 },
    ];
    const before = structuredClone(days);
    expect(alternativeWeeks(days)).toEqual(new Map([
      [123, { obs: 124, percent: 24 }], [124, { obs: 122, percent: 26 }],
    ]));
    expect(days).toEqual(before);
  });
});
