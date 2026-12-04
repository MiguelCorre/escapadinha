// What the pages show next to their promotions (D67), all derived from the contract: the low
// prices each origin leads with on the home page, the live promotions a promotion page offers
// besides its own, and a destination's cheapest price found now across every origin. Every price
// keeps the observation it traces to (D2). Pure: no Astro, so vitest and tsc check it.
import type { Destination, LowPriceRow, Offer, Origin, Promotion, Route, SiteData } from "./contract";
import { demandFor, placesFor } from "./explorer-data";
import { NO_FILTERS, explore } from "./explorer";
import { lowPriceView, type LowPriceView } from "./low-prices";
import { pagePromotions } from "./promotion";
import { byPriceThenDemand } from "./routes";

/** The home page shows at most this many low prices per origin: a layout choice, not data. */
export const HOME_LOWS_PER_ORIGIN = 3;
/** The live promotions a promotion page lists besides its own. */
export const OTHER_PROMOTIONS = 3;

export interface OriginHighlight {
  origin: Origin;
  /** Its destinations with the biggest discounts now, each at its cheapest low price. */
  lows: LowPriceView[];
  /** Only when it has no low price: its routes with the cheapest price found now (routes.json
   * `cheapest`, the origin page's own numbers and order), so the card still says where to go. */
  cheapest: Route[];
  /** It has low prices, all of them on routes with a live promotion (the cards above). */
  allPromoted: boolean;
}

const discount = (r: LowPriceRow) => (r[10] - r[2]) / r[10];

/** Every origin with the low prices the home page leads with (D67): one row per destination,
 * its cheapest (explorer.explore, the explorer's own rule), the biggest discounts against the
 * month's typical low first, then the cheaper. A route with a live promotion is left out: its
 * card is right above. An origin without low prices keeps its place, with its cheapest routes. */
export function originHighlights(data: SiteData, limit = HOME_LOWS_PER_ORIGIN): OriginHighlight[] {
  const promoted = new Set(data.promotions.promotions.filter((p) => p.live).map((p) => p.route));
  return data.origins.origins.map((origin) => {
    const all = data.lowPrices[origin.iata]?.rows ?? [];
    const rows = all.filter((r) => !promoted.has(`${origin.iata}-${r[1]}`));
    const picked = explore(rows, NO_FILTERS, [], demandFor(data, origin.iata))
      .sort((a, b) => discount(b.row) - discount(a.row) || a.row[2] - b.row[2] || a.row[0] - b.row[0])
      .slice(0, limit);
    const places = placesFor(data, origin.iata, picked.map((p) => p.row));
    const cheapest = picked.length > 0 ? [] : data.routes.routes
      .filter((r) => r.origin === origin.iata && r.status === "active" && r.cheapest)
      .sort((a, b) => byPriceThenDemand(a, b) || a.city.localeCompare(b.city, "pt"))
      .slice(0, limit);
    return { origin, lows: picked.map((item) => lowPriceView(item, places)), cheapest,
      allPromoted: all.length > 0 && rows.length === 0 };
  });
}

/** The other live promotions a promotion page offers (D67): the same origin's first, then the
 * same destination's, then the rest, each group newest first; never the page's own route. */
export function otherPromotions(data: SiteData, current: Promotion, limit = OTHER_PROMOTIONS): Promotion[] {
  const [origin, destination] = current.route.split("-");
  const rank = (p: Promotion) => (p.route.startsWith(`${origin}-`) ? 0 : p.route.endsWith(`-${destination}`) ? 1 : 2);
  return pagePromotions(data)
    .filter((p) => p.live && p.route !== current.route)
    .sort((a, b) => rank(a) - rank(b) || b.detected_at.localeCompare(a.detected_at) || b.id - a.id)
    .slice(0, limit);
}

/** A destination's cheapest price found now among its active routes (routes.json `cheapest`),
 * with the route it is on; null when no route has one. Ties: the contract's route order. */
export function cheapestTo(data: SiteData, destination: Destination): { route: Route; offer: Offer } | null {
  const keys = new Set(destination.routes);
  let best: { route: Route; offer: Offer } | null = null;
  for (const route of data.routes.routes) {
    if (!keys.has(route.key) || route.status !== "active" || !route.cheapest) continue;
    if (!best || route.cheapest.price < best.offer.price) best = { route, offer: route.cheapest };
  }
  return best;
}
