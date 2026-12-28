// @vitest-environment jsdom
// @vitest-environment-options {"url": "https://site.test/"}
// The explorer's script on the built page (D31, D86, D92, D101): the filters, the address a
// visitor shares, and what the page says when an answer is late, old or missing. The data are the
// built files; Porto has two destinations below their usual price: Paris at 49 €, Milão at 58 €.
import { readFileSync } from "node:fs";
import { afterEach, describe, expect, inject, it, vi } from "vitest";
import { start } from "../src/lib/explorer-island";
import { address, one, scrolledTo, seen, visit } from "./dom";

const NOW = "2026-11-02T17:00:00Z";
const form = () => one<HTMLFormElement>("form#explorer");
const field = <T extends HTMLElement = HTMLInputElement>(name: string) => one<T>(`[name="${name}"]`, form());
const scope = (value: string) => one<HTMLInputElement>(`[name="mostrar"][value="${value}"]`, form());
const results = () => [...one("#explorer-results").children] as HTMLElement[];
const prices = () => [...document.querySelectorAll("#explorer-results [data-obs]")].map((e) => (e as HTMLElement).dataset.obs);
const status = () => seen(one("#explorer-status"));
const jump = () => one<HTMLButtonElement>("[data-results-jump]");
const empty = () => one("#explorer-empty");
const button = (name: string) => one<HTMLButtonElement>(`[data-${name}]`);
const warning = () => one("[data-old-search]");
const more = () => button("more-filters");
const dates = () => one<HTMLDetailsElement>("[data-travel-dates]");
let asked: string[];
let answer: (file: string) => Response | Promise<Response>;

const built = (file: string) => new Response(readFileSync(inject("distDir") + file, "utf8"));
function open(url: string, reply: typeof answer = built, now = NOW) {
  visit(url, inject("distDir"), now);
  asked = [];
  answer = reply;
  vi.stubGlobal("fetch", async (file: string) => { asked.push(file); return answer(file); });
  start();
}
function set(name: string, value: string | boolean) {
  const input = field<HTMLInputElement | HTMLSelectElement>(name);
  if (typeof value === "boolean") (input as HTMLInputElement).checked = value;
  else input.value = value;
  input.dispatchEvent(new Event("input", { bubbles: true }));
}
const done = (text: string) => vi.waitFor(() => expect(status()).toContain(text), { timeout: 5000 });
const send = (from: HTMLButtonElement = jump()) =>
  form().dispatchEvent(new SubmitEvent("submit", { submitter: from, bubbles: true, cancelable: true }));

afterEach(() => { vi.unstubAllGlobals(); vi.useRealTimers(); });

