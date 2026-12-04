// "Onde ficar" (D73): the hotel partner's link per destination. The rule on made-up data, the
// fixture build (no destination programme configured: nothing anywhere) and the configured
// build (test/build-site.ts: a fake hotel programme with a link for Milan and for Paris): on
// the hub and on live promotion pages only, with the affiliate disclosure, never a price.
import { describe, expect, inject, it } from "vitest";
import { parse } from "node-html-parser";
import { stayLink } from "../src/lib/affiliates";
import type { SiteData } from "../src/lib/contract";
import { FIXTURES_DIR, loadSiteData } from "../src/lib/site-data";
import { FAKE_HOTEL_LINKS, FAKE_HOTELS_BRAND } from "./build-site";
import { builtPages, builtPagesIn, page, pageSource, text } from "./html";

const data = loadSiteData(FIXTURES_DIR);
const DISCLOSURE = data.labels.disclosure.affiliate!;
const configuredDist = inject("configuredDistDir");
const configured = (path: string) => parse(pageSource(path, configuredDist), { comment: false });

function withHotels(over: Partial<SiteData["affiliates"]>): Pick<SiteData, "affiliates" | "labels"> {
  return {
    labels: data.labels,
    affiliates: {
      ...data.affiliates,
      programmes: { ...data.affiliates.programmes, hotels: { brand: "Estadias" } },
      destinations: [{ destination: "FNC", programme: "hotels", url: "https://example.com/parceiro/destino-madeira" }],
      ...over,
    },
  };
}

describe("stayLink (D73)", () => {
  const madeira = { code: "FNC", city: "Madeira", article: "a" as const };

  it("names the city with its article and the brand, on the contract's link", () => {
    expect(stayLink(withHotels({}), madeira)).toEqual({
      title: "Onde ficar",
      text: "Procura alojamento na Madeira para as tuas datas na Estadias. Os preços e a reserva são do site parceiro: "
        + "confirma o valor final e as condições de cancelamento antes de pagar.",
      href: "https://example.com/parceiro/destino-madeira", rel: "sponsored nofollow noopener",
      cta: "Ver hotéis na Madeira na Estadias", disclosure: DISCLOSURE,
    });
    expect(stayLink(withHotels({}), { code: "FNC", city: "Paris", article: null })!.cta).toBe("Ver hotéis em Paris na Estadias");
  });

  it("is nothing without a programme, without a link for the city, or in an older export", () => {
    expect(stayLink(withHotels({}), { code: "PAR", city: "Paris", article: null })).toBeNull();
    expect(stayLink(withHotels({ programmes: { ...data.affiliates.programmes, hotels: null } }), madeira)).toBeNull();
    expect(stayLink(withHotels({ destinations: undefined }), madeira)).toBeNull();
    expect(stayLink({ labels: data.labels, affiliates: data.affiliates }, madeira)).toBeNull();   // the fixtures
  });

  it("is never shown without the affiliate disclosure", () => {
    const labels = { ...data.labels, disclosure: { ...data.labels.disclosure, affiliate: undefined } };
    expect(() => stayLink({ ...withHotels({}), labels } as never, madeira)).toThrow(/disclosure\.affiliate/);
  });
});

describe("with no hotel programme (the fixtures)", () => {
  it("no page shows a hotel link", () => {
    for (const path of builtPages()) expect(page(path).querySelector("[data-stay]"), path).toBeNull();
  });
});

describe("with a hotel programme (the configured build)", () => {
  it("the hub of a city with a link shows it, with the brand and the affiliate disclosure", () => {
    const stay = configured("/destinos/milao/").querySelector('main [data-stay="MIL"]')!;
    const link = stay.querySelector("a")!;
    expect(link.getAttribute("href")).toBe(FAKE_HOTEL_LINKS.MIL);
    expect(link.getAttribute("rel")).toBe("sponsored nofollow noopener");
    expect(text(link)).toBe(`Ver hotéis em Milão na ${FAKE_HOTELS_BRAND} →`);
    expect(text(stay)).toContain("Onde ficar");
    expect(text(stay)).toContain(DISCLOSURE);
    expect(text(stay)).not.toMatch(/€|EUR/);
    expect(stay.querySelectorAll("[data-obs], [data-deal], [data-route]")).toHaveLength(0);
  });

  it("a hub without a link shows nothing", () => {
    expect(configured("/destinos/barcelona/").querySelector("[data-stay]")).toBeNull();
  });

  it("a live promotion page shows its city's link; an expired one never does", () => {
    const live = configured("/promos/412-porto-milao/").querySelector("main [data-stay]")!;
    expect(live.getAttribute("data-stay")).toBe("MIL");
    expect(live.querySelector("a")!.getAttribute("href")).toBe(FAKE_HOTEL_LINKS.MIL);
    expect(configured("/promos/405-porto-paris/").querySelector('main [data-stay="PAR"]')).not.toBeNull();
    const expired = configured("/promos/397-lisboa-paris/");            // Paris has a link, the page is expired
    expect(expired.querySelector("[data-stay]")).toBeNull();
    expect(expired.querySelector('main a[rel~="sponsored"]')).toBeNull();
  });

  it("only hubs and promotion pages carry it", () => {
    for (const path of builtPagesIn(configuredDist)) {
      const has = configured(path).querySelector("[data-stay]") !== null;
      if (has) expect(/^\/(destinos|promos)\/[^/]+\/$/.test(path), path).toBe(true);
    }
  });
});
