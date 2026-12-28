// D67: the menu and the footer's site map, what the home page shows besides its promotions (every
// origin's low prices, the next long weekends), what a promotion page offers under the promotion
// (the route's other low prices, "Planeia a viagem", the other live promotions) and the
// destinations index (groups, prices, the search box). Built from the committed fixtures;
// expected values are read off the fixture JSON by hand (Lisboa's low prices are all Madeira,
// the cheapest 40 € on obs 65457 against a typical 55,50 €; Porto's two routes with low prices,
// OPO-MIL and OPO-PAR, both have a live promotion: 412 and 408, whose page is 405's path).
import { describe, expect, it } from "vitest";
import type { HTMLElement } from "node-html-parser";
import { ponteItems } from "../src/lib/explorer-data";
import { cheapestTo, originHighlights, otherPromotions } from "../src/lib/highlights";
import { folded, matchesQuery, statusLine } from "../src/lib/list-filter";
import { NAV, navSection } from "../src/lib/nav";
import { pagePromotions } from "../src/lib/promotion";
import { tipsForTrip } from "../src/lib/related";
import { destinationsFrom } from "../src/lib/routes";
import { itinerarySchema } from "../src/lib/content";
import { FIXTURES_DIR, loadSiteData } from "../src/lib/site-data";
import { entries } from "./content-entries";
import { builtPages, page, text } from "./html";

const data = loadSiteData(FIXTURES_DIR);
const LIVE = "/promos/412-porto-milao/";
const EXPIRED = "/promos/397-lisboa-paris/";

describe("the menu (D67)", () => {
  it("names every section, each an existing page", () => {
    const links = page("/").querySelectorAll('nav[aria-label="Principal"] a');
    expect(links.map((a) => [text(a), a.getAttribute("href")])).toEqual(NAV.map((n) => [n.label, n.href]));
    expect(NAV.map((n) => n.label)).toEqual(["Promoções", "Explorar", "Partidas", "Destinos", "Roteiros", "Dicas"]);
    for (const n of NAV) expect(builtPages(), n.href).toContain(n.href.split("#")[0]);
  });

  it("knows the section of every kind of page", () => {
    expect(navSection("/")).toBe("promos");
    expect(navSection("/promos/")).toBe("promos");
    expect(navSection(LIVE)).toBe("promos");
    expect(navSection("/alertas/")).toBe("promos");   // D72
    expect(navSection("/explorar/")).toBe("explorar");
    expect(navSection("/pontes/carnaval-2027/porto/")).toBe("explorar");
    expect(navSection("/ferias-escolares/natal-2026-continente/lisboa/")).toBe("explorar");
    expect(navSection("/partidas/lisboa/")).toBe("partidas");
    expect(navSection("/voos/lisboa-paris/")).toBe("partidas");
    expect(navSection("/destinos/paris/")).toBe("destinos");
    expect(navSection("/roteiros/paris-em-3-dias/")).toBe("roteiros");
    expect(navSection("/dicas/")).toBe("dicas");
    expect(navSection("/sobre/")).toBeNull();
    expect(navSection(null)).toBeNull();
  });

  it("marks the section the page is in, and only that one", () => {
    const marked = (path: string) => page(path).querySelectorAll('nav[aria-label="Principal"] a')
      .filter((a) => a.classList.contains("decoration-accent")).map((a) => text(a));
    expect(marked("/")).toEqual(["Promoções"]);
    expect(marked("/voos/lisboa-paris/")).toEqual(["Partidas"]);
    expect(marked("/destinos/paris/")).toEqual(["Destinos"]);
    expect(marked("/pontes/carnaval-2027/porto/")).toEqual(["Explorar"]);
    expect(marked("/sobre/")).toEqual([]);
    // The page that is the link's own target says so to a screen reader.
    const current = (path: string) => page(path).querySelectorAll('nav[aria-label="Principal"] a[aria-current="page"]').map((a) => text(a));
    expect(current("/explorar/")).toEqual(["Explorar"]);
    expect(current("/voos/lisboa-paris/")).toEqual([]);
  });
});

