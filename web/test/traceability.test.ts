// Never fabricate prices (D2), on the Astro site: every price string on every built page (text
// and attribute values, e.g. <title> and og:description) must sit in or under an element that
// references what it comes from, and equal one of that reference's amounts in the contract:
// - data-obs="<id>": the price of that stored observation (offers, expiry rechecks, low prices,
//   calendar days, other sources' prices of the same trip, D47);
// - data-deal="<id>": the promotion's offer price, its typical low, or its expiry recheck price;
// - data-route="<KEY>": a month's typical low or average on that route, or its cheapest offer.
// The nearest element carrying any of these attributes decides. Mirrors tests/test_traceability.py.
import { parse } from "node-html-parser";
import { describe, expect, inject, it } from "vitest";
import type { Promotion } from "../src/lib/contract";
import { originHighlights, otherPromotions } from "../src/lib/highlights";
import { priceInsight } from "../src/lib/price-insight";
import { expiredByRoute, expiryParts, pagePromotions } from "../src/lib/promotion";
import { routeLowPrices } from "../src/lib/routes";
import { spotlight } from "../src/lib/spotlight";
import { FIXTURES_DIR, loadSiteData } from "../src/lib/site-data";
import { builtPages, page, pageSource } from "./html";
import { traceableAmounts, untraceable } from "./trace";

