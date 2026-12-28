// What a promotion card or page shows, derived from the contract the way presentation.py builds a
// DealView for the slides: the remote arrival airport in the headline, pt-PT formats, found date
// (traveller) kept apart from our check (D10, D11).
import type { Offer, Promotion, SiteData } from "./contract";
import {
  airportInfo, baggageText, dateRange, discountParts, eur, eurParts, foundAt, foundBy, lisbonTimestamp, monthName, nights, numericDate,
  eurPlain, shortDate, type DiscountParts, type EurParts,
} from "./format";

export interface Place {
  originName: string;
  city: string;
  arrivalCode: string | null;
  arrivalName: string | null;   // "Beauvais"; null when the code is unknown or absent
  remote: boolean;
  /** "Lisboa → Paris (Beauvais)" for a remote airport, else "Lisboa → Paris". */
  headline: string;
}

/** An arrival airport's name (D66): the labels' when they have one, else the city's when the
 * airport is the only one `airports` lists (the route's or the destination's): "Praga (PRG)",
 * never a bare code there. Python's twin: `i18n_pt.airport_label(…, sole_of=)`. */
export function arrivalAirport(data: SiteData, code: string, airports: readonly string[],
  city: string): { name: string; remote: boolean } | undefined {
  return airportInfo(data.labels.airports, code, { airports, city });
}

export function place(data: SiteData, offer: Offer): Place {
  const [origin, destination] = offer.route.split("-");
  const originName = data.origins.origins.find((o) => o.iata === origin)?.name ?? origin;
  const route = data.routes.routes.find((r) => r.key === offer.route);
  const city = route?.city
    ?? data.destinations.destinations.find((d) => d.code === destination)?.city
    ?? destination;
  const code = offer.arrival_airport;
  const airport = code ? arrivalAirport(data, code, route?.airports ?? [], city) : undefined;
  const remote = airport?.remote ?? false;
  return {
    originName, city, arrivalCode: code, arrivalName: airport?.name ?? null, remote,
    headline: `${originName} → ${city}${remote ? ` (${airport!.name})` : ""}`,
  };
}

/** "Beauvais (BVA)"; the bare code when we have no name for it. */
export function airportLabel(p: Place): string | null {
  if (!p.arrivalCode) return null;
  return p.arrivalName ? `${p.arrivalName} (${p.arrivalCode})` : p.arrivalCode;
}

function leg(n: number | null): string | null {
  if (n == null) return null;
  return n === 0 ? "direto" : n === 1 ? "1 escala" : `${n} escalas`;
}

/** "Diretos, ida e volta" / "Ida direto, regresso 1 escala"; null when unknown. */
export function stops(offer: Offer): string | null {
  const out = leg(offer.transfers);
  const back = leg(offer.return_transfers);
  if (!out || !back) return null;
  if (offer.transfers === 0 && offer.return_transfers === 0) return "Diretos, ida e volta";
  return `Ida ${out}, regresso ${back}`;
}

export interface PromotionView extends Place {
  id: number;
  obs: number;
  path: string;
  live: boolean;
  price: EurParts;            // {amount: "86", currency: "€", text: "86 €"}
  priceEur: number;           // the same amount as a number: the one price the page, its verdict
                              // and its Offer (JSON-LD) all show, on `obs`
  /** {sign: "−", value: "44%", text: "−44%"}; median rule only (no "% below" claim without a
   * typical low). */
  discount: DiscountParts | null;
  typicalLow: string | null;  // "153,50 €"
  month: string;              // "dezembro" (departure month the typical low is about)
  dates: string;              // "qua, 9 dez → sex, 11 dez"
  datesProse: string;         // "9 a 11 de dezembro"
  nights: string;             // "2 noites"
  airline: string | null;
  airlineCode: string | null; // of the fare shown, as its baggage: a recheck can name it first
  stops: string | null;
  baggage: string | null;     // "sem mala de porão"; null when unknown (no line, D43)
  foundOn: string | null;     // "12/10/2026 às 13:05" (D59) or "12/10/2026": when a traveller found the price
  foundAtUtc: string | null;  // the exact instant behind it (data-found-at for "há x h"), when known
  foundBy: string;            // "Encontrado por um viajante a", or the airline's own update (D70)
  checkedAt: string;          // ours: last recheck, else first fetch, Lisbon time ("verificado a")
  expiredReason: { text: string; obs?: number }[] | null;
  /** The one-line summary deals sites lead with (D46): "Voos diretos por 69 € ida e volta, com a
   * Ryanair, sem mala de porão." The price sits between `before` and `after`, so the page can put
   * it on its data-obs. `after` ends with the full stop. */
  summary: { before: string; after: string };
  routesLine: string;         // "Lisboa – Madeira (FNC) – Lisboa"
  publishedOn: string | null; // when it went live on the site (approved_at, Lisbon time)
}

/** "Voos diretos" when nonstop both ways, "Voos" otherwise (unknown stops included). */
function flightsWord(offer: Offer): string {
  return offer.transfers === 0 && offer.return_transfers === 0 ? "Voos diretos" : "Voos";
}

export function summaryParts(offer: Offer, airline: string | null, baggage: string | null): { before: string; after: string } {
  const extras = [airline && `com a ${airline}`, baggage].filter(Boolean).join(", ");
  return { before: `${flightsWord(offer)} por`, after: `ida e volta${extras ? `, ${extras}` : ""}.` };
}

