// Build-time inputs of the explorer (D31): the per-origin JSON files the island loads lazily
// (/explorar/dados/<ORIGIN>.json: the contract's rows plus the names they need), and the small
// configuration the page embeds for the island. Nothing here ships to the browser.
import type { LowPriceRow, Ponte, SchoolHoliday, SiteData } from "./contract";
import { bookingLink } from "./cta";
import { lisbonDay } from "./dates";
import { dateRange, ponteTitle, schoolHolidayName, schoolHolidayTitle } from "./format";
import { NO_FILTERS, explore, type BreakWindow, type Demand, type ExploreResult, type PonteWindow } from "./explorer";
import type { Places } from "./low-prices";
import { smallPhotos } from "./photos";
import { arrivalAirport } from "./promotion";

/** /explorar/dados/<ORIGIN>.json */
export interface OriginFile {
  origin: string;
  generated_at: string;
  rows: LowPriceRow[];
  places: Places;
  /** Destination -> passengers per month (D45), for the explorer's ties. */
  demand: Demand;
}

/** The origin's routes' passengers per month by destination (routes.json `demand`, D45). */
export function demandFor(data: SiteData, iata: string): Demand {
  const out: Demand = {};
  for (const r of data.routes.routes) {
    if (r.origin === iata && r.demand) out[r.destination] = r.demand.pax_month;
  }
  return out;
}

export interface IslandConfig {
  defaultOrigin: string;
  origins: { iata: string; name: string; file: string }[];
  pontes: (PonteWindow & { slug: string })[];
  /** The upcoming school breaks (D61); absent in a page built before them. */
  ferias?: BreakWindow[];
}

export function dataFile(iata: string): string {
  return `/explorar/dados/${iata}.json`;
}

/** Names of the destinations, arrival airports and airlines that `rows` (default: all of the
 * origin's low prices) mention, the route pages (D30) the rows link to and the small photos. */
export function placesFor(data: SiteData, iata: string,
  rows: readonly LowPriceRow[] = data.lowPrices[iata]?.rows ?? []): Places {
  const cities: Record<string, string> = {};
  const airports: Places["airports"] = {};
  const airlines: Record<string, string> = {};
  const paths: Record<string, string> = {};
  for (const r of rows) {
    const route = data.routes.routes.find((x) => x.key === `${iata}-${r[1]}`);
    cities[r[1]] = route?.city ?? data.destinations.destinations.find((d) => d.code === r[1])?.city ?? r[1];
    if (route) paths[r[1]] = route.path;
    const label = r[9] ? arrivalAirport(data, r[9], route?.airports ?? [], cities[r[1]]) : undefined;
    if (r[9] && label) airports[r[9]] = label;
    const airline = r[7] ? data.labels.airlines[r[7]] : undefined;
    if (r[7] && airline) airlines[r[7]] = airline;
  }
  // D70: an airline's own row prints the direct disclosure; a build without the label fails
  // here, as a promotion's airline button does (cta.bookingCta).
  const direct = data.labels.disclosure.direct ?? null;
  if (!direct && rows.some((r) => r[14] === "airline")) {
    throw new Error("labels.json has no disclosure.direct for an airline's low-price row (D70)");
  }
  return { origin: iata, cities, airports, airlines, paths, direct, photos: smallPhotos(data, Object.keys(cities)) };
}

/** /explorar/dados/<ORIGIN>.json. Every row's link passes the booking-link rule here, at build
 * time (cta.ts: https only), so the island never meets a link the server would refuse. */
export function originFile(data: SiteData, iata: string): OriginFile {
  const file = data.lowPrices[iata];
  for (const row of file.rows) bookingLink(row[11]);
  return { origin: iata, generated_at: file.generated_at, rows: file.rows, places: placesFor(data, iata),
    demand: demandFor(data, iata) };
}

export function islandConfig(data: SiteData): IslandConfig {
  return {
    defaultOrigin: defaultOrigin(data),
    origins: data.origins.origins.map((o) => ({ iata: o.iata, name: o.name, file: dataFile(o.iata) })),
    pontes: upcomingPontes(data).map((p) => ({ slug: p.slug, holiday: p.holiday, window: p.window })),
    ferias: upcomingSchoolHolidays(data).map((b) => ({ slug: b.slug, window: b.window })),
  };
}

/** A school break whose travel window ended before the data's day (D61): its pages stay,
 * noindex, saying it has passed, like a ponte's. */
