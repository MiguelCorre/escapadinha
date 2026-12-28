// @vitest-environment jsdom
// @vitest-environment-options {"url": "https://site.test/"}
// "De → Para" on the built home page (D71), used as a visitor does: choose where from, where to
// and when, and arrive at a page of this site. Only the chosen origin's list may answer.
import { afterEach, describe, expect, inject, it, vi } from "vitest";
import { startRouteFinder } from "../src/lib/route-finder";
import { one, seen, visit } from "./dom";

const form = () => one<HTMLFormElement>("form[data-route-finder]");
const origin = () => one<HTMLSelectElement>("[data-finder-origin]");
const list = (iata: string) => one<HTMLSelectElement>(`[data-finder-destinations="${iata}"]`);
const month = () => one<HTMLSelectElement>("[data-finder-month]");
const picker = () => one<HTMLDialogElement>("[data-picker]");
const trigger = () => one<HTMLButtonElement>("[data-pick]");
const search = () => one<HTMLInputElement>("input", picker());
const shown = () => [...picker().querySelectorAll<HTMLButtonElement>("[data-options] button")];
const names = () => shown().map((b) => b.firstChild!.textContent);
let went: string[];

/** The page, with its own `location.assign` recorded instead of followed. */
function open({ dialogs = true, before = () => {} } = {}) {
  visit("/", inject("distDir"), "2026-11-01T12:00:00Z");
  went = [];
  const methods = dialogs ? {
    showModal(this: HTMLDialogElement) { this.open = true; }, close(this: HTMLDialogElement) { this.open = false; },
  } : { showModal: undefined, close: undefined };
  for (const [name, value] of Object.entries(methods)) {
    Object.defineProperty(HTMLDialogElement.prototype, name, { value, configurable: true, writable: true });
  }
  before();
  const root = { querySelectorAll: document.querySelectorAll.bind(document), location: { assign: (to: string) => went.push(to) } };
  startRouteFinder(root as unknown as Document);
}
function choose(select: HTMLSelectElement, value: string) {
  select.value = value;
  expect(select.value).toBe(value);
  select.dispatchEvent(new Event("change", { bubbles: true }));
}
const submit = () => {
  const event = new Event("submit", { bubbles: true, cancelable: true });
  form().dispatchEvent(event);
  expect(event.defaultPrevented).toBe(true);
  return went.at(-1);
};
function key(name: string, target: Element) {
  const event = new KeyboardEvent("keydown", { key: name, bubbles: true, cancelable: true });
  target.dispatchEvent(event);
  return event.defaultPrevented;
}
const type = (text: string) => { search().value = text; search().dispatchEvent(new Event("input", { bubbles: true })); };

afterEach(() => { vi.useRealTimers(); });

describe("the form", () => {
  it("takes the place of the airport links and shows one origin's destinations at a time", () => {
    open();
    expect([form().hidden, one("[data-finder-fallback]").hidden]).toEqual([false, true]);
    const state = () => ["LIS", "OPO", "FAO"].filter((o) => !list(o).hidden && !list(o).disabled);
    expect(state()).toEqual(["LIS"]);
    choose(origin(), "OPO");
    expect(state()).toEqual(["OPO"]);
    expect(["LIS", "OPO", "FAO"].filter((o) => !one<HTMLLabelElement>(`label[for="destino-${o}"]`).hidden)).toEqual(["OPO"]);
  });

  it("opens the chosen route at the chosen month, never a route of the previous origin", () => {
    open();
    choose(list("LIS"), "/voos/lisboa-paris/");
    choose(month(), "2027-01");
    expect(submit()).toBe("/voos/lisboa-paris/#mes-2027-01");
    choose(origin(), "OPO");
    expect(submit()).toBe("/partidas/porto/meses/#mes-2027-01");
    choose(month(), "");
    expect(submit()).toBe("/partidas/porto/meses/");
  });

  it("offers only the months with prices and drops a month the next route does not have", () => {
    open();
    choose(origin(), "OPO");
    choose(month(), "2027-02");
    choose(list("OPO"), "/voos/porto-paris/");            // November, December and March
    expect(month().value).toBe("");
    const usable = [...month().options].filter((o) => !o.disabled && !o.hidden).map((o) => o.value);
    expect(usable).toEqual(["", "2026-11", "2026-12", "2027-03"]);
    expect(submit()).toBe("/voos/porto-paris/");
  });

  it("says so when a route has no recent dates, and still opens its page", () => {
    open({ before: () => { one('option[value="/voos/lisboa-madeira/"]').dataset.months = ""; } });
    choose(month(), "2026-12");
    choose(list("LIS"), "/voos/lisboa-madeira/");
    expect([month().disabled, month().options[0].text]).toEqual([true, "Sem datas"]);
    expect(submit()).toBe("/voos/lisboa-madeira/");
    choose(list("LIS"), "/voos/lisboa-paris/");
    expect([month().disabled, month().options[0].text]).toEqual([false, "Qualquer mês"]);
  });

  it.each(["https://example.com/", "//example.com/", "voos/x/", ""])("goes nowhere for %s", (value) => {
    open({ before: () => { list("LIS").options[1].value = value; } });
    list("LIS").selectedIndex = 1;
    list("LIS").dispatchEvent(new Event("change"));
    expect(submit()).toBeUndefined();
  });

  it("keeps the plain lists where the browser has no dialogs", () => {
    open({ dialogs: false });
    expect(trigger().hidden).toBe(true);
    choose(list("LIS"), "/voos/lisboa-barcelona/");
    expect(submit()).toBe("/voos/lisboa-barcelona/");
  });
});

