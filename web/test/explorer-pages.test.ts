// The explorer (/explorar/) and the ponte pages (/pontes/<ponte>/<origem>/) built from the
// committed fixtures (D31). Expected values read off the fixture JSON by hand: Lisboa has five
// low prices, all to Madeira (40 € the cheapest), Porto six (Paris 49/55/65/67 €, Milão
// 58/85 €), Faro none; the fixtures list every ponte of 2026-2027, the upcoming ones (from the
// data's day, 2 November 2026) start with 1 December 2026, and one fixture trip fits one of them
// (Porto to Milão, 7 to 10 February 2027, in Carnaval 2027).
import { readFileSync } from "node:fs";
import { gzipSync } from "node:zlib";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { FIXTURES_DIR, loadSiteData } from "../src/lib/site-data";
import { originFile } from "../src/lib/explorer-data";
import { builtPages, distDir, page, pageSource, text } from "./html";

const SITE_DISCLOSURE = "Publicidade: podemos receber uma comissão se reservares através das ligações de afiliado";
const PONTE = "/pontes/1-dezembro-2026/porto/";
const PAST = "/pontes/ano-novo-2026/lisboa/";
const PRICED = "/pontes/carnaval-2027/porto/";
const data = loadSiteData(FIXTURES_DIR);
const upcoming = data.pontes.pontes.filter((p) => p.window.end >= "2026-11-02");