describe("the footer's site map (D67)", () => {
  it("links every origin page and every section from every page", () => {
    const wanted = [...data.origins.origins.map((o) => o.path), "/promos/", "/explorar/", "/explorar/#pontes",
      "/destinos/", "/roteiros/", "/dicas/", "/sobre/", "/privacidade/", "/alertas/"];
    for (const path of builtPages()) {
      const map = page(path).querySelector("footer [data-site-map]");
      expect(map !== null, path).toBe(true);
      for (const href of wanted) expect(map!.querySelector(`a[href="${href}"]`) !== null, `${path} -> ${href}`).toBe(true);
      for (const a of map!.querySelectorAll("a")) expect(a.classList.contains("foot-link"), path).toBe(true);
    }
    expect(text(page("/").querySelector('footer [data-site-map] a[href="/partidas/porto/"]')!)).toBe("Desde o Porto");
    // The committed calendar of school breaks is a draft (D61): no such link in a fixture build.
    expect(page("/").querySelector('footer a[href="/explorar/#ferias-escolares"]') === null)
      .toBe(data.schoolHolidays.breaks.length === 0);
  });
});

describe("the home page's low prices by origin (D67)", () => {
  const home = () => page("/");

  it("has one card per origin, in the contract's order, each a link to the origin page", () => {
    const cards = home().querySelectorAll("[data-home-lows] [data-origin-lows]");
    expect(cards.map((c) => c.getAttribute("data-origin-lows"))).toEqual(data.origins.origins.map((o) => o.iata));
    for (const [i, o] of data.origins.origins.entries()) {
      expect(cards[i].querySelector("h3 a")!.getAttribute("href")).toBe(o.path);
      expect(cards[i].querySelectorAll(`a[href="${o.path}"]`).length).toBe(2);   // the name and the count
    }
    expect(text(cards[0].querySelector("h3")!)).toBe("Desde Lisboa");
    expect(text(cards[1].querySelector("h3")!)).toBe("Desde o Porto");
  });

  it("leads an origin with its biggest discounts, one row per destination, the price on its observation", () => {
    const lisboa = home().querySelector('[data-origin-lows="LIS"]')!;
    const rows = lisboa.querySelectorAll("li");
    expect(rows.length).toBe(1);                                         // five low prices, one destination
    expect(rows[0].getAttribute("data-obs")).toBe("65457");
    expect(rows[0].getAttribute("data-route")).toBe("LIS-FNC");
    expect(rows[0].querySelector("a")!.getAttribute("href")).toBe("/voos/lisboa-madeira/");
    expect(text(rows[0].querySelector("a")!)).toBe("Madeira");
    expect(text(rows[0])).toContain("sáb, 12 dez → ter, 15 dez · 3 noites");
    expect(text(rows[0].querySelector('span[data-obs="65457"]')!)).toBe("40 €");
    expect(text(rows[0].querySelector(".tag-success")!)).toBe("−28%");
    expect(lisboa.querySelector("[data-no-lows]")).toBeNull();
  });

  it("leaves out a route with a live promotion and falls back on the origin's cheapest routes", () => {
    // Porto's low prices are all on OPO-MIL and OPO-PAR, both in promotion (their cards are above).
    const porto = originHighlights(data).find((h) => h.origin.iata === "OPO")!;
    expect(porto.lows).toEqual([]);
    expect(porto.cheapest.length).toBeGreaterThan(0);
    const card = home().querySelector('[data-origin-lows="OPO"]')!;
    expect(porto.allPromoted).toBe(true);
    expect(text(card.querySelector("[data-no-lows]")!)).toBe("Os preços baixos desta partida estão nas promoções, acima. Estes foram os voos mais baratos que encontrámos.");
    // Faro has no low price at all: it says so.
    expect(originHighlights(data).find((h) => h.origin.iata === "FAO")!.allPromoted).toBe(false);
    expect(text(home().querySelector('[data-origin-lows="FAO"] [data-no-lows]')!)).toBe("Sem preços abaixo do habitual neste momento. Estes foram os voos mais baratos que encontrámos.");
    const rows = card.querySelectorAll("li");
    expect(rows.map((r) => r.getAttribute("data-route"))).toEqual(porto.cheapest.map((r) => r.key));
    expect(rows.map((r) => r.getAttribute("data-obs"))).toEqual(porto.cheapest.map((r) => String(r.cheapest!.obs)));
    const prices = porto.cheapest.map((r) => r.cheapest!.price);
    expect([...prices].sort((a, b) => a - b)).toEqual(prices);           // cheapest first
    // Every origin of the fixtures has a row of one kind or the other.
    for (const h of originHighlights(data)) expect(h.lows.length + h.cheapest.length, h.origin.iata).toBeGreaterThan(0);
  });

  it("counts an origin's destinations as its own page and the origins index do", () => {
    for (const origin of data.origins.origins) {
      const n = destinationsFrom(origin);
      expect(n).toBe(data.routes.routes.filter((r) => r.origin === origin.iata).length);
      const link = home().querySelector(`[data-origin-lows="${origin.iata}"] > p a[href="${origin.path}"]`)!;
      expect(text(link).startsWith(`${n} destino`), origin.iata).toBe(true);
      expect(text(page(origin.path).querySelector("header p")!).startsWith(`${n} destino`), origin.iata).toBe(true);
    }
  });

  it("says the prices are automatic and has no booking link (the route page has it)", () => {
    const section = home().querySelector("[data-home-lows]")!;
    expect(text(section)).toContain("Aparecem automaticamente, sem revisão");
    expect(section.querySelector('a[href="/explorar/"]')).not.toBeNull();
    expect(home().querySelectorAll('a[rel~="sponsored"]')).toHaveLength(0);
  });

  it("lists the next long weekends, as the explorer names them", () => {
    const next = ponteItems(data).slice(0, 3);
    expect(next.length).toBe(3);
    const items = home().querySelectorAll("[data-home-pontes] [data-ponte]");
    expect(items.map((li) => li.getAttribute("data-ponte"))).toEqual(next.map((p) => p.slug));
    expect(text(items[0])).toContain(next[0].label);
    expect(text(items[0])).toContain(next[0].range);
    expect(home().querySelector('[data-home-pontes] a[href="/explorar/#pontes"]')).not.toBeNull();
    // The explorer still lists every upcoming one, from the same items.
    expect(page("/explorar/").querySelectorAll("#pontes [data-ponte]").length).toBe(ponteItems(data).length);
  });
});