describe("the destination picker", () => {
  it("lists the current origin's destinations, with the chosen one marked", () => {
    open();
    choose(origin(), "OPO");
    choose(list("OPO"), "/voos/porto-milao/");
    expect(seen(trigger())).toBe("Milão");
    expect(trigger().getAttribute("aria-label")).toBe("Destino, Milão. Escolher destino");
    trigger().click();
    expect(picker().open).toBe(true);
    expect(document.activeElement).toBe(search());
    expect(names()).toEqual(["Qualquer destino", "Madeira", "Milão", "Paris"]);
    expect(shown().map((b) => b.getAttribute("aria-pressed"))).toEqual(["false", "false", "true", "false"]);
    expect(seen(one("[data-matches]"))).toBe("Os destinos com preços recentes aparecem primeiro.");
  });

  it("finds a city without its accents and by any of its airports, never the first option", () => {
    open();
    choose(origin(), "OPO");
    trigger().click();
    type("milao");
    expect(names()).toEqual(["Milão"]);
    expect(seen(one("[data-matches]"))).toBe("1 destino");
    type("cdg");
    expect(names()).toEqual(["Paris"]);
    type("destino");
    expect([names(), seen(one("[data-matches]"))]).toEqual([[], "Nenhum destino com esse nome."]);
    type("zurique");                                      // no route of ours
    expect(key("Enter", search())).toBe(true);
    expect([picker().open, list("OPO").selectedIndex]).toEqual([true, 0]);
  });

  it("choosing one closes the dialog, updates the months and starts clean the next time", () => {
    open();
    choose(origin(), "OPO");
    trigger().click();
    type("mil");
    shown()[0].click();
    expect([picker().open, list("OPO").value, seen(trigger())]).toEqual([false, "/voos/porto-milao/", "Milão"]);
    expect([...month().options].find((o) => o.value === "2027-03")!.disabled).toBe(true);
    trigger().click();
    expect([search().value, shown().length]).toEqual(["", 4]);
    expect(submit()).toBe("/voos/porto-milao/");
  });

  it("puts the destinations without recent dates last and says why", () => {
    open({ before: () => { one('option[value="/voos/lisboa-barcelona/"]').dataset.months = ""; } });
    trigger().click();
    expect(names()).toEqual(["Qualquer destino", "Madeira", "Paris", "Rio de Janeiro", "Barcelona"]);
    expect(shown().map((b) => b.querySelector("small")?.textContent ?? null))
      .toEqual([null, "FNC", "PAR BVA CDG ORY", "RIO GIG", "Sem datas recentes"]);
  });

  it("works from the keyboard: arrows move, Enter takes the first match", () => {
    open();
    trigger().click();
    expect(key("ArrowDown", search())).toBe(true);
    expect(document.activeElement).toBe(shown()[0]);
    key("ArrowDown", shown()[0]);
    expect(document.activeElement).toBe(shown()[1]);
    key("ArrowUp", shown()[1]);
    key("ArrowUp", shown()[0]);                           // past the first one: back to the search
    expect(document.activeElement).toBe(search());
    key("ArrowUp", search());
    expect(document.activeElement).toBe(shown().at(-1));
    expect(key("Enter", shown()[1])).toBe(false);         // a button presses itself
    expect(key("a", search())).toBe(false);
    type("rio");
    key("Enter", search());
    expect([picker().open, list("LIS").value]).toEqual([false, "/voos/lisboa-rio-de-janeiro/"]);
  });

  it("closes on its button and outside the box, not on a click inside it", () => {
    open();
    trigger().click();
    search().click();
    expect(picker().open).toBe(true);
    picker().click();
    expect(picker().open).toBe(false);
    trigger().click();
    one("[data-dismiss]", picker()).click();
    expect(picker().open).toBe(false);
    expect(list("LIS").selectedIndex).toBe(0);
  });
});