export function routesLine(p: Place): string {
  const there = `${p.city}${p.arrivalCode ? ` (${p.arrivalCode})` : ""}`;
  return `${p.originName} – ${there} – ${p.originName}`;
}

/** The items that are pages (D53): ungrouped ones and the lead of every promotion. */
export function pagePromotions(data: SiteData): Promotion[] {
  return data.promotions.promotions.filter((p) => !p.promotion || p.promotion.lead);
}

/** A route's expired promotions (D60): the most recent one and how many there are, among the
 * page promotions of the export's window (`meta.expired_promotions_days`). */
export interface RouteRecord {
  route: string;
  latest: Promotion;
  count: number;
}

/** Expired page promotions grouped by route, the most recently detected first within a route
 * and across routes (D60): the home page shows the first `meta.home_expired_max` records, one
 * card each with "+ N promoções nesta rota"; /promos/ lists every group in full. */
export function expiredByRoute(data: SiteData): RouteRecord[] {
  const byRoute = new Map<string, Promotion[]>();
  for (const p of pagePromotions(data).filter((p) => !p.live)) {
    byRoute.set(p.route, [...(byRoute.get(p.route) ?? []), p]);
  }
  const newest = (a: Promotion, b: Promotion) => b.detected_at.localeCompare(a.detected_at) || b.id - a.id;
  return [...byRoute].map(([route, items]) => {
    const sorted = [...items].sort(newest);
    return { route, latest: sorted[0], count: sorted.length };
  }).sort((a, b) => newest(a.latest, b.latest));
}

/** D66: a route's most recent expired promotions shown as cards on its route page and in its
 * /promos/ group; the older ones are one line each in a <details> (ExpiredPromotions.astro). */
export const EXPIRED_CARDS_PER_ROUTE = 3;

/** The expired page promotions of one route, newest first (D60, /promos/). */
export function expiredOnRoute(data: SiteData, route: string): Promotion[] {
  return pagePromotions(data).filter((p) => !p.live && p.route === route)
    .sort((a, b) => b.detected_at.localeCompare(a.detected_at) || b.id - a.id);
}

/** The live dates of a promotion page, cheapest first, the lead among them (D53); an ungrouped
 * item is its own only date. Each is an item of the contract with its own offer and `obs`. */
export function promotionDates(data: SiteData, lead: Promotion): Promotion[] {
  if (!lead.promotion) return [lead];
  const byId = new Map(data.promotions.promotions.map((p) => [p.id, p]));
  return lead.promotion.dates.map((id) => byId.get(id)).filter((p): p is Promotion => p !== undefined);
}

/** Only the checked fare belongs to the last observation. A typical low that
 * follows it is the deal's historical reference, even if both amounts coincide. */
export function expiryParts(expired: Promotion["expired"]): PromotionView["expiredReason"] {
  if (!expired?.reason) return null;
  const { reason, latest } = expired;
  const match = /\d+(?:,\d{1,2})?[  ]?€/.exec(reason);
  if (!latest || !match || match[0].replace(" ", " ") !== eurPlain(latest.price)) return [{ text: reason }];
  return [
    { text: reason.slice(0, match.index) },
    { text: match[0], obs: latest.obs },
    { text: reason.slice(match.index + match[0].length) },
  ];
}

export function promotionView(data: SiteData, p: Promotion): PromotionView {
  // Keep the baggage and the time a price was found tied to that price.
  // D53 exports carried only the price and id, without this extra evidence.
  const o = p.live && p.latest && "departure" in p.latest ? p.latest : p.offer;
  const where = place(data, o);
  const airline = o.airline ? data.labels.airlines[o.airline] ?? o.airline : null;
  const baggage = baggageText(o.baggage, p.link_kind === "airline");
  // D53: a live promotion shows the price the last recheck saw, on that observation, and the
  // discount that price makes against the typical low; before any recheck, the offer's.
  const shown = p.live && p.latest ? p.latest : { obs: o.obs, price: o.price };
  const discount = p.rule !== "median" ? null
    : p.live && p.latest && p.typical_low != null ? discountParts(1 - shown.price / p.typical_low)
    : p.discount_pct != null ? discountParts(p.discount_pct) : null;
  return {
    ...where,
    id: p.id,
    obs: shown.obs,
    path: p.path,
    live: p.live,
    price: eurParts(shown.price),
    priceEur: shown.price,
    discount,
    typicalLow: p.typical_low != null ? eur(p.typical_low) : null,
    month: monthName(o.departure),
    dates: `${shortDate(o.departure)} → ${shortDate(o.return)}`,
    datesProse: dateRange(o.departure, o.return),
    nights: nights(o.nights),
    airline,
    airlineCode: o.airline,
    stops: stops(o),
    baggage,
    foundOn: foundAt(o.found_at, o.found_date),
    foundAtUtc: o.found_at ?? null,
    foundBy: foundBy(p.link_kind === "airline", p.seller ?? airline),
    checkedAt: lisbonTimestamp(p.checked_at),
    expiredReason: expiryParts(p.expired),
    summary: summaryParts({ ...o, price: shown.price }, airline, baggage),
    routesLine: routesLine(where),
    publishedOn: p.approved_at ? lisbonTimestamp(p.approved_at) : null,
  };
}
