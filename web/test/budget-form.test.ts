// @vitest-environment jsdom
// @vitest-environment-options {"url": "https://site.test/"}
// The trip budget on a built route page (D105): it reads the fare the calendar shows, adds up what
// the visitor writes, and never names a winner while one side misses a cost. Sums by hand.
import { afterEach, describe, expect, inject, it, vi } from "vitest";
import { setupBudget } from "../src/lib/budget-form";
import { setupCalendar } from "../src/lib/calendar-choice";
import { AIRLINE_WEEKS, PARTNER_DAY } from "./build-site";
import { address, one, scrolledTo, seen, visit } from "./dom";

const PATH = "/voos/lisboa-barcelona/";
const box = () => one<HTMLDetailsElement>("[data-budget]");
const month = () => document.getElementById("mes-2026-12")!;
const field = (name: string) => one<HTMLInputElement>(`[name="${name}"]`, box());
const option = (id: string) => one(`[data-option="${id}"]`, box());
const result = (id: string) => seen(one("output", option(id)));
const label = (id: string) => one("[data-flight-label]", option(id));
const tile = (id: string) => one<HTMLButtonElement>(`[data-total="${id}"]`, box());
const verdict = () => one("[data-difference]", box());
const use = (id: string) => one<HTMLButtonElement>(`[data-budget-fill="${id}"]`, month());
const both = () => one<HTMLButtonElement>("[data-budget-pair]", month());

function open(url = PATH, now = "2026-11-01T12:00:00Z") {
  visit(url, inject("configuredDistDir"), now);
  setupCalendar();
  setupBudget(box());
}
function write(name: string, value: string) {
  field(name).value = value;
  field(name).dispatchEvent(new Event("input", { bubbles: true }));
}
function pick(obs: number) {
  const input = one<HTMLInputElement>(`input[data-id="${obs}"]`);
  input.checked = true;
  input.dispatchEvent(new Event("change", { bubbles: true }));
}
const compare = () => field("compare").click();

afterEach(() => { vi.useRealTimers(); });

describe("the trip budget", () => {
  it("starts closed and empty, and says what it needs", () => {
    open();
    expect(box().open).toBe(false);
    expect(one("form", box()).hidden).toBe(false);
    expect(result("A")).toBe("Indica o preço do voo e as noites para veres o total.");
    expect(option("B").hidden && (option("B") as HTMLFieldSetElement).disabled).toBe(true);
    expect(one("[data-totals]", box()).hidden && verdict().hidden && one("[data-return]", box()).hidden).toBe(true);
    expect([seen(use("A")), use("A").hidden, use("B").hidden]).toEqual(["Calcular viagem", false, true]);
    write("A-fare", "49");                                   // a fare alone is not a mistake yet
    expect(result("A")).toBe("Indica o preço do voo e as noites para veres o total.");
  });

  it("opens from its own link, now or later", () => {
    open(PATH + "#orcamento");
    expect(box().open).toBe(true);
    open();
    location.hash = "#orcamento";
    window.dispatchEvent(new Event("hashchange"));
    expect(box().open).toBe(true);
  });

  it("takes the fare, nights and airports of the trip selected in the calendar", () => {
    open();
    pick(AIRLINE_WEEKS["2026-12-12"]);
    use("A").click();
    expect([field("A-fare").value, field("A-nights").value]).toEqual(["49", "3"]);
    expect(seen(label("A"))).toBe("LIS → BCN · 12/12/2026 a 15/12/2026");
    expect(label("A").dataset.obs).toBe("72959");
    expect(result("A")).toBe("49 € no total. Além do voo, 0 €.");
    expect([seen(one("strong", tile("A"))), seen(one("small", tile("A")))]).toEqual(["49 €", seen(label("A"))]);
    expect(box().open).toBe(true);
    expect(document.activeElement).toBe(tile("A"));
    expect(scrolledTo).toEqual([box()]);
    expect(address()).toBe(`${PATH}?ida=2026-12-12&volta=2026-12-15#mes-2026-12`);   // no amount in it

    pick(PARTNER_DAY.obs);                                    // 59 €, no airport known
    use("A").click();
    expect([field("A-fare").value, field("A-nights").value]).toEqual(["59", "2"]);
    expect(seen(label("A"))).toBe("Partida de LIS · 14/12/2026 a 16/12/2026");
  });

  it("adds per person, per night and per group, to the cent", () => {
    open();
    write("people", "3");
    for (const [name, value] of Object.entries({ fare: "49,99", nights: "3", extras: "20", transfers: "7.50",
      accommodation: "80", other: "10" })) write(`A-${name}`, value);
    // 3 × 49,99 + 3 × 27,50 + 3 × 80 + 10 = 482,47; outside the fare 332,50; a third is 160,82(3).
    expect(result("A")).toBe("482,47 € no total · 160,82 € por pessoa, em média. Além do voo, 332,50 €.");
    expect(seen(one("strong", tile("A")))).toBe("482,47 €");
    expect(one("[data-totals]", box()).hidden || tile("A").hidden).toBe(false);
  });

  it.each([["people", "0"], ["people", "100"], ["A-nights", "366"], ["A-fare", "-5"], ["A-fare", "49,999"], ["A-other", "dez"]])(
    "gives no total for %s = %s", (name, value) => {
      open();
      for (const [n, v] of Object.entries({ people: "2", "A-fare": "49", "A-nights": "3" })) write(n, v);
      expect(tile("A").hidden).toBe(false);
      write(name, value);
      expect(result("A")).toMatch(/^Revê os valores\. Usa de 1 a 99 pessoas/);
      expect(tile("A").hidden && one("[data-totals]", box()).hidden && use("B").hidden).toBe(true);
    });
});