describe("under a promotion (D67)", () => {
  it("a live one lists the route's other low prices, never its own dates", () => {
    const section = page(LIVE).querySelector("[data-more-dates]")!;
    expect(text(section.querySelector("h2")!)).toBe("Mais datas baratas do Porto para Milão");
    const rows = section.querySelectorAll("li[data-obs]");
    expect(rows.map((r) => r.getAttribute("data-obs"))).toEqual(["73602"]);      // 71428 is the promotion
    expect(text(rows[0].querySelector('p[data-obs="73602"]')!)).toBe("85 €");
    expect(section.querySelector('a[href="/voos/porto-milao/"]')).not.toBeNull();
    // Its links are tracked ones with the site disclosure in the list's own block.
    const link = section.querySelector('a[rel~="sponsored"]')!;
    expect(text(link.closest("[data-cta]")!)).toContain("Publicidade: podemos receber uma comissão se reservares através das ligações de afiliado");
  });

  it("an expired one has no low prices with links, only where to look next", () => {
    const doc = page(EXPIRED);
    expect(doc.querySelector("[data-more-dates]")).toBeNull();
    expect(doc.querySelectorAll('a[rel~="sponsored"]')).toHaveLength(0);
    expect(doc.querySelector('[data-plan] a[href="/voos/lisboa-paris/"]')).not.toBeNull();
    const cards = doc.querySelectorAll("[data-other-promotions] [data-deal]").map((c) => Number(c.getAttribute("data-deal")));
    expect(cards.sort()).toEqual(pagePromotions(data).filter((p) => p.live).map((p) => p.id).sort());
    expect(doc.querySelector('[data-other-promotions] a[href="/promos/"]')).not.toBeNull();
  });

  it("offers the other live promotions: the same origin's first, never its own route", () => {
    const current = data.promotions.promotions.find((p) => p.id === 412)!;
    expect(otherPromotions(data, current).map((p) => p.id)).toEqual([408]);
    const cards = page(LIVE).querySelectorAll("[data-other-promotions] [data-deal]");
    expect(cards.map((c) => c.getAttribute("data-deal"))).toEqual(["408"]);
    // An expired LIS-PAR page: no live promotion from Lisboa, so the ones to Paris come first.
    const expired = data.promotions.promotions.find((p) => p.id === 397)!;
    expect(otherPromotions(data, expired).map((p) => p.route)).toEqual(["OPO-PAR", "OPO-MIL"]);
    expect(otherPromotions(data, expired, 1).map((p) => p.route)).toEqual(["OPO-PAR"]);
  });

  it("plans the trip: the itinerary, the route's pages and the tips to read first", () => {
    const plan = page(EXPIRED).querySelector("[data-plan]")!;
    expect(text(plan.querySelector("h2")!)).toBe("Planeia a viagem");
    expect(plan.querySelector("[data-itinerary] a")!.getAttribute("href")).toBe("/roteiros/paris-em-3-dias/");
    for (const href of ["/voos/lisboa-paris/", "/destinos/paris/", "/partidas/lisboa/"]) {
      expect(plan.querySelector(`a[href="${href}"]`), href).not.toBeNull();
    }
    const tips = plan.querySelectorAll("[data-trip-tips] li a");
    expect(tips.length).toBeGreaterThan(0);
    expect(tips.length).toBeLessThanOrEqual(4);
    for (const a of tips) expect(a.getAttribute("href")).toMatch(/^\/dicas\/[a-z0-9-]+\/$/);
    // No price in the block (it is content, D33).
    expect(text(plan)).not.toMatch(/€/);
    // Milão has no test-only itinerary: the line shows only a real reviewed one (read from
    // the files, D74), else there is no such line; the rest stays.
    const milan = page(LIVE).querySelector("[data-plan]")!;
    const real = entries("itineraries", itinerarySchema).filter((e) => e.built && e.data.destination === "MIL");
    const line = milan.querySelector("[data-itinerary] a");
    if (real.length === 0) expect(line).toBeNull();
    else expect(real.map((e) => e.path)).toContain(line!.getAttribute("href"));
    expect(milan.querySelector('a[href="/destinos/milao/"]')).not.toBeNull();
  });

  it("orders the tips: the destination's first, then the general ones, newest check first", () => {
    const tip = (id: string, destinations: string[], last_checked: string) =>
      ({ id, data: { title: id, description: id, destinations, last_checked } });
    const entries = [tip("geral-antiga", [], "2026-01-01"), tip("paris", ["PAR"], "2026-02-01"),
      tip("geral-nova", [], "2026-03-01"), tip("roma", ["ROM"], "2026-04-01")];
    expect(tipsForTrip("PAR", entries, 4).map((t) => t.path))
      .toEqual(["/dicas/paris/", "/dicas/geral-nova/", "/dicas/geral-antiga/"]);
    expect(tipsForTrip("PAR", entries, 2).map((t) => t.path)).toEqual(["/dicas/paris/", "/dicas/geral-nova/"]);
    expect(tipsForTrip("MIL", entries, 4).map((t) => t.path)).toEqual(["/dicas/geral-nova/", "/dicas/geral-antiga/"]);
  });
});

