// @vitest-environment jsdom
// @vitest-environment-options {"url": "https://site.test/"}
// D110: a page can stay open, or stay in a cache, past a trip's departure. On that day (Lisbon)
// its booking controls leave; the price stays, with the time it was seen. Other trips keep theirs.
import { afterEach, describe, expect, inject, it, vi } from "vitest";
import { retireDepartures } from "../src/lib/found-ago";
import { AIRLINE_WEEKS } from "./build-site";
import { seen, visit } from "./dom";

const NOTICE = "A data de partida já chegou. Escolhe outra viagem.";
const actions = () => [...document.querySelectorAll<HTMLElement>("[data-book-before]")];
const days = () => [...new Set(actions().map((a) => a.dataset.bookBefore!))].sort();
const budgets = () => [...document.querySelectorAll<HTMLElement>("[data-budget-buttons]")];
const notices = () => [...document.querySelectorAll("span")].filter((s) => seen(s) === NOTICE);
const shownPrices = () => [...document.querySelectorAll("[data-obs]")].map((e) => seen(e)).filter((t) => t.includes("€"));
const open = (path: string, now: string) => {
  visit(path, inject("configuredDistDir"), now);
  return () => retireDepartures(document, new Date());
};

afterEach(() => { vi.useRealTimers(); });

describe("a trip whose departure day has come", () => {
  it.each(["/voos/porto-paris/", "/promos/405-porto-paris/"])("on %s leaves its price and no way to book it", (path) => {
    const run = open(path, "2026-11-01T12:00:00Z");
    run();
    const before = days(), count = actions().length, prices = shownPrices();
    expect(before).toEqual(["2026-11-20", "2026-11-25", "2026-12-11", "2026-12-12"]);
    expect(notices()).toEqual([]);

    vi.setSystemTime(new Date("2026-11-20T00:30:00Z"));
    const leaving = actions().filter((a) => a.dataset.bookBefore === before[0]);
    const booking = leaving.filter((a) => !a.hasAttribute("data-budget-buttons"));
    const budget = leaving.filter((a) => a.hasAttribute("data-budget-buttons"));
    expect(booking.length).toBeGreaterThan(0);
    run();
    expect(days()).toEqual(before.slice(1));
    expect(actions()).toHaveLength(count - leaving.length);
    expect(booking.filter((a) => a.isConnected)).toEqual([]);
    expect(notices()).toHaveLength(booking.length);
    expect(budget.map((b) => [b.isConnected, b.hidden])).toEqual(budget.map(() => [true, true]));
    expect(shownPrices()).toEqual(prices);
    run();
    expect(notices()).toHaveLength(booking.length);            // once, however often it runs
  });

  it("follows the Lisbon day, not the UTC one", () => {
    const run = open("/voos/lisboa-barcelona/", "2026-11-01T12:00:00Z");
    // Summer time: 23:30 UTC is already the next day in Lisbon.
    const [action] = actions().filter((a) => !a.hasAttribute("data-budget-buttons"));
    action.dataset.bookBefore = "2027-05-02";
    vi.setSystemTime(new Date("2027-05-01T22:30:00Z"));
    run();
    expect(action.isConnected).toBe(true);
    vi.setSystemTime(new Date("2027-05-01T23:30:00Z"));
    run();
    expect(action.isConnected).toBe(false);
  });

  it("keeps a budget button in place, hidden, for the next date the visitor picks", () => {
    const run = open("/voos/lisboa-barcelona/", "2026-11-01T12:00:00Z");
    const box = budgets().find((b) => b.dataset.obs && Object.values(AIRLINE_WEEKS).includes(+b.dataset.obs)) ?? budgets()[0];
    box.dataset.bookBefore = "2026-11-02";
    box.hidden = false;
    vi.setSystemTime(new Date("2026-11-02T08:00:00Z"));
    run();
    expect([box.isConnected, box.hidden, box.hasAttribute("data-book-before")]).toEqual([true, true, false]);
  });
});
