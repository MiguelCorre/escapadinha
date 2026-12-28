// @vitest-environment jsdom
// @vitest-environment-options {"url": "https://site.test/"}
// The search over the itineraries and the tips, on the built pages. The expected cards come from
// the page itself, so a new article never breaks these tests.
import { afterEach, describe, expect, inject, it, vi } from "vitest";
import { startReadingSearch } from "../src/lib/reading-search";
import { one, seen, visit } from "./dom";

const section = () => one("[data-reading-search]");
const form = () => one<HTMLFormElement>("form", section());
const search = () => one<HTMLInputElement>('input[type="search"]', section());
const category = () => one<HTMLSelectElement>("[data-category]", form());
const origin = () => one<HTMLSelectElement>("[data-origin]", form());
const clear = () => one<HTMLButtonElement>("[data-reset]", form());
const message = () => seen(one("[role=status]", section()));
const cards = () => [...section().querySelectorAll<HTMLElement>("[data-reading]")];
const visible = () => cards().filter((c) => !c.hidden);
const flights = (card: HTMLElement) => [...card.querySelectorAll<HTMLElement>("[data-flight]")];

function open(path: string, before = () => {}) {
  visit(path, inject("distDir"), "2026-11-01T12:00:00Z");
  before();
  startReadingSearch(section());
}
function set(field: HTMLInputElement | HTMLSelectElement, value: string) {
  field.value = value;
  field.dispatchEvent(new Event("input", { bubbles: true }));
}

afterEach(() => { vi.useRealTimers(); });

describe("the itineraries", () => {
  it("shows them all, each with one price, and nothing to clear", () => {
    open("/roteiros/");
    expect(form().hidden).toBe(false);
    expect(visible()).toHaveLength(cards().length);
    expect(message()).toBe(`${cards().length} roteiros`);
    expect(clear().disabled).toBe(true);
    const priced = cards().filter((c) => flights(c).length > 1);
    expect(priced.length).toBeGreaterThan(0);
    for (const card of priced) expect(flights(card).map((f) => f.hidden).indexOf(false)).toBe(0);
    for (const card of priced) expect(flights(card).filter((f) => !f.hidden)).toHaveLength(1);
  });

  it("keeps the cards with a flight from the chosen airport, at that airport's price", () => {
    open("/roteiros/");
    const expected = cards().filter((c) => flights(c).some((f) => f.dataset.flight === "LIS"));
    const both = expected.find((c) => flights(c)[0].dataset.flight === "OPO")!;    // its first price is Porto's
    set(origin(), "LIS");
    expect(visible()).toEqual(expected);
    for (const card of expected) {
      expect(flights(card).filter((f) => !f.hidden).map((f) => f.dataset.flight)).toEqual(["LIS"]);
    }
    expect([both.hidden, clear().disabled]).toEqual([false, false]);
    clear().click();
    expect(visible()).toHaveLength(cards().length);
    expect(flights(both).map((f) => [f.dataset.flight, f.hidden])).toEqual([["OPO", false], ["LIS", true]]);
    expect([origin().value, clear().disabled, document.activeElement]).toEqual(["", true, search()]);
  });

  it("combines the length of the stay with the words, and says when nothing is left", () => {
    open("/roteiros/", () => { cards()[0].dataset.reading += " xilofone"; });
    const days = cards()[0].dataset.category!;
    set(search(), "xilof");
    expect(visible()).toEqual([cards()[0]]);
    expect(message()).toBe("1 roteiro");
    set(category(), [...category().options].map((o) => o.value).find((v) => v && v !== days)!);
    expect([visible(), message()]).toEqual([[], "Sem resultados. Experimenta outra palavra ou limpa os filtros."]);
    set(category(), days);
    expect(visible()).toEqual([cards()[0]]);
    const event = new Event("submit", { bubbles: true, cancelable: true });
    form().dispatchEvent(event);
    expect(event.defaultPrevented).toBe(true);              // Enter never reloads the page
  });
});

describe("the tips", () => {
  it("filters by subject without an airport list", () => {
    open("/dicas/");
    expect(form().querySelector("[data-origin]")).toBeNull();
    const subject = cards()[0].dataset.category!;
    const expected = cards().filter((c) => c.dataset.category === subject);
    set(category(), subject);
    expect(visible()).toEqual(expected);
    expect(message()).toBe(`${expected.length} ${expected.length === 1 ? "dica" : "dicas"}`);
    expect(clear().disabled).toBe(false);
  });

  it("applies what the browser restored in the fields before the script ran", () => {
    open("/dicas/", () => { cards()[1].dataset.reading += " xilofone"; search().value = "xilofone"; });
    expect(visible()).toEqual([cards()[1]]);
  });
});
