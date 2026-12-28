// One view of a low price (D24), shared by every list that shows them: the route pages
// (LowPriceList.astro), the explorer and the ponte pages (ExplorerResults.astro) and the explorer's
// island, so a row reads the same everywhere, with and without JavaScript. Pure and browser-safe.
// Rows are low-prices/<ORIGIN>.json rows as the contract gives them; the price keeps `data-obs`
// and the typical low `data-route` (D2). The booking button follows src/lib/cta.ts; a row without
// a stored partner link (per-run link budget, D24) says the link is coming instead. A row that
// is an airline's own offer (D70, `link_kind` airline) links to the airline's page and carries
// the direct disclosure itself, since the list's own note speaks of the partner's links.
import type { DepartureTimes, LowPriceRow } from "./contract";
import { airlineLink, bookingLink, NO_LINK_NOTE, type BookingLink } from "./cta";
import { daysBetween } from "./dates";
import {
  baggageText, count, discountParts, eur, eurParts, flightTimes, foundAt, foundBy, lisbonTimestamp, monthName, nights,
  shortDate, stopsText, type EurParts,
} from "./format";
import { tripDatesHtml } from "./trip-dates";

/** What a row needs besides itself: names of its destination, arrival airport and airline. */
export interface Places {
  origin: string;
  cities: Record<string, string>;
  airports: Record<string, { name: string; remote: boolean }>;
  airlines: Record<string, string>;
  /** Destination code -> its route page, the contract's `path` (D30); no link without one. */
  paths?: Record<string, string>;
  /** labels.json `disclosure.direct`: printed on an airline's own row (D70). Without it such a
   * row has no button: an airline link never shows without its disclosure. */
  direct?: string | null;
  /** Destination code -> its small photo (D79, photos.smallPhotos); none: the placeholder. */
  photos?: Record<string, string>;
  /** Flight times only for exact observation matches with the calendar, never by date alone. */
  times?: Record<number, DepartureTimes>;
}

/** A row and how many other matching dates its destination has (the explorer's "+N datas"). */
export interface LowPriceItem {
  row: LowPriceRow;
  more: number;
}

export interface LowPriceView {
  obs: number;
  route: string;              // "LIS-PAR" (data-route of the typical low)
  headline: string;           // "Paris (Beauvais)": a remote arrival airport in the headline
  path: string | null;        // the route page
  photo: string | null;       // the destination's small photo
  price: EurParts;
  discount: string | null;    // "−32%" below the typical low
  typicalLow: string;         // the departure month's typical low
  month: string;              // "novembro"
  departure: string;
  dates: string;              // "sáb, 14 nov → ter, 17 nov"
  nights: string;             // "3 noites"
  times?: string | null;
  airline: string | null;     // "Ryanair"
  stops: string | null;       // "voos diretos", "1 escala"; null when unknown
  baggage: string | null;     // "sem mala de porão"; null when unknown (no line, D43)
  airport: string | null;     // "Beauvais (BVA)"
  remote: boolean;
  foundOn: string | null;     // the traveller's found time (found_at, D59) or day (found_date)
  foundAtUtc: string | null;  // the exact instant behind it (data-found-at for "há x h"), when known
  fetchedAt: string;          // our first sight, Lisbon time (fetched_at)
  more: number;
  link: BookingLink | null;   // null: no stored partner link yet
  /** The row is the airline's own offer (D70): its found time is the airline's own update. */
  own: boolean;
  /** The direct disclosure next to an airline's own button (D70); null on a partner row. */
  direct: string | null;
}

export function lowPriceView({ row, more }: LowPriceItem, places: Places): LowPriceView {
  const [obs, dest, price, dep, ret, found, fetched, airline, stops, airport, typical, link, baggage,
    foundAtUtc, linkKind] = row;
  const city = places.cities[dest] ?? dest;
  const seller = airline ? places.airlines[airline] ?? airline : null;
  const direct = linkKind === "airline" ? places.direct ?? null : null;
  const button = linkKind === "airline" ? (direct ? airlineLink(link, seller) : null) : bookingLink(link);
  const known = airport ? places.airports[airport] : undefined;
  const remote = known?.remote ?? false;
  return {
    obs, route: `${places.origin}-${dest}`, departure: dep,
    headline: remote ? `${city} (${known!.name})` : city,
    path: places.paths?.[dest] ?? null,
    photo: places.photos?.[dest] ?? null,
    price: eurParts(price),
    discount: typical > price ? discountParts(1 - price / typical).text : null,
    typicalLow: eur(typical), month: monthName(dep),
    dates: `${shortDate(dep)} → ${shortDate(ret)}`, nights: nights(daysBetween(dep, ret)),
    ...(places.times?.[obs] && { times: flightTimes(places.times[obs]) }),
    airline: seller,
    stops: stopsText(stops),
    baggage: baggageText(baggage, linkKind === "airline"),
    airport: airport ? (known ? `${known.name} (${airport})` : airport) : null,
    remote,
    foundOn: foundAt(foundAtUtc, found),
    foundAtUtc: foundAtUtc ?? null,
    fetchedAt: lisbonTimestamp(fetched),
    more,
    link: button,
    own: linkKind === "airline",
    direct: button ? direct : null,
  };
}