describe("a search", () => {
  it("leaves the first list alone and asks for nothing until the visitor does", () => {
    open("/explorar/");
    expect(asked).toEqual([]);
    expect(results().length).toBeGreaterThan(0);
    expect(address()).toBe("/explorar/");
    expect([more().getAttribute("aria-expanded"), dates().open]).toEqual(["false", false]);
  });

  it("answers for the airport in the link and keeps the address as it was", async () => {
    open("/explorar/?origem=OPO&utm_source=x");
    await done("Porto");
    expect(status()).toBe("Partida: Porto · 2 destinos, do mais barato para o mais caro.");
    expect(asked).toEqual(["/explorar/dados/OPO.json"]);
    expect(results().map((r) => seen(r).match(/Paris|Milão/)![0])).toEqual(["Paris", "Milão"]);
    expect([seen(jump()), jump().disabled, empty().hidden]).toEqual(["Ver 2 destinos", false, true]);
    expect(address()).toBe("/explorar/?origem=OPO&utm_source=x");
    expect(document.querySelector("#explorer-results [data-found-at][data-found-ago]")).not.toBeNull();
  });

  it("writes each change into the address and asks for a file once", async () => {
    open("/explorar/?origem=OPO");
    await done("2 destinos");
    set("orcamento", "50");
    await done("1 destino,");
    expect(address()).toBe("/explorar/?origem=OPO&orcamento=50");
    set("orcamento", "40");
    await done("nenhum destino");
    expect([empty().hidden, button("retry").hidden, seen(jump())]).toEqual([false, true, "Ver alternativas"]);
    expect(button("nearby").getAttribute("href")).toBe("/partidas/porto/meses/");
    expect(asked).toHaveLength(1);
  });

  it("widens to every calendar price on request, where a discount cannot be sorted", async () => {
    open("/explorar/?origem=OPO&orcamento=40&ordem=desconto");
    await done("nenhum destino");
    set("orcamento", "");
    button("broaden").click();
    await done("3 destinos");
    expect([field<HTMLSelectElement>("ordem").value, scope("todos").checked]).toEqual(["preco", true]);
    expect(field<HTMLSelectElement>("ordem").options[2].disabled).toBe(true);
    expect(address()).toBe("/explorar/?mostrar=todos&origem=OPO");
    expect(one("#explorer-partner").hidden).toBe(true);        // no partner button in this list
    expect(document.activeElement).toBe(scope("todos"));
  });

  it("shows the disclosure next to partner buttons only", async () => {
    open("/explorar/?origem=OPO");
    await done("2 destinos");
    expect(one("#explorer-partner").hidden).toBe(false);
    set("orcamento", "40");
    await done("nenhum destino");
    expect(one("#explorer-partner").hidden).toBe(true);
  });

  it("the button takes the reader to the list", async () => {
    open("/explorar/?origem=OPO");
    await done("2 destinos");
    send();
    expect(scrolledTo).toEqual([one("#destinos-encontrados")]);
    expect(document.activeElement).toBe(one("#destinos-encontrados"));
  });

  // Paris: 49 € on 20 November, 55 € on the 25th, then 65 € and 67 € in December.
  it.each([["baixos", "2 destinos", "Mais 3 datas", "Mais 2 datas"], ["todos", "3 destinos", "· 23 datas", "· 22 datas"]])(
    "a trip that has left does not hide the next one (%s)", async (which, total, before, after) => {
      const paris = () => results().find((r) => r.dataset.route === "OPO-PAR")!;
      open(`/explorar/?origem=OPO&mostrar=${which}`, built, "2026-11-19T23:00:00Z");
      await done(total);
      expect(seen(paris())).toContain("49 €");
      expect(seen(paris())).toContain(before);
      expect([field("ida").min, field("volta").min]).toEqual(["2026-11-19", "2026-11-19"]);
      vi.setSystemTime(new Date("2026-11-20T00:01:00Z"));      // the tab stays open past midnight
      window.dispatchEvent(new Event("pageshow"));
      await vi.waitFor(() => expect(seen(paris())).toContain("55 €"));
      expect(seen(paris())).not.toContain("49 €");
      expect(seen(paris())).toContain(after);
      expect(seen(paris())).not.toContain("A data de partida já chegou.");
      expect([field("ida").min, field("volta").min]).toEqual(["2026-11-20", "2026-11-20"]);
      expect(asked).toHaveLength(1);
      expect(address()).toBe(`/explorar/?origem=OPO&mostrar=${which}`);
    });

  it("asks again for a page built before the day of its first trip", async () => {
    open("/explorar/", built, "2026-12-12T09:00:00Z");          // Madeira at 40 € leaves that day
    await done("1 destino,");
    expect(seen(results()[0])).toContain("58 €");
    expect(address()).toBe("/explorar/");
  });

  it("says there is nothing, with no partner notice, once every trip has left", async () => {
    open("/explorar/?origem=OPO&orcamento=50", built, "2026-11-20T09:00:00Z");
    await done("nenhum destino");
    expect([results().length, one("#explorer-partner").hidden]).toEqual([0, true]);
  });
});