describe("an origin page's promotions (D67)", () => {
  it("leads with the live promotions that leave from there, and only those", () => {
    const cards = page("/partidas/porto/").querySelectorAll("[data-origin-promotions] [data-deal]");
    expect(cards.map((c) => Number(c.getAttribute("data-deal"))).sort()).toEqual([408, 412]);
    expect(text(page("/partidas/porto/").querySelector("[data-origin-promotions] h2")!)).toBe("Promoções ativas desde o Porto");
    expect(page("/partidas/lisboa/").querySelector("[data-origin-promotions]")).toBeNull();
    expect(page("/partidas/porto/").querySelectorAll('a[rel~="sponsored"]')).toHaveLength(0);
  });
});

describe("the destinations index (D67)", () => {
  const doc = () => page("/destinos/");

  it("groups every destination once, by kind: the priced ones first, each part from A to Z", () => {
    const groups = doc().querySelectorAll("[data-destination-group]");
    expect(groups.map((g) => g.getAttribute("data-destination-group"))).toEqual(["europe", "domestic", "long_haul"]);
    expect(groups.map((g) => text(g.querySelector("h2")!))).toEqual(["Curto e médio curso", "Portugal", "Longo curso"]);
    const cities = (root: HTMLElement | null) => (root?.querySelectorAll("[data-destination]") ?? []).map((li) => li.getAttribute("data-destination")!);
    const sorted = (list: string[]) => [...list].sort((a, b) => a.localeCompare(b, "pt"));
    const names: string[] = [];
    let unpriced = 0;
    for (const g of groups) {
      const priced = cities(g.querySelector("[data-destinations-priced]"));
      const rest = cities(g.querySelector("[data-destination-rest]"));
      expect(priced).toEqual(sorted(priced));
      expect(rest).toEqual(sorted(rest));
      // The group's own order: every priced destination, then the ones without a recent price.
      expect(cities(g)).toEqual([...priced, ...rest]);
      for (const city of priced) expect(cheapestTo(data, data.destinations.destinations.find((d) => d.city === city)!), city).not.toBeNull();
      for (const city of rest) expect(cheapestTo(data, data.destinations.destinations.find((d) => d.city === city)!), city).toBeNull();
      // The compact list says how many it holds, shows no price, and is a group the search box hides.
      const block = g.querySelector("[data-destination-rest]");
      if (block) {
        expect(text(block.querySelector("h3")!)).toBe(`Sem preços recentes (${rest.length})`);
        expect(text(block)).not.toMatch(/€/);
      }
      expect(text(g.querySelector("p")!)).toContain(`${priced.length} com preços recentes`);
      names.push(...priced, ...rest);
      unpriced += rest.length;
    }
    expect(unpriced).toBe(data.destinations.destinations.filter((d) => cheapestTo(data, d) === null).length);
    // Every fixture destination has a price: the compact list is checked on the full-size
    // build (scale.test.ts), whose data has destinations without one.
    expect(names.sort()).toEqual(data.destinations.destinations.map((d) => d.city).sort());
    expect(doc().querySelector("[data-list-filter]")!.getAttribute("data-list-groups")).toBe("[data-destination-group], [data-destination-rest]");
    for (const g of groups) expect(doc().querySelector(`a[href="#grupo-${g.getAttribute("data-destination-group")}"]`)).not.toBeNull();
  });

  it("shows each destination's cheapest price found now from any origin, on its observation", () => {
    for (const d of data.destinations.destinations) {
      const li = doc().querySelector(`[data-destination="${d.city}"]`)!;
      const best = cheapestTo(data, d);
      const priced = li.querySelector("[data-obs]");
      if (!best) { expect(priced, d.city).toBeNull(); continue; }
      expect(priced!.getAttribute("data-obs"), d.city).toBe(String(best.offer.obs));
      expect(priced!.getAttribute("data-route"), d.city).toBe(best.route.key);
      const others = data.routes.routes.filter((r) => d.routes.includes(r.key) && r.status === "active" && r.cheapest);
      expect(Math.min(...others.map((r) => r.cheapest!.price)), d.city).toBe(best.offer.price);
    }
    // Paris: cheapest from Porto (49 €), not from Lisboa.
    const paris = data.destinations.destinations.find((d) => d.code === "PAR")!;
    expect(text(doc().querySelector('[data-destination="Paris"] [data-obs]')!)).toBe("desde 49 €");
    expect(cheapestTo(data, paris)!.route.key).toBe("OPO-PAR");
  });

  it("marks the destinations with a live promotion or a reviewed itinerary", () => {
    const marked = (attr: string) => doc().querySelectorAll(`[data-destination] [${attr}]`)
      .map((e) => e.closest("[data-destination]")!.getAttribute("data-destination")).sort();
    expect(marked("data-has-promotion")).toEqual(["Milão", "Paris"]);
    expect(marked("data-has-itinerary")).toContain("Paris");
  });

  it("has a search box that is hidden until its script runs, which stores nothing", () => {
    const box = doc().querySelector("[data-list-filter]")!;
    expect(box.hasAttribute("hidden")).toBe(true);
    expect(box.getAttribute("data-list-filter")).toBe("[data-destination]");
    expect(box.querySelector('input[type="search"]')).not.toBeNull();
  });

  it("matches names without accents or case", () => {
    expect(folded("São Miguel")).toBe("sao miguel");
    expect(matchesQuery("São Miguel", "sao")).toBe(true);
    expect(matchesQuery("Milão", "MILA")).toBe(true);
    expect(matchesQuery("Paris", "")).toBe(true);
    expect(matchesQuery("Paris", "lis")).toBe(false);
    expect(statusLine(8, " ")).toBe("");
    expect(statusLine(0, "xyz")).toBe("Nenhum destino com esse nome.");
    expect(statusLine(1, "par")).toBe("1 destino");
    expect(statusLine(3, "a")).toBe("3 destinos");
  });
});