const ESC: Record<string, string> = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };

export function esc(value: string | number): string {
  return String(value).replace(/[&<>"']/g, (c) => ESC[c]);
}

/** One <li>. `headline`: the destination as an <h3> with its photo (lists of many
 * destinations); a route page already names it, so there the dates lead. The list's [data-cta]
 * block carries the site disclosure and CTA_NOTE once. */
export function lowPriceHtml(v: LowPriceView, { headline }: { headline: boolean }): string {
  const muted = (html: string) => `<p>${html}</p>`;
  const title = v.path
    ? `<a class="plain-link" href="${esc(v.path)}">${esc(v.headline)}</a>`
    : esc(v.headline);
  const carrier = [v.airline, v.stops, v.baggage].filter(Boolean).join(" · ");
  const foundAttr = v.foundAtUtc ? ` data-found-at="${esc(v.foundAtUtc)}"` : "";
  // An airline's own offer was not found by a traveller: the time is the airline's own update.
  const by = esc(foundBy(v.own, v.airline));
  const found = v.foundOn
    ? `${by} <span class="num text-ink"${foundAttr}>${esc(v.foundOn)}</span> · `
    : "";
  const thumb = `<span class="thumb block" data-photo>${v.photo
    ? `<img src="${esc(v.photo)}" alt="" width="192" height="192" loading="lazy" decoding="async">` : ""}</span>`;
  const dates = `<p class="fare-dates num ${headline ? "text-small" : "font-semibold"}">${tripDatesHtml(v.dates, v.nights)}</p>`;
  return [
    `<li data-obs="${esc(v.obs)}" data-route="${esc(v.route)}" class="fare-card card card-hover flex min-w-0 flex-col gap-sm p-md">`,
    `<div class="fare-head${headline ? " fare-city" : ""}">`,
    headline ? thumb : "",
    headline ? `<h3 class="font-display text-title">${title}</h3>` : "",
    dates,
    `<div class="fare-amount text-right">`,
    `<p data-obs="${esc(v.obs)}" class="num text-price text-ink">${esc(v.price.amount)}<span class="price-sign">\u00a0${v.price.currency}</span></p>`,
    v.discount ? `<p class="mt-2xs"><span class="tag tag-success num">${esc(v.discount)}</span></p>` : "",
    `</div>`,
    `</div>`,
    `<div class="text-small text-muted">`,
    carrier ? muted(esc(carrier)) : "",
    v.times ? muted(esc(v.times)) : "",
    v.airport ? muted(`Chegada: ${esc(v.airport)}${v.remote ? ' <span class="tag tag-warning">longe do centro</span>' : ""}`) : "",
    muted(`Ida e volta, por pessoa. Mínimo habitual em ${esc(v.month)}: <span data-route="${esc(v.route)}" class="num">${esc(v.typicalLow)}</span>`),
    muted(`${found}visto por nós a <span class="num">${esc(v.fetchedAt)}</span>`),
    v.more ? muted(`Mais ${esc(count(v.more, "data", "datas"))} com preço baixo`) : "",
    `</div>`,
    `<div class="mt-auto">`,
    v.link
      ? `<a class="btn w-full" data-book-before="${esc(v.departure)}" href="${esc(v.link.href)}" rel="${v.link.rel}" target="_blank">${v.link.text} →</a>`
      : `<p data-no-link class="text-small text-muted">${NO_LINK_NOTE}</p>`,
    v.direct ? `<p data-direct class="mt-xs text-caption text-muted">${esc(v.direct)}</p>` : "",
    `</div>`,
    `</li>`,
  ].join("");
}

/** The <li> items of a list of low prices (the page wraps them in its <ul>). */
export function lowPricesHtml(items: LowPriceItem[], places: Places, options: { headline: boolean }): string {
  return items.map((item) => lowPriceHtml(lowPriceView(item, places), options)).join("");
}