describe("filters that cannot be answered", () => {
  it("asks for whole, ordered numbers and clears the list meanwhile", async () => {
    open("/explorar/?origem=OPO");
    await done("2 destinos");
    set("noites_min", "5");
    await done("nenhum destino");
    expect(empty().hidden).toBe(false);
    set("noites_max", "3");
    expect(status()).toBe("O máximo de noites deve ser igual ou superior ao mínimo.");
    expect(empty().hidden).toBe(true);                          // no advice about a search not made
    expect([results().length, jump().disabled, seen(jump())]).toEqual([0, true, "Revê os filtros"]);
    set("noites_max", "7");
    await done("nenhum destino");
    set("noites_min", "");
    set("noites_max", "");
    set("orcamento", "49.5");
    expect(status()).toBe("Revê o orçamento e o número de noites. Usa números inteiros positivos.");
    expect(dates().open).toBe(false);
  });

  it("opens the dates when they are the problem", () => {
    open("/explorar/");
    set("ida", "2026-12-10");
    set("volta", "2026-12-10");
    dates().open = false;
    more().click();
    expect(more().getAttribute("aria-expanded")).toBe("false");
    set("origem", "OPO");
    expect(status()).toBe("O regresso tem de ser depois da partida.");
    expect([dates().open, more().getAttribute("aria-expanded")]).toEqual([true, "true"]);
    expect(seen(one("span", more()))).toBe("Menos filtros");
    send();                                                     // the button is off: nothing moves
    expect(scrolledTo).toEqual([]);
  });

  it("never turns an old link into a wider search without saying so", async () => {
    open("/explorar/?origem=OPO&ponte=natal-1999&orcamento=60");
    expect(warning().hidden).toBe(false);
    expect(seen(warning())).toContain("Filtros a rever (ponte).");
    expect([results().length, asked.length, jump().disabled, button("copy").disabled]).toEqual([0, 0, true, true]);
    expect(dates().open).toBe(true);
    one<HTMLButtonElement>("button", warning()).click();
    await done("2 destinos");
    expect([warning().hidden, address(), button("copy").disabled])
      .toEqual([true, "/explorar/?origem=OPO&orcamento=60", false]);
    expect(document.activeElement).toBe(field("origem"));
    open("/explorar/?origem=OPO&ponte=natal-1999");
    button("reset").click();                                    // the other way out
    await done("2 destinos");
    expect(warning().hidden).toBe(true);
  });

  // "Todos os preços" has no discount to sort by: the visitor changes either one.
  it.each([
    ["mostrar", () => { scope("baixos").checked = true; scope("baixos").dispatchEvent(new Event("input", { bubbles: true })); },
      "/explorar/?origem=OPO&ordem=desconto", "por desconto face ao habitual"],
    ["ordem", () => set("ordem", "preco"), "/explorar/?mostrar=todos&origem=OPO", "do mais barato para o mais caro"],
    ["ordem", () => set("ordem", "data"), "/explorar/?mostrar=todos&origem=OPO&ordem=data", "por data de partida"],
  ])("a discount order over every price is settled by %s", async (_, change, url, sorted) => {
    open("/explorar/?origem=OPO&mostrar=todos&ordem=desconto");
    expect(seen(warning())).toContain("Filtros a rever (ordenação).");
    expect(field<HTMLSelectElement>("ordem").value).toBe("desconto");       // still what the link asked for
    change();
    await done(sorted);
    expect([warning().hidden, address()]).toEqual([true, url]);
  });

  it("an order that never existed is still to review after another filter changes", () => {
    open("/explorar/?origem=OPO&mostrar=todos&ordem=sorte");
    scope("baixos").checked = true;
    scope("baixos").dispatchEvent(new Event("input", { bubbles: true }));
    expect(seen(warning())).toContain("Filtros a rever (ordenação).");
  });

  it.each([["diretos=talvez", "voos diretos"], ["ordem=sorte", "ordenação"], ["fim_de_semana=2", "fim de semana"]])(
    "shows the extra filters when %s is the one to review", (query, name) => {
      open("/explorar/?" + query);
      expect(seen(warning())).toContain(`Filtros a rever (${name}).`);
      expect([more().getAttribute("aria-expanded"), dates().open]).toEqual(["true", false]);
    });

  it.each([["ida=2026-12-01", true], ["sexta=1", true], ["diretos=1", false], ["ordem=data", false], ["mes=2026-12", null]])(
    "opens what %s uses", (query, datesOpen) => {
      open("/explorar/?" + query);
      expect(dates().open).toBe(datesOpen === true);
      expect(more().getAttribute("aria-expanded")).toBe(String(datesOpen !== null));
    });

  it("a bridge and a school break exclude each other", async () => {
    open("/explorar/?origem=OPO");
    await done("2 destinos");
    set("ponte", "8-dezembro-2026");
    set("ferias", "natal-2026-continente");
    expect(field<HTMLSelectElement>("ponte").value).toBe("");
    set("ponte", "natal-2026");
    expect(field<HTMLSelectElement>("ferias").value).toBe("");
  });

  it("clearing keeps the airport and closes the extra filters", async () => {
    open("/explorar/?origem=OPO&ida=2026-12-01&orcamento=60");
    await done("destino");
    button("reset").click();
    await done("2 destinos");
    expect(address()).toBe("/explorar/?origem=OPO");
    expect([dates().open, more().getAttribute("aria-expanded"), field("ida").value]).toEqual([false, "false", ""]);
  });
});