describe("explorer page", () => {
  const doc = () => page("/explorar/");
  /** Every script the page loads by itself: its own files and the ones those import. */
  const scripts = () => {
    const read = (file: string) => readFileSync(join(distDir(), file), "utf8");
    const own = doc().querySelectorAll("script[type=module]");
    const files = new Set(own.map((s) => s.getAttribute("src")).filter((s): s is string => !!s));
    for (const file of files) {
      for (const [, name] of read(file).matchAll(/(?:from|import)\s*["'`]\.\/([^"'`]+)/g)) files.add(`/_astro/${name}`);
    }
    return [...[...files].map(read), ...own.filter((s) => !s.getAttribute("src")).map((s) => s.textContent)];
  };

  it("rejects price rows from another airport or export before serving any file", () => {
    for (const change of [{ origin: "FAO" }, { generated_at: "2026-11-02T18:14:00Z" }]) {
      const LIS = { ...data.lowPrices.LIS, ...change };
      expect(() => originFile({ ...data, lowPrices: { ...data.lowPrices, LIS } }, "LIS"))
        .toThrow("Expected prices from LIS");
    }
  });

  // The order by price, with several destinations, is tested on explorer.ts (explorer.test.ts).
  it("server-renders Lisboa's destinations at their cheapest, by price, without JavaScript", () => {
    const items = doc().querySelectorAll("#explorer-results > li");
    expect(items.map((li) => li.getAttribute("data-route"))).toEqual(["LIS-FNC"]);
    expect(text(items[0].querySelector('[data-obs="65457"]')!)).toBe("40 €");
    expect(text(items[0])).toContain("Mais 4 datas com preço baixo");
    expect(text(items[0])).toContain("Encontrado por um viajante a 01/11/2026");
    expect(text(doc().querySelector("#explorer-status")!))
      .toBe("Partida: Lisboa · 1 destino, do mais barato para o mais caro.");
  });

  // A release replaces the hashed files: a tab opened before it could never fetch them again.
  it("needs no other script file after the first ones", () => {
    expect(scripts().length).toBeGreaterThan(2);
    for (const code of scripts()) expect(code).not.toMatch(/\bimport\(/);
  });

  it("links every result to its tracked partner link, with the disclosure", () => {
    const links = doc().querySelectorAll('#explorer-results a[rel~="sponsored"]');
    expect(links.map((a) => a.getAttribute("href"))).toEqual(["https://example.com/parceiro/site-low-65457"]);
    expect(text(links[0].closest("[data-cta]")!)).toContain(SITE_DISCLOSURE);
  });

  it("has the filters for the island: origin, budget, month, nights, direct, weekend, ponte", () => {
    const form = doc().querySelector("form#explorer")!;
    expect(form.hasAttribute("hidden")).toBe(false);         // in place from the first paint
    expect(pageSource("/explorar/")).toMatch(/<noscript>\s*<style>#explorer,\s*\[data-broaden\]\{display:none\}<\/style>/);
    expect(pageSource("/explorar/")).toContain("Os filtros precisam de JavaScript");
    expect(form.querySelector("[data-old-search][hidden] button")).not.toBeNull();
    const names = form.querySelectorAll("[name]").map((e) => e.getAttribute("name"));
    // The selects first, then the two switches on one line (D79).
    expect(names).toEqual(["mostrar", "mostrar", "origem", "orcamento", "mes", "noites_min", "noites_max",
      "ida", "volta", "ponte", "ferias", "sexta", "diretos", "fim_de_semana", "ordem"]);
    expect(form.querySelectorAll('details[data-travel-dates] input[type="date"]').map((i) => i.getAttribute("name")))
      .toEqual(["ida", "volta"]);
    expect(form.querySelector("[data-reset]")).not.toBeNull();
    expect(form.querySelector("[data-copy]")).not.toBeNull();
    const origins = form.querySelectorAll("select[name=origem] option").map((o) => o.getAttribute("value"));
    expect(origins).toEqual(["LIS", "OPO", "FAO"]);
    const pontes = form.querySelectorAll("select[name=ponte] option").map((o) => o.getAttribute("value"));
    expect(pontes).toEqual(["", ...upcoming.map((p) => p.slug)]);
    expect(pontes[1]).toBe("1-dezembro-2026");                  // past ones are not offered
    expect(text(form.querySelector("[name=fim_de_semana]")!.parentNode!))
      .toBe("Só fins de semana (partida sexta ou sábado, regresso domingo ou segunda, até 3 noites)");
    const months = form.querySelectorAll("select[name=mes] option").map((o) => text(o));
    expect(months).toEqual(["Qualquer mês", "novembro de 2026", "dezembro de 2026", "janeiro de 2027",
      "fevereiro de 2027", "março de 2027"]);
  });

  it("loads each origin's low prices lazily, from its own JSON file", () => {
    const html = pageSource("/explorar/");
    const config = JSON.parse(doc().querySelector("#explorer-config")!.textContent);
    expect(config.generatedAt).toBe(data.meta.generated_at);
    expect(html).not.toContain("site-low-52734");              // Porto's row: not in the page
    for (const [origin, file] of Object.entries(data.lowPrices)) {
      const json = JSON.parse(readFileSync(join(distDir(), "explorar", "dados", `${origin}.json`), "utf8"));
      expect(json.rows).toEqual(file.rows);
      expect(json.generated_at).toBe(config.generatedAt);
      expect(json.places.origin).toBe(origin);
      for (const route of json.calendar) {
        const source = data.routes.routes.find((r) => r.key === route.key)!;
        expect(route.days).toEqual(source.calendar);
        expect(route.path).toBe(source.path);
      }
    }
    const porto = JSON.parse(readFileSync(join(distDir(), "explorar", "dados", "OPO.json"), "utf8"));
    expect(porto.places.cities).toEqual({ PAR: "Paris", MIL: "Milão" });
    expect(porto.places.airports).toEqual({ BVA: { name: "Beauvais", remote: true },
      MXP: { name: "Malpensa", remote: true } });
    // Each result links to its route page (D30), at the path the contract gives.
    const path = (key: string) => data.routes.routes.find((r) => r.key === key)!.path;
    expect(porto.places.paths).toEqual({ PAR: path("OPO-PAR"), MIL: path("OPO-MIL") });
  });

  it("draws a low price exactly like the route page does (one shared row, low-prices.ts)", () => {
    const explorer = doc().querySelector('#explorer-results li[data-obs="65457"]')!;
    const route = page("/voos/lisboa-madeira/").querySelector('[data-low-prices] li[data-obs="65457"]')!;
    // The explorer adds the destination (its photo and name) and how many other dates it has.
    const body = (li: typeof explorer) => {
      for (const el of li.querySelectorAll("h3, [data-photo], p")) {
        if (el.rawTagName !== "p" || text(el).startsWith("Mais ")) el.remove();
      }
      return text(li);
    };
    expect(body(explorer)).toBe(body(route));
    expect(body(route)).toContain("Encontrado por um viajante a 01/11/2026 às 13:10 · visto por nós a");   // D59
    expect(body(route)).toContain("Ver voo e reservar →");
  });

  it("keeps the island small", () => {
    const bytes = scripts().reduce((sum, code) => sum + gzipSync(code).length, 0);
    expect(bytes).toBeGreaterThan(1_000);
    expect(bytes).toBeLessThan(10_000);                          // all of it, as it travels
  });

  it("lists the upcoming pontes, linking an origin only to a page with prices, titled in pt-PT (D66)", () => {
    const links = doc().querySelectorAll("#pontes a");
    // Low prices and current calendar alternatives must both be reachable.
    expect(links.map((a) => a.getAttribute("href"))).toContain(PRICED);
    expect(doc().querySelector(`#pontes a[href="${PRICED}"]`)!.getAttribute("aria-label")).toBe("Ponte de Carnaval desde o Porto");
    const plain = doc().querySelectorAll("#pontes [data-no-prices]");
    expect(links.length + plain.length).toBe(upcoming.length * data.origins.origins.length);
    expect(builtPages()).toContain(PONTE);
    const destinations = upcoming.flatMap((p) => p.origins.map((o) => o.path)).filter((path) =>
      page(path).querySelector("#explorer-results > li, [data-calendar-options] > li") !== null);
    expect(links.map((a) => a.getAttribute("href"))).toEqual(destinations);
    for (const a of doc().querySelectorAll("#pontes a, #ferias-escolares a")) {
      const target = page(a.getAttribute("href")!);
      expect(target.querySelectorAll("#explorer-results > li, [data-calendar-options] > li").length, a.getAttribute("href")!).toBeGreaterThan(0);
    }
  });

  it("shows one date range per ponte, the days off, in the filter and the list (D66)", () => {
    const option = doc().querySelector('select[name=ponte] option[value="1-dezembro-2026"]')!;
    expect(text(option)).toBe("Ponte de 1 de dezembro (28 de novembro a 1 de dezembro)");
    const item = doc().querySelectorAll("#pontes li").find((li) => text(li).startsWith("Ponte de 1 de dezembro"))!;
    expect(text(item)).toContain("28 de novembro a 1 de dezembro");
    expect(text(doc().querySelector("main")!)).not.toContain("27 de novembro");   // the window, never shown
    expect(text(doc().querySelector("[data-window-rule]")!))
      .toBe("Nas pontes e nas férias escolares contam as viagens com partida a partir da véspera do primeiro dia livre e regresso até ao dia seguinte ao último.");
  });

  it("gives every ponte link a 24 px target with a gap between wrapped rows (WCAG 2.5.8)", () => {
    // Lighthouse's target-size failed on the real data (six origins wrap on a phone).
    for (const a of doc().querySelectorAll("#pontes a")) {
      expect(a.classList.contains("min-h-6") && a.classList.contains("min-w-6"), a.toString()).toBe(true);
      expect(a.parentNode?.classList.contains("gap-y-xs")).toBe(true);
    }
  });

  it("is in the navigation and indexable", () => {
    expect(page("/").querySelector('nav a[href="/explorar/"]')).not.toBeNull();
    expect(doc().querySelector('meta[name="robots"]')).toBeNull();
  });
});

describe("ponte pages", () => {
  it("are built for every ponte and origin, past ones too, at the contract's paths", () => {
    const paths = data.pontes.pontes.flatMap((p) => p.origins.map((o) => o.path));
    expect(paths.length).toBeGreaterThan(upcoming.length * 3);
    expect(paths).toContain(PAST);
    for (const path of paths) expect(builtPages(), path).toContain(path);
  });

  it("say when a ponte has passed and stay out of search (no 404 for an indexed page)", () => {
    const doc = page(PAST);
    expect(text(doc.querySelector("h1")!)).toBe("Fim de semana de Ano Novo desde Lisboa");
    expect(text(doc.querySelector("[data-past]")!)).toContain("Esta ponte já passou.");
    expect(doc.querySelector('meta[name="robots"]')!.getAttribute("content")).toBe("noindex");
    expect(doc.querySelectorAll("#explorer-results > li")).toHaveLength(0);
    expect(page(PONTE).querySelector("[data-past]")).toBeNull();
  });

  it("explain the long weekend, cite the law and stay out of search when empty", () => {
    const doc = page(PONTE);
    expect(text(doc.querySelector("h1")!)).toBe("Ponte de 1 de dezembro desde o Porto");
    const body = text(doc.querySelector("main")!);
    expect(body).toContain("Restauração da Independência");
    expect(body).toContain("28 de novembro a 1 de dezembro");     // days off
    expect(body).toContain("segunda-feira, 30 de novembro");        // the bridge
    expect(body).toContain("partida a partir de 27 de novembro e regresso até 2 de dezembro");
    expect(body).toContain("Código do Trabalho");
    expect(doc.querySelector('meta[name="robots"]')!.getAttribute("content")).toBe("noindex");
    expect(doc.querySelectorAll("#explorer-results > li")).toHaveLength(0);
    expect(doc.querySelector('a[href="/explorar/"]')).not.toBeNull();
  });

  it("list the low prices whose trip fits the window, and are indexable then", () => {
    const doc = page(PRICED);
    expect(text(doc.querySelector("h1")!)).toBe("Ponte de Carnaval desde o Porto");
    const items = doc.querySelectorAll("#explorer-results > li");
    expect(items.map((li) => li.getAttribute("data-obs"))).toEqual(["73602"]);
    expect(text(items[0].querySelector('[data-obs="73602"]')!)).toBe("85 €");
    expect(text(items[0])).toContain("dom, 7 fev → qua, 10 fev · 3 noites");
    expect(doc.querySelector('meta[name="robots"]')).toBeNull();
  });

  it("link the same ponte only from other origins with a fare", () => {
    const links = page(PONTE).querySelectorAll("[data-other-origins] a").map((a) => a.getAttribute("href"));
    expect(links).toEqual(["/pontes/1-dezembro-2026/lisboa/", "/pontes/1-dezembro-2026/faro/"]
      .filter((path) => page(path).querySelector("#explorer-results > li, [data-calendar-options] > li") !== null));
  });

  it("say when the holiday is optional (Carnaval)", () => {
    expect(text(page("/pontes/carnaval-2027/lisboa/").querySelector("main")!))
      .toContain("não é feriado obrigatório");
  });
});

describe("Lighthouse", () => {
  it("measures the explorer and a ponte page", () => {
    const config = JSON.parse(readFileSync(new URL("../lighthouserc.json", import.meta.url), "utf8"));
    const urls: string[] = config.ci.collect.url;
    expect(urls).toContain("http://localhost/explorar/");
    expect(urls).toContain(`http://localhost${PONTE}`);
  });
});
