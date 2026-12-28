import { describe, expect, it } from "vitest";
import { arrivals, transportId, transportTo, travelOptions } from "../src/lib/airport-transport";
import links from "../src/lib/airport-transport.json";
import { FIXTURES_DIR, loadSiteData } from "../src/lib/site-data";
import { page, text } from "./html";

const data = loadSiteData(FIXTURES_DIR);

describe("getting from the actual arrival airport", () => {
  it("only sends readers to named sources with secure links", () => {
    expect(new Set(links.map((r) => r.code)).size).toBe(links.length);
    for (const link of links) {
      expect(link.code).toMatch(/^[A-Z]{3}$/);
      expect(link.destination).toMatch(/^[A-Z]{3}$/);
      expect(link.source.length).toBeGreaterThan(1);
      expect(link.tip.length).toBeGreaterThan(40);
      expect(link.tip).not.toMatch(/[€$£]|\d{1,2}:\d{2}/);
      const url = new URL(link.url);
      expect(url.protocol).toBe("https:");
      expect(url.username + url.password).toBe("");
      expect(url.search).not.toMatch(/utm_|affiliate|partner|ref=/i);
    }
  });

  it("keeps the airport and city together and ignores unknown combinations", () => {
    expect(transportTo("LON", "STN")?.tip).toContain("Liverpool Street");
    expect(transportTo("LON", "LTN")?.tip).toContain("DART");
    expect(transportTo("LON", undefined)).toBeUndefined();
    expect(transportTo("PAR", "STN")).toBeUndefined();
    expect(transportTo("AMS", "EIN")).toBeUndefined();
    expect(transportTo("LON", "toString")).toBeUndefined();
    expect(travelOptions("PAR", ["BVA", "BVA", "ZZZ", "ORY", "CRL"]).map(transportId))
      .toEqual(["chegar-BVA", "chegar-ORY"]);
  });

  it("covers every island airport and the less frequent arrivals on the calendar", () => {
    for (const code of ["PDL", "TER", "HOR", "PIX", "SJZ", "SMA", "GRW", "FLW", "CVU", "FNC", "PXO",
      "BEG", "BOD", "BVC", "BOS"]) {
      expect(transportTo(code, code)?.url, code).toMatch(/^https:\/\//);
    }
    expect(transportTo("SAO", "VCP")?.tip).toContain("Campinas");
    expect(transportTo("SAO", "CGH")?.tip).toContain("Congonhas");
    expect(transportTo("IST", "SAW")?.tip).toContain("M4");
    expect(transportTo("BKK", "DMK")?.tip).toContain("Mo Chit");
    expect(transportTo("YTO", "YTZ")?.tip).toContain("Union Station");
    expect(transportTo("LON", "LCY")?.tip).toContain("DLR");
    expect(transportTo("NYC", "LGA")?.tip).toContain("Q70");
  });

  it("includes an actual arrival missing from the route catalogue", () => {
    const route = data.routes.routes.find((r) => r.key === "LIS-RIO")!;
    const codes = arrivals({ ...route, airports: ["GIG"], calendar: [
      { ...route.calendar[0], arrival_airport: "SDU" },
      { ...route.calendar[1], arrival_airport: null },
    ] });
    expect(travelOptions(route.destination, codes).map((t) => t.code)).toEqual(["GIG", "SDU"]);
    expect(arrivals({ ...route, cheapest: null, calendar: [] })).toEqual([]);
  });

  it("links the hero to a single local note, even in a legacy calendar without airport fields", () => {
    const route = data.routes.routes.find((r) => r.key === "LIS-PAR")!;
    const destination = data.destinations.destinations.find((d) => d.code === "PAR")!;
    for (const path of [route.path, destination.path]) {
      const doc = page(path);
      expect(doc.querySelectorAll('#chegar-BVA')).toHaveLength(1);
      expect(text(doc.querySelector("#chegar-BVA")!)).toContain("Saint-Denis");
      const source = doc.querySelector("#chegar-BVA a")!;
      expect(source.getAttribute("href")).toBe(transportTo("PAR", "BVA")?.url);
      expect(source.getAttribute("rel")).toContain("noopener");
      expect(doc.querySelector('[data-arrival="BVA"] a')?.getAttribute("href")).toBe("#chegar-BVA");
    }
    const routePage = page(route.path);
    expect(routePage.querySelectorAll("[data-transport]")).toHaveLength(1);
    expect(routePage.querySelector("[data-transfer-ref]")).toBeNull();
  });
});