describe("answers that fail", () => {
  it("keeps the filters, offers another try and recovers", async () => {
    open("/explorar/?origem=OPO&orcamento=50", () => new Response("", { status: 503 }));
    await done("Falhou o carregamento dos preços.");
    expect([results().length, seen(jump()), jump().disabled]).toEqual([0, "Tentar de novo", false]);
    expect([empty().hidden, button("retry").hidden, button("broaden").hidden]).toEqual([false, false, true]);
    expect(button("nearby").getAttribute("href")).toBe("/partidas/porto/");
    expect(one("#explorer-results").hasAttribute("aria-busy")).toBe(false);
    answer = built;
    send(button("retry"));
    expect(document.activeElement).toBe(one("#destinos-encontrados"));
    await done("1 destino,");
    expect([empty().hidden, scrolledTo.length]).toEqual([true, 0]);
  });

  it("never mixes this page with the prices of the next release", async () => {
    const newer = (file: string) => new Response(readFileSync(inject("distDir") + file, "utf8")
      .replace(/"generated_at":"[^"]+"/, '"generated_at":"2026-11-02T18:49:05Z"'));
    open("/explorar/?origem=OPO&orcamento=50", newer);
    await done("Há dados novos.");
    expect([results().length, seen(jump()), button("retry").hidden]).toEqual([0, "Atualizar pesquisa", true]);
    expect(button("nearby").getAttribute("href")).toBe("/explorar/?origem=OPO&orcamento=50");
    const went: string[] = [];
    vi.stubGlobal("location", { pathname: "/explorar/", assign: (to: string) => went.push(to) });
    send();
    expect(went).toEqual(["/explorar/?origem=OPO&orcamento=50"]);
  });

  it("a slow answer cannot replace the one the visitor asked for later", async () => {
    let release = () => {};
    open("/explorar/?origem=OPO", (file) => file.includes("OPO")
      ? new Promise<Response>((resolve) => { release = () => resolve(built(file)); }) : built(file));
    await vi.waitFor(() => expect(asked).toHaveLength(1));
    set("origem", "LIS");
    await done("Lisboa");
    const lisbon = prices();
    release();
    await vi.advanceTimersByTimeAsync(50);
    expect([status().includes("Lisboa"), prices()]).toEqual([true, lisbon]);
  });
});

describe("sharing", () => {
  it("copies the filters, or shows the address when the browser refuses", async () => {
    open("/explorar/?origem=OPO&orcamento=50");
    await done("1 destino,");
    const copied: string[] = [];
    vi.stubGlobal("navigator", { clipboard: { writeText: async (text: string) => { copied.push(text); } } });
    button("copy").click();
    await vi.waitFor(() => expect(one("#copy-status").hidden).toBe(false));
    expect(copied).toEqual(["https://site.test/explorar/?origem=OPO&orcamento=50"]);
    expect(seen(one("#copy-status"))).toBe("Ligação copiada. Os filtros ficam guardados, os preços podem mudar.");
    vi.stubGlobal("navigator", { clipboard: { writeText: () => Promise.reject(new Error("no")) } });
    button("copy").click();
    await vi.waitFor(() => expect(seen(one("#copy-status"))).toBe(copied[0]));
  });
});