describe("comparing two trips", () => {
  function filled() {
    open();
    pick(AIRLINE_WEEKS["2026-12-12"]);
    use("A").click();
    pick(PARTNER_DAY.obs);
    use("B").click();
  }

  it("fills B from another day and says which one is cheaper, and by how much", () => {
    filled();
    expect(field("compare").checked).toBe(true);
    expect(option("B").hidden).toBe(false);
    expect([field("A-fare").value, field("B-fare").value]).toEqual(["49", "59"]);
    expect([label("A").dataset.obs, label("B").dataset.obs]).toEqual(["72959", "72960"]);
    expect(seen(verdict())).toBe("A opção A fica 10 € mais barata no total.");
    expect(verdict().hidden || tile("B").hidden).toBe(false);
    write("B-fare", "39,50");
    expect(seen(verdict())).toBe("A opção B fica 9,50 € mais barata no total.");
    write("B-fare", "49");
    expect(seen(verdict())).toBe("As duas opções custam o mesmo.");
  });

  it("names no winner while only one side has a cost", () => {
    filled();
    write("A-accommodation", "80");
    expect(seen(verdict())).toBe("Falta indicar alojamento na opção B. Se não tiveres esse custo, escreve 0.");
    write("B-accommodation", "80");
    expect(seen(verdict())).toBe("A opção B fica 70 € mais barata no total.");   // 289 against 219
    write("B-extras", "25");
    expect(seen(verdict())).toBe("Falta indicar bagagem e lugar na opção A. Se não tiveres esse custo, escreve 0.");
    write("A-extras", "0");
    expect(seen(verdict())).toBe("A opção B fica 45 € mais barata no total.");
    write("A-transfers", "5");
    expect(seen(verdict())).toContain("Falta indicar transportes na opção B.");
    write("B-transfers", "5");
    write("B-other", "5");
    expect(seen(verdict())).toContain("Falta indicar outras despesas na opção A.");
  });

  it("copies A into an empty B once, and never over what the visitor wrote", () => {
    open();
    for (const [n, v] of Object.entries({ "A-fare": "49", "A-nights": "3", "A-other": "12" })) write(n, v);
    compare();
    expect([field("B-fare").value, field("B-nights").value, field("B-other").value]).toEqual(["49", "3", "12"]);
    write("B-fare", "30");
    compare();
    expect(option("B").hidden && tile("B").hidden && verdict().hidden).toBe(true);
    compare();
    expect(field("B-fare").value).toBe("30");
  });

  it("takes both flights of a cheaper week together", () => {
    open();
    pick(AIRLINE_WEEKS["2026-12-05"]);
    expect([both().hidden, seen(both())]).toEqual([false, "Comparar custos"]);
    both().click();
    expect([label("A").dataset.obs, label("B").dataset.obs]).toEqual(["72964", "72959"]);
    expect([field("A-fare").value, field("B-fare").value]).toEqual(["75", "49"]);
    expect(seen(verdict())).toBe("A opção B fica 26 € mais barata no total.");
    expect(document.activeElement).toBe(tile("A"));
    expect(seen(both())).toBe("Usar estes voos em A e B");
  });

  it("does nothing when the week offered on the page has gone", () => {
    open();
    pick(AIRLINE_WEEKS["2026-12-05"]);
    one("[data-week-choice]", month()).hidden = true;
    both().click();
    one("[data-budget-buttons]", month()).hidden = true;
    use("A").click();
    expect([field("A-fare").value, field("B-fare").value, box().open]).toEqual(["", "", false]);
  });
});