export function isPastBreak(b: SchoolHoliday, data: SiteData): boolean {
  return b.window.end < lisbonDay(data.meta.generated_at);
}

/** The school breaks the explorer offers: the reviewed calendar's, not past yet, by date. */
export function upcomingSchoolHolidays(data: SiteData): SchoolHoliday[] {
  return data.schoolHolidays.breaks.filter((b) => !isPastBreak(b, data));
}

/** A ponte whose travel window ended before the data's day (the Lisbon date of
 * meta.generated_at): its pages stay, noindex, saying it has passed (D31). */
export function isPastPonte(ponte: Ponte, data: SiteData): boolean {
  return ponte.window.end < lisbonDay(data.meta.generated_at);
}

/** What a ponte page lists for an origin (D31): its low prices whose departure and return fall
 * inside the ponte's window (explorer.fitsPonte, the filter's rule); none once it has passed.
 * The ponte page and the explorer's link list both read it (D66: no link to an empty page). */
export function ponteResults(data: SiteData, ponte: Ponte, iata: string): ExploreResult[] {
  const rows = isPastPonte(ponte, data) ? [] : data.lowPrices[iata]?.rows ?? [];
  return explore(rows, { ...NO_FILTERS, ponte: ponte.slug }, [ponte], demandFor(data, iata));
}

/** The same for a school break (D61): explorer.fitsWindow on the break's window. */
export function breakResults(data: SiteData, holiday: SchoolHoliday, iata: string): ExploreResult[] {
  const rows = isPastBreak(holiday, data) ? [] : data.lowPrices[iata]?.rows ?? [];
  return explore(rows, { ...NO_FILTERS, ferias: holiday.slug }, [], demandFor(data, iata), [holiday]);
}

/** A long weekend or a school break as a list shows it (the explorer, the home page, D67): its
 * name, the days off as one date range (D66) and every origin with its page, `priced` when that
 * page lists a price (ponteResults / breakResults: only then is it a link, D66). */
export interface WindowItem {
  kind: "ponte" | "ferias";
  slug: string;
  label: string;
  range: string;
  origins: { iata: string; name: string; path: string; priced: boolean; title: string }[];
}

/** The upcoming pontes as list items, by date. */
export function ponteItems(data: SiteData): WindowItem[] {
  const origins = new Map(data.origins.origins.map((o) => [o.iata, o]));
  return upcomingPontes(data).map((p) => ({
    kind: "ponte", slug: p.slug, label: p.name, range: dateRange(p.days_off.first, p.days_off.last),
    origins: p.origins.map((o) => {
      const origin = origins.get(o.iata) ?? { name: o.iata };
      return { iata: o.iata, name: origin.name, path: o.path, priced: ponteResults(data, p, o.iata).length > 0,
        title: ponteTitle(p.name, origin) };
    }),
  }));
}

/** The reviewed calendar's upcoming school breaks as list items (D61), each named with its
 * network: "Férias de Natal 2026 (Madeira)". */
export function breakItems(data: SiteData): WindowItem[] {
  const origins = new Map(data.origins.origins.map((o) => [o.iata, o]));
  const networks = new Map(data.schoolHolidays.networks.map((n) => [n.key, n.name]));
  return upcomingSchoolHolidays(data).map((b) => {
    const network = networks.get(b.network) ?? b.network;
    return {
      kind: "ferias", slug: b.slug, label: schoolHolidayName(b.name, b.start, network), range: dateRange(b.start, b.end),
      origins: b.origins.map((o) => {
        const origin = origins.get(o.iata) ?? { name: o.iata };
        return { iata: o.iata, name: origin.name, path: o.path, priced: breakResults(data, b, o.iata).length > 0,
          title: schoolHolidayTitle(b.name, b.start, network, origin) };
      }),
    };
  });
}

/** The pontes the explorer offers: those not past yet, by date. */
export function upcomingPontes(data: SiteData): Ponte[] {
  return data.pontes.pontes.filter((p) => !isPastPonte(p, data));
}

/** Departure months (YYYY-MM) with low prices from any origin, ascending. */
export function months(data: SiteData): string[] {
  const all = Object.values(data.lowPrices).flatMap((f) => f.rows.map((r) => r[3].slice(0, 7)));
  return [...new Set(all)].sort();
}

/** The origin the explorer opens on: the first one with low prices (else the first). */
export function defaultOrigin(data: SiteData): string {
  const origins = data.origins.origins;
  return (origins.find((o) => (data.lowPrices[o.iata]?.rows.length ?? 0) > 0) ?? origins[0]).iata;
}