describe("traceability of prices", () => {
  const data = loadSiteData(FIXTURES_DIR);
  const amounts = traceableAmounts(data);

  it("traces a rise to the last quote and a second amount to the historical typical low", () => {
    const expired = data.promotions.promotions.find((p) => p.id === 403)!;
    const source = pageSource(expired.path, inject("configuredDistDir"));
    const notice = parse(source).querySelector("[data-expired]")!;
    expect(notice.text).toContain("preço habitual (58,50 €)");
    expect(notice.querySelectorAll("[data-obs]").map((el) => [el.getAttribute("data-obs"), el.text]))
      .toEqual([["45572", "38,98 €"]]);
    expect(untraceable(source, amounts).problems).toEqual([]);
  });

  it("never attributes a coincidental second amount or a suffix of a different price to an observation", () => {
    const latest = { obs: 1234, price: 64 };
    const reason = "o preço subiu para 64 € e já não é promoção face ao preço habitual (64 €)";
    expect(expiryParts({ latest, reason })).toEqual([
      { text: "o preço subiu para " }, { text: "64 €", obs: 1234 },
      { text: " e já não é promoção face ao preço habitual (64 €)" },
    ]);
    const different = reason.replace("para 64", "para 164");
    expect(expiryParts({ latest, reason: different })).toEqual([{ text: different }]);
  });

  it("every price on every built page traces to the contract", () => {
    const checked = new Map<string, number>();
    const problems: string[] = [];
    for (const path of builtPages()) {
      const result = untraceable(page(path), amounts);
      checked.set(path, result.checked);
      problems.push(...result.problems.map((p) => `${path}: ${p}`));
    }
    expect(problems).toEqual([]);
    // The checker saw the prices it guards: one per card on the home page; on a live promotion 11
    // (title, OpenGraph and Twitter title and descriptions, the one-line summary (D46), price,
    // typical low, the JSON-LD offer price and description), one per other source (D47) and the
    // verdict's typical low on data-route when its month can judge (D58); on an expired one its
    // old price, its typical low and the recheck's price when the reason names it.
    const pages = pagePromotions(data);
    const det = data.meta.detector;
    const verdicts = (p: Promotion) => {
      const route = data.routes.routes.find((r) => r.key === p.route)!;
      return priceInsight(p.latest?.price ?? p.offer.price, route, p.offer.departure, det) ? 1 : 0;
    };
    // The home page (D60): the live cards and one card per route among the expired ones, capped;
    // /promos/: every card once. D67: the home page also shows every origin's rows (its low
    // prices, else its cheapest routes), one price each.
    const homeCards = pages.filter((p) => p.live).length
      + Math.min(data.meta.home_expired_max ?? Infinity, expiredByRoute(data).length);
    const homeRows = originHighlights(data).reduce((n, h) => n + h.lows.length + h.cheapest.length, 0)
      + spotlight(data).reduce((n, item) => n + (item.drop ? 2 : 1), 0);
    expect(homeRows).toBeGreaterThan(data.origins.origins.length);     // both kinds of row are there
    // D67, under a promotion: one card per other live promotion; while it is live, the route's
    // other low prices too (price and typical low each).
    const under = (p: Promotion) => {
      const route = data.routes.routes.find((r) => r.key === p.route)!;
      const promoted = new Set(data.promotions.promotions.filter((x) => x.live && x.route === p.route).map((x) => x.offer.obs));
      return otherPromotions(data, p).length + (p.live ? 2 * routeLowPrices(data, route, promoted).length : 0);
    };
    expect(pages.filter((p) => p.live).map(under)).toEqual([3, 7]);   // 412: a card and a low price; 408: a card and three low prices
    const expected = homeCards + homeRows + pages.length + pages.reduce((n, p) => n + under(p) + (p.live
      ? 11 + (p.also_seen?.length ?? 0) + verdicts(p)
      : 2 + (p.expired?.reason?.includes("€") ? 1 : 0)), 0);
    expect(pages.filter((p) => p.live).map(verdicts)).toEqual([1, 1]);   // both live fixtures judged
    expect(checked.get("/")).toBe(homeCards + homeRows);
    expect(checked.get("/promos/")).toBe(pages.length);
    const promos = ["/", ...[...checked.keys()].filter((p) => p.startsWith("/promos/"))];
    expect(promos.reduce((n, p) => n + checked.get(p)!, 0)).toBe(expected);
    expect(expected).toBeGreaterThan(100);              // the fixtures' 29 promotion pages (#52)
    // Route pages: at least every calendar day, typical low and low price (two prices each).
    const routes = data.routes.routes;
    const lows = Object.values(data.lowPrices).reduce((n, f) => n + f.rows.length, 0);
    const minimum = routes.reduce((n, r) => n + r.calendar.length
      + r.months.filter((m) => m.typical_low != null).length * 2, 0) + lows;
    const onRoutePages = routes.reduce((n, r) => n + checked.get(r.path)!, 0);
    expect(onRoutePages).toBeGreaterThanOrEqual(minimum);
    // Origin pages show every route's cheapest price.
    const onOriginPages = data.origins.origins.reduce((n, o) => n + checked.get(o.path)!, 0);
    // D67: and one card per live promotion that leaves from the origin.
    expect(onOriginPages).toBe(routes.filter((r) => r.cheapest && r.status === "active").length
      + pages.filter((p) => p.live).length);
    // The explorer shows Lisboa's destinations (Madeira only): price and typical low each (D31).
    expect(checked.get("/explorar/")).toBe(2);
  });

  it("the checker rejects a price without a reference, with a wrong one, or an unknown id", () => {
    const bad = `<html><body>
      <p>Desde 86 €</p>
      <p data-obs="37258">Desde 87 €</p>
      <p data-deal="999">Desde 86 €</p>
      <p data-deal="397"><span>Habitual: 111,50&nbsp;€</span></p>
      <p>Por <b>99<span>&nbsp;€</span></b></p>
      <p data-obs="71428">Voo 5<br>8 €</p>
    </body></html>`;
    const { checked, problems } = untraceable(bad, amounts);
    expect(checked).toBe(6);
    expect(problems).toHaveLength(5);          // 71428 is 58 €: a line break is not nothing
  });

  it("checks JSON-LD prices too: a number, an amount of the block's own reference", () => {
    const ld = (attrs: string, offer: object) =>
      `<script type="application/ld+json" ${attrs}>${JSON.stringify({ "@type": "Trip", offers: { "@type": "Offer", ...offer } })}</script>`;
    const html = `<html><head>
      ${ld('data-obs="71428"', { price: 58 })}
      ${ld("", { price: 58 })}
      ${ld('data-obs="71428"', { price: 59 })}
      ${ld('data-obs="71428"', { price: "58" })}
      ${ld('data-obs="999999"', { price: 58 })}
      ${ld('data-obs="71428"', { description: "Por 59 € ida e volta" })}
    </head><body></body></html>`;
    const { checked, problems } = untraceable(html, amounts);
    expect(checked).toBe(6);
    expect(problems).toHaveLength(5);
    expect(problems.join("\n")).toContain("no data-obs/data-deal/data-route on its <script>");
  });
});
