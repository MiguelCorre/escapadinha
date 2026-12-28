// The site at full size (#14 acceptance: ~300 route pages, 6 origin pages, ~150 destination pages
// build within the build-time budget): a synthetic contract dataset the size of the real data
// (test/synthetic-data.ts, 360 routes, 6 origins, 156 destinations, fixture data) is built once
// into a temporary folder; the build time is measured and printed, and the pages are checked like
// the fixture build: counts, dormant notice, months without enough data, internal links, prices.
import { spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import { parse } from "node-html-parser";
import { cheapestTo } from "../src/lib/highlights";
import { routeIndexable } from "../src/lib/indexable";
import { MONTH_ROWS_SHOWN, pricesByMonth } from "../src/lib/months";
import { loadSiteData } from "../src/lib/site-data";
import { brokenLinks, builtPagesIn, pageSource, text } from "./html";
import { AIRLINE_PAGE, writeSyntheticData, type Synthetic } from "./synthetic-data";
import { traceableAmounts, untraceable } from "./trace";

const WEB_DIR = resolve(dirname(fileURLToPath(import.meta.url)), "..");
/** Build-time budget for the full-size site (D30): ~5 s measured on Miguel's PC (~18 s cold). */
export const BUILD_BUDGET_SECONDS = 120;

let dataDir = "";
let distDir = "";
let synthetic: Synthetic;
let seconds = 0;

beforeAll(() => {
  dataDir = mkdtempSync(join(tmpdir(), "pn-scale-data-"));
  distDir = mkdtempSync(join(tmpdir(), "pn-scale-dist-"));
  synthetic = writeSyntheticData(dataDir);
  const started = performance.now();
  const result = spawnSync(
    process.execPath,
    [join(WEB_DIR, "node_modules/astro/bin/astro.mjs"), "build", "--outDir", distDir],
    { cwd: WEB_DIR, encoding: "utf8", env: { ...process.env, SITE_DATA_DIR: dataDir, ASTRO_TELEMETRY_DISABLED: "1" } },
  );
  seconds = (performance.now() - started) / 1000;
  if (result.status !== 0) throw new Error(`astro build failed:\n${result.stdout}\n${result.stderr}`);
  console.info(`scale build: ${builtPagesIn(distDir).length} pages in ${seconds.toFixed(1)} s`);
}, 600_000);

afterAll(() => {
  for (const dir of [dataDir, distDir]) if (dir) rmSync(dir, { recursive: true, force: true });
});

const doc = (path: string) => parse(pageSource(path, distDir), { comment: false });
const noindex = (path: string) =>
  doc(path).querySelector('meta[name="robots"]')?.getAttribute("content")?.includes("noindex") ?? false;

describe("full-size build (synthetic data)", () => {
  it("is valid contract data of the real data's size", () => {
    const data = loadSiteData(dataDir);
    expect(data.meta.fixture).toBe(true);
    expect(data.routes.routes).toHaveLength(360);
    expect(data.origins.origins).toHaveLength(6);
    expect(data.destinations.destinations.length).toBeGreaterThanOrEqual(150);
    expect(synthetic.dormant.length).toBeGreaterThan(0);
  });

  it("builds every route, origin and destination page within the budget", () => {
    const pages = builtPagesIn(distDir);
    expect(pages.filter((p) => p.startsWith("/voos/"))).toHaveLength(360);
    expect(pages.filter((p) => /^\/partidas\/[^/]+\/$/.test(p))).toHaveLength(6);
    expect(pages.filter((p) => /^\/destinos\/[^/]+\/$/.test(p))).toHaveLength(synthetic.destinations.length);
    expect(seconds).toBeLessThan(BUILD_BUDGET_SECONDS);
  });

  it("shows the dormant notice on dormant routes only", () => {
    const [dormant] = synthetic.dormant;
    const notice = doc(dormant.path).querySelector("[data-dormant]")!;
    expect(notice.textContent).toContain("Rota adormecida");
    expect(notice.textContent).toContain("01/09/2026");           // last price seen
    const active = synthetic.routes.find((r) => r.status === "active")!;
    expect(doc(active.path).querySelector("[data-dormant]")).toBeNull();
    const origin = synthetic.origins.find((o) => o.iata === dormant.origin)!;
    expect(doc(origin.path).querySelector(`li[data-route="${dormant.key}"]`)!.textContent).toContain("adormecida");
  });

  it("keeps route pages and hubs with nothing to show out of the index and the sitemap (#76)", () => {
    const sitemap = readFileSync(join(distDir, "sitemap.xml"), "utf8");
    const listed = (path: string) => sitemap.includes(`<loc>https://pontonomada.pt${path}</loc>`);
    const byKey = new Map(synthetic.routes.map((r) => [r.key, r]));
    const empty = synthetic.routes.filter((r) => !routeIndexable(r));
    expect(empty.length).toBeGreaterThan(synthetic.neverSeen.length);   // dormant ones too
    for (const r of empty) {
      expect(noindex(r.path), r.key).toBe(true);
      expect(listed(r.path), r.key).toBe(false);
    }
    for (const r of synthetic.routes.filter(routeIndexable).slice(0, 20)) {
      expect(noindex(r.path), r.key).toBe(false);
      expect(listed(r.path), r.key).toBe(true);
    }
    const emptyHub = synthetic.destinations.find((d) => d.routes.every((k) => !routeIndexable(byKey.get(k)!)))!;
    expect(emptyHub).toBeDefined();
    expect(noindex(emptyHub.path)).toBe(true);
    expect(listed(emptyHub.path)).toBe(false);
    expect(doc(emptyHub.path).querySelectorAll("[data-origin]")).toHaveLength(0);
    const links = doc(emptyHub.path).querySelectorAll("[data-unpriced] a").map((a) => a.getAttribute("href"));
    expect(links.sort()).toEqual(emptyHub.routes.map((k) => byKey.get(k)!.path).sort());
    const mixed = synthetic.destinations.find((d) => d.routes.some((k) => routeIndexable(byKey.get(k)!))
      && d.routes.some((k) => !routeIndexable(byKey.get(k)!)))!;
    expect(noindex(mixed.path)).toBe(false);
    const cards = doc(mixed.path).querySelectorAll("[data-origin]").map((e) => e.getAttribute("data-origin"));
    expect(cards.sort()).toEqual(mixed.routes.map((k) => byKey.get(k)!).filter(routeIndexable).map((r) => r.origin).sort());
    expect(text(doc(mixed.path).querySelector("[data-unpriced]")!)).toMatch(/^Sem preços para mostrar, por agora, desde /);
  });

  it("lists the destinations with a price first and the others as a compact list (D67)", () => {
    const data = loadSiteData(dataDir);
    const index = doc("/destinos/");
    const cities = (selector: string) => index.querySelectorAll(`${selector} [data-destination]`)
      .map((li) => li.getAttribute("data-destination")!).sort();
    const priced = data.destinations.destinations.filter((d) => cheapestTo(data, d) !== null).map((d) => d.city).sort();
    const without = data.destinations.destinations.filter((d) => cheapestTo(data, d) === null).map((d) => d.city).sort();
    expect(priced.length).toBeGreaterThan(0);
    expect(without.length).toBeGreaterThan(0);
    expect(cities("[data-destinations-priced]")).toEqual(priced);
    expect(cities("[data-destination-rest]")).toEqual(without);
    expect(text(index.querySelector("header p")!)).toContain(`Primeiro os ${priced.length} com preço`);
    // Every priced row shows its price on its observation; the compact lists show none.
    for (const li of index.querySelectorAll("[data-destinations-priced] [data-destination]")) {
      expect(li.querySelector("[data-obs][data-route]") !== null, li.getAttribute("data-destination")!).toBe(true);
    }
    const blocks = index.querySelectorAll("[data-destination-rest]");
    let counted = 0;
    for (const block of blocks) {
      const n = block.querySelectorAll("[data-destination]").length;
      expect(text(block.querySelector("h3")!)).toBe(`Sem preços recentes (${n})`);
      expect(text(block)).not.toMatch(/€/);
      // In its group it comes after the priced list.
      const group = block.closest("[data-destination-group]")!;
      const order = group.querySelectorAll("[data-destination]").map((li) => li.closest("[data-destination-rest]") !== null);
      expect(order).toEqual([...order].sort((a, b) => Number(a) - Number(b)));
      counted += n;
    }
    expect(counted).toBe(without.length);
  });

  it("builds every origin's prices by month, the long months folded, every row traced (D68)", () => {
    const data = loadSiteData(dataDir);
    let folded = 0;
    for (const origin of data.origins.origins) {
      const groups = pricesByMonth(data, origin.iata);
      const index = doc(origin.months_path!);
      const sections = index.querySelectorAll("[data-month]");
      expect(sections.map((s) => s.getAttribute("data-month"))).toEqual(groups.map((g) => g.month));
      groups.forEach((g, i) => {
        const rows = sections[i].querySelectorAll("[data-month-price]");
        expect(rows.map((li) => li.getAttribute("data-route"))).toEqual(g.rows.map((r) => r.route.key));
        expect(rows.map((li) => li.querySelector("[data-obs]")!.getAttribute("data-obs"))).toEqual(g.rows.map((r) => String(r.day.obs)));
        const more = sections[i].querySelectorAll("[data-month-more] [data-month-price]").length;
        expect(more).toBe(Math.max(0, g.rows.length - MONTH_ROWS_SHOWN));
        folded += more;
        const prices = g.rows.map((r) => r.day.price);
        expect([...prices].sort((a, b) => a - b)).toEqual(prices);
      });
      expect(index.querySelectorAll('a[rel~="sponsored"]')).toHaveLength(0);
      expect(noindex(origin.months_path!)).toBe(groups.length === 0);
    }
    expect(folded).toBeGreaterThan(0);          // the full-size data has months past the fold
  });

  it("says a route was never seen with a price, once, and only there (#76)", () => {
    const quiet = synthetic.neverSeen.find((r) => !r.demand || r.demand.pax_month >= 5000)!;
    expect(text(doc(quiet.path).querySelector("[data-never-seen]")!))
      .toBe("Ainda não vimos preços nesta rota: aparece aqui assim que encontrarmos um.");
    const thin = synthetic.neverSeen.find((r) => r.demand && r.demand.pax_month < 5000);
    if (thin) expect(doc(thin.path).querySelector("[data-never-seen]")).toBeNull();   // the thin note says it
    expect(doc(synthetic.dormant[0].path).querySelector("[data-never-seen]")).toBeNull();
    expect(doc(synthetic.routes.find((r) => r.cheapest)!.path).querySelector("[data-never-seen]")).toBeNull();
  });

  it("lists an origin's routes with nothing to show as plain links after the others (#76)", () => {
    for (const origin of synthetic.origins) {
      const page = doc(origin.path);
      for (const r of synthetic.routes.filter((x) => x.origin === origin.iata)) {
        const item = page.querySelectorAll(`li[data-route="${r.key}"]`);
        expect(item, r.key).toHaveLength(1);
        expect(item[0].closest("[data-unpriced]") !== null, r.key).toBe(!routeIndexable(r));
      }
    }
  });

  it("says when a month has too few days instead of showing a number", () => {
    const route = synthetic.routes.find((r) => r.status === "active"
      && r.months.some((m) => m.typical_low == null) && r.months.some((m) => m.typical_low != null))!;
    const rows = doc(route.path).querySelectorAll("[data-months] tbody tr");
    route.months.forEach((m, i) => {
      const text = rows[i].textContent;
      if (m.typical_low == null) {
        expect(text).toContain("ainda sem dados suficientes");
        expect(text).not.toMatch(/€/);
      } else expect(text).toMatch(/€/);
    });
  });

  it("shows demand as a passenger count and the thin and seasonal notes where they apply (D45)", () => {
    const withDemand = synthetic.routes.find((r) => r.demand && r.demand.pax_month >= 5000
      && r.demand.months.every((m) => m.pax > 0) && r.cheapest)!;
    const page = doc(withDemand.path);
    const line = page.querySelector("[data-demand]")!.textContent;
    expect(line).toContain("passageiros por mês");
    expect(line).toContain("dezembro de 2024");
    expect(line).not.toMatch(/€/);
    expect(page.querySelector("[data-demand-thin]")).toBeNull();
    expect(page.querySelector("[data-demand-seasonal]")).toBeNull();
    const thinNoPrice = synthetic.routes.find((r) => r.demand && r.demand.pax_month < 5000 && !r.cheapest)!;
    expect(doc(thinNoPrice.path).querySelector("[data-demand-thin]")!.textContent).toContain("Rota com pouca procura: os preços aparecem raramente");
    const thinPriced = synthetic.routes.find((r) => r.demand && r.demand.pax_month < 5000 && r.cheapest)!;
    expect(doc(thinPriced.path).querySelector("[data-demand-thin]")).toBeNull();
    const seasonal = synthetic.routes.find((r) => r.demand && r.demand.months.some((m) => m.pax === 0))!;
    const note = doc(seasonal.path).querySelector("[data-demand-seasonal]")!.textContent;
    expect(note).toContain("Rota sazonal");
    expect(note).toContain("janeiro, fevereiro, março e dezembro de 2024");
    // On the hub the tag sits on the origin's card, which only routes with something to show get (#76).
    const seasonalShown = synthetic.routes.find((r) => r.demand && r.demand.months.some((m) => m.pax === 0)
      && routeIndexable(r))!;
    const hub = synthetic.destinations.find((d) => d.code === seasonalShown.destination)!;
    expect(doc(hub.path).querySelector(`[data-origin="${seasonalShown.origin}"] [data-demand-seasonal]`)).not.toBeNull();
    const without = synthetic.routes.find((r) => r.demand === null)!;
    expect(doc(without.path).querySelector("[data-demand]")).toBeNull();
  });

  it("orders an origin page by price, then demand, with unpriced routes last", () => {
    const origin = synthetic.origins[0];
    const listed = doc(origin.path).querySelectorAll("section ul li[data-route]").map((li) => li.getAttribute("data-route")!);
    const byKey = new Map(synthetic.routes.map((r) => [r.key, r]));
    let kind = "";
    let previous: (typeof synthetic.routes)[number] | null = null;
    for (const key of listed) {
      const r = byKey.get(key)!;
      if (r.kind !== kind) { kind = r.kind; previous = null; }
      if (previous) {
        const a = previous.cheapest?.price ?? Infinity;
        const b = r.cheapest?.price ?? Infinity;
        expect(a <= b, `${previous.key} before ${key}`).toBe(true);
        if (a === b) expect((previous.demand?.pax_month ?? -1) >= (r.demand?.pax_month ?? -1), `${previous.key} before ${key}`).toBe(true);
      }
      previous = r;
    }
    expect(listed.length).toBe(synthetic.routes.filter((r) => r.origin === origin.iata).length);
  });

  it("gives an airline's own low price the airline's button and the direct disclosure (D70)", () => {
    const data = loadSiteData(dataDir);
    const direct = data.labels.disclosure.direct!;
    let own = 0, partner = 0, mixed = 0, ownOnly = 0;
    for (const route of data.routes.routes) {
      const rows = (data.lowPrices[route.origin]?.rows ?? []).filter((r) => r[1] === route.destination);
      if (rows.length === 0) continue;
      const page = doc(route.path);
      const list = page.querySelector("[data-low-prices]")!;
      const kinds = new Set<string>();
      for (const r of rows) {
        const li = list.querySelector(`li[data-obs="${r[0]}"]`);
        if (!li) continue;                       // a live promotion's own date is not repeated
        const a = li.querySelector("a.btn")!;
        expect(a.getAttribute("href")).toBe(r[11]);
        kinds.add(r[14]!);
        if (r[14] === "airline") {
          expect(a.getAttribute("href")!.startsWith(AIRLINE_PAGE)).toBe(true);
          expect(text(a)).toBe("Ver voo na Ryanair →");
          expect(text(li.querySelector("[data-direct]")!)).toBe(direct);
          own += 1;
        } else {
          expect(text(a)).toBe("Ver voo e reservar →");
          expect(li.querySelector("[data-direct]")).toBeNull();
          partner += 1;
        }
      }
      // The list's own notes follow its rows: the partner's disclosure only with a partner row.
      expect(list.querySelector("[data-partner-note]") !== null, route.key).toBe(kinds.has("partner"));
      expect(list.querySelector("[data-direct-note]") !== null, route.key).toBe(kinds.has("airline"));
      if (kinds.size === 2) mixed += 1;
      if (kinds.size === 1 && kinds.has("airline")) ownOnly += 1;
    }
    expect(own).toBeGreaterThan(50);
    expect(partner).toBeGreaterThan(own);
    expect(mixed).toBeGreaterThan(0);
    expect(ownOnly).toBeGreaterThan(0);
    // The explorer's list, built for the default origin: the same row, the same line.
    const explorer = doc("/explorar/");
    for (const li of explorer.querySelectorAll("#explorer-results li[data-obs]")) {
      const href = li.querySelector("a.btn")?.getAttribute("href") ?? "";
      expect(li.querySelector("[data-direct]") !== null).toBe(href.startsWith(AIRLINE_PAGE));
    }
  });

  it("offers every active route in the home page's route finder, each an existing page (D71)", () => {
    const options = doc("/").querySelectorAll("form[data-route-finder] select[data-finder-destinations] option");
    const active = synthetic.routes.filter((r) => r.status === "active");
    const concrete = options.filter((o) => o.getAttribute("value")?.startsWith("/voos/"));
    expect(concrete.map((o) => o.getAttribute("value")).sort()).toEqual(active.map((r) => r.path).sort());
    const built = new Set(builtPagesIn(distDir));
    for (const o of options) expect(built.has(o.getAttribute("value")!), o.getAttribute("value")).toBe(true);
  });

  it("only links to pages that exist", () => {
    expect(brokenLinks(distDir)).toEqual([]);
  });

  it("traces every price on the route, origin and destination pages", () => {
    const amounts = traceableAmounts(loadSiteData(dataDir));
    const problems: string[] = [];
    let checked = 0;
    for (const path of builtPagesIn(distDir)) {
      const result = untraceable(pageSource(path, distDir), amounts);
      checked += result.checked;
      problems.push(...result.problems.map((p) => `${path}: ${p}`));
    }
    expect(problems.slice(0, 10)).toEqual([]);
    expect(checked).toBeGreaterThan(10_000);
  });
});