describe("a budget the visitor changes", () => {
  it("drops the flight's name when its fare or nights are edited, and only that option's", () => {
    open();
    pick(AIRLINE_WEEKS["2026-12-05"]);
    both().click();
    write("A-extras", "10");
    expect(label("A").hidden).toBe(false);
    write("A-fare", "60");
    expect([label("A").hidden, label("A").dataset.obs, seen(label("A"))]).toEqual([true, undefined, ""]);
    expect(seen(one("small", tile("A")))).toBe("");
    expect(label("B").dataset.obs).toBe("72959");
    write("B-nights", "4");
    expect(label("B").hidden).toBe(true);
  });

  it("names its buttons after what a click would do", () => {
    open();
    pick(AIRLINE_WEEKS["2026-12-12"]);
    use("A").click();
    expect([seen(use("A")), seen(use("B")), use("B").hidden]).toEqual(["Usar na opção A", "Comparar com A", false]);
    use("B").click();
    expect(seen(use("B"))).toBe("Usar na opção B");
  });

  it("goes back to the flight it came from and to the first field of a total", () => {
    open();
    pick(AIRLINE_WEEKS["2026-12-12"]);
    use("A").click();
    expect(one("[data-return]", box()).hidden).toBe(false);
    one<HTMLButtonElement>("[data-return] button", box()).click();
    expect((document.activeElement as HTMLElement).dataset.id).toBe("72959");
    tile("A").click();
    expect(document.activeElement).toBe(field("A-nights"));
    expect(scrolledTo.at(-1)).toBe(field("A-nights"));
  });

  // The flights a total came from may have left since, in a tab that stayed open.
  it("goes back to the month when the day it came from is gone", () => {
    open(PATH, "2026-12-04T23:59:00Z");
    pick(AIRLINE_WEEKS["2026-12-05"]);
    both().click();
    vi.setSystemTime(new Date("2026-12-05T00:05:00Z"));
    window.dispatchEvent(new Event("pageshow"));
    expect(month().querySelector("input:checked")).toBeNull();
    one<HTMLButtonElement>("[data-return] button", box()).click();
    const back = document.activeElement as HTMLInputElement;
    expect([back.type, back.disabled, month().contains(back)]).toEqual(["radio", false, true]);
    expect(back.dataset.dep! > "2026-12-05").toBe(true);
    expect(scrolledTo.at(-1)).toBe(back);
  });

  it("goes back to the heading above a button that is no longer there", () => {
    open();
    const cheapest = one("[data-cheapest]");
    one<HTMLButtonElement>('[data-budget-fill="A"]', cheapest).click();
    one("[data-budget-buttons]", cheapest).hidden = true;
    one<HTMLButtonElement>("[data-return] button", box()).click();
    const heading = document.activeElement!;
    expect([/^H[12]$/.test(heading.tagName), heading.closest("[hidden]"), scrolledTo.at(-1)]).toEqual([true, null, heading]);
    one<HTMLButtonElement>('[data-budget-fill="A"]', cheapest).click();
    cheapest.remove();
    one<HTMLButtonElement>("[data-return] button", box()).click();
    expect(document.activeElement).toBe(one("main h1"));
  });

  it("clears everything on reset", () => {
    open();
    pick(AIRLINE_WEEKS["2026-12-05"]);
    both().click();
    one<HTMLButtonElement>('button[type="reset"]', box()).click();
    vi.runOnlyPendingTimers();
    expect([field("A-fare").value, field("B-fare").value, field("compare").checked]).toEqual(["", "", false]);
    expect(label("A").hidden && label("B").hidden && tile("A").hidden && verdict().hidden).toBe(true);
    expect(one("[data-return]", box()).hidden && option("B").hidden).toBe(true);
    expect(seen(use("A"))).toBe("Calcular viagem");
  });

  it("stays on the page when the form is sent", () => {
    open();
    const sent = new Event("submit", { cancelable: true });
    one("form", box()).dispatchEvent(sent);
    expect(sent.defaultPrevented).toBe(true);
  });
});
