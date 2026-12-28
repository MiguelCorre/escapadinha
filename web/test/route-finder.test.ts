// D71: "De → Para" on the home page (src/lib/route-finder.ts, RouteFinder.astro). The rule on
// made-up routes, then the built home page against the committed fixtures: one destination
// list per origin, every option a route page at the contract's path, the form hidden until its
// script runs, the fallback links, no price, and a script that stores nothing and calls nobody.
import { readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import type { Route, SiteData } from "../src/lib/contract";
import { finderOrigins } from "../src/lib/route-finder";
import { destinationsFrom } from "../src/lib/routes";
import { FIXTURES_DIR, loadSiteData } from "../src/lib/site-data";
import { builtPages, page, text } from "./html";

const WEB = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const data = loadSiteData(FIXTURES_DIR);

function route(key: string, city: string, over: Partial<Route> = {}): Route {
  const [origin, destination] = key.split("-");
  return { ...data.routes.routes[0], key, origin, destination, city, path: `/voos/${key.toLowerCase()}/`,
    status: "active", ...over } as Route;
}

describe("finderOrigins (D71)", () => {
  const routes = [
    route("LIS-ZZZ", "Zurique"), route("LIS-AAA", "Atenas"), route("LIS-EEE", "Évora"),
    route("LIS-CCC", "Colónia", { status: "dormant" }), route("OPO-AAA", "Atenas"),
  ];
  const origins = finderOrigins({ ...data, routes: { version: 1, routes } } as SiteData);

  it("lists each origin's active routes A to Z, at the route's own path", () => {
    expect(origins.map((o) => o.iata)).toEqual(["LIS", "OPO"]);        // Faro has no route here
    expect(origins[0].destinations).toEqual([
      { name: "Atenas", path: "/voos/lis-aaa/" }, { name: "Évora", path: "/voos/lis-eee/" },
      { name: "Zurique", path: "/voos/lis-zzz/" },
    ]);
    expect(origins[1].destinations.map((d) => d.path)).toEqual(["/voos/opo-aaa/"]);
  });

  it("leaves out dormant routes and takes the origin's page from the contract", () => {
    expect(origins.flatMap((o) => o.destinations.map((d) => d.name))).not.toContain("Colónia");
    expect(origins[0].path).toBe(data.origins.origins.find((o) => o.iata === "LIS")!.path);
  });
});

describe("the home page's route finder (D71)", () => {
  const box = page("/").querySelector("[data-route-finder-box]")!;
  const form = box.querySelector("form[data-route-finder]")!;
  const expected = finderOrigins(data);

  it("sits under the heading, before the promotions, hidden until its script runs", () => {
    expect(form.hasAttribute("hidden")).toBe(true);
    const main = page("/").querySelector("main")!.innerHTML;
    expect(main.indexOf("data-route-finder-box")).toBeGreaterThan(main.indexOf("<h1"));
    expect(main.indexOf("data-route-finder-box")).toBeLessThan(main.indexOf('id="promocoes"'));
  });

  it("has every origin and, for each, its destinations as route pages that exist", () => {
    const origin = form.querySelector("select[data-finder-origin]")!;
    expect(origin.querySelectorAll("option").map((o) => [o.getAttribute("value"), text(o)]))
      .toEqual(expected.map((o) => [o.iata, o.name]));
    const lists = form.querySelectorAll("select[data-finder-destinations]");
    expect(lists.map((s) => s.getAttribute("data-finder-destinations"))).toEqual(expected.map((o) => o.iata));
    lists.forEach((list, i) => {
      const options = list.querySelectorAll("option").map((o) => ({ name: text(o), path: o.getAttribute("value")! }));
      const airport = data.origins.origins.find((o) => o.iata === expected[i].iata)!;
      const dated = data.routes.routes.some((r) => r.origin === airport.iata && r.status === "active" && r.calendar.length);
      expect(options).toEqual([{ name: "Qualquer destino", path: dated && airport.months_path || airport.path }, ...expected[i].destinations]);
      expect(form.querySelectorAll(`label[for="${list.getAttribute("id")}"]`)).toHaveLength(1);
      for (const o of options) expect(builtPages(), o.path).toContain(o.path);
      // Only the first origin's list is shown and enabled before the script runs.
      expect(list.hasAttribute("hidden")).toBe(i > 0);
      expect(list.hasAttribute("disabled")).toBe(i > 0);
      expect(list.getAttribute("aria-label")).toMatch(/^Destino desde /);
    });
    const active = data.routes.routes.filter((r) => r.status === "active").length;
    expect(lists.reduce((n, l) => n + l.querySelectorAll("option").length - 1, 0)).toBe(active);
    expect(form.querySelector("label select")).toBeNull();
    expect(form.querySelector("select[data-finder-month]")).not.toBeNull();
  });

  it("keeps, without JavaScript, a link to every origin page with its count of destinations", () => {
    const fallback = box.querySelector("[data-finder-fallback]")!;
    expect(fallback.hasAttribute("hidden")).toBe(false);
    expect(fallback.querySelectorAll("a").map((a) => a.getAttribute("href"))).toEqual(expected.map((o) => o.path));
    for (const o of expected) {
      // The origin page lists every route, the dormant ones too: its one count (D67).
      const n = destinationsFrom(data.origins.origins.find((x) => x.iata === o.iata)!);
      expect(text(fallback)).toContain(`${o.name} (${n} ${n === 1 ? "destino" : "destinos"})`);
    }
  });

  it("shows no price and no booking link", () => {
    expect(text(box)).not.toMatch(/€|EUR/);
    expect(box.querySelectorAll('a[rel~="sponsored"]')).toHaveLength(0);
    expect(box.querySelectorAll("[data-obs], [data-deal]")).toHaveLength(0);
  });

  it("is ours: its script stores nothing and calls nobody", () => {
    for (const file of ["src/lib/route-finder.ts", "src/components/RouteFinder.astro"]) {
      const source = readFileSync(join(WEB, file), "utf8");
      expect(/localStorage|sessionStorage|indexedDB|document\.cookie|fetch\(|XMLHttpRequest|sendBeacon|WebSocket|navigator\./.test(source), file).toBe(false);
    }
  });
});
