// TypeScript shapes of the website data contract v1 (contract/site/v1/*.schema.json, D27).
// The schemas are the source of truth and are enforced at build time by site-data.ts; these
// types only describe what the pages read.

export type Kind = "europe" | "long_haul" | "domestic";
/** Departure from the origin, then from the destination. Both as quoted by the airline. */
export type DepartureTimes = [outbound: string, inbound: string];

export interface Offer {
  obs: number;
  route: string;
  price: number;
  departure: string;
  times?: DepartureTimes;
  return: string;
  nights: number;
  airline: string | null;
  transfers: number | null;
  return_transfers: number | null;
  arrival_airport: string | null;
  found_date: string | null;
  fetched_at: string;
  /** A checked bag included (D43), from the GraphQL row matched to the offer; null or absent:
   * unknown, so the page prints no baggage line. */
  baggage?: boolean | null;
  /** D59: the exact UTC time a traveller found the price (GraphQL match, D43; the airline's own
   * `priceUpdated`, D47); null or absent: only `found_date` is known. */
  found_at?: string | null;
}

/** `meta.detector`: the settings typical lows, low prices and promotions were computed with. */
export interface Detector {
  low_threshold: number;
  threshold: number;
  min_saving_eur: number;
  min_baseline_days: number;
  /** Added in v1 (D40): a day counts only with this many departure dates; absent: every day (1). */
  min_dates_per_day?: number;
  max_offer_age_days: number;
  max_unchecked_hours?: number;
  lookback_days: number;
  /** Added in v1 (D58): a price at least this fraction above the month's typical low is "alto";
   * absent in older exports: no verdict. */
  high_margin?: number;
}

/** How much to trust a typical low (D44): low below the maturity gate, high with enough daily
 * lows and little spread, medium in between. */
export type Confidence = "low" | "medium" | "high";

export interface Meta {
  version: 1;
  generated_at: string;
  fixture: boolean;
  run: { id: number; finished_at: string | null } | null;
  currency: "EUR";
  base_url: string;
  /** Cloudflare Web Analytics beacon token (D34); null/absent: no beacon. */
  analytics_token?: string | null;
  /** Aviasales search form script src from Travelpayouts' widget constructor (D34). */
  search_widget?: string | null;
  /** "@ondestaanocas": the contact on the About and Privacy pages (D34). */
  instagram_handle?: string;
  detector: Detector;
  /** Route demand (D45): the rule the pages apply to routes.json `demand`. */
  demand: { thin_pax_month: number };
  /** D60: the home page shows at most this many expired promotions, one per route; absent in
   * older exports: all of them. */
  home_expired_max?: number;
  /** D60: how many days an expired promotion stays in promotions.json; absent in older exports. */
  expired_promotions_days?: number;
  files: {
    origins: string; routes: string; destinations: string; promotions: string; labels: string;
    pontes?: string;
    affiliates?: string;
    low_prices: Record<string, string>;
  };
  counts: Record<string, number>;
}

export interface Labels {
  version: 1;
  airlines: Record<string, string>;
  airports: Record<string, { name: string; remote: boolean }>;
  kinds: Record<Kind, string>;
  route_status: { active: string; dormant: string };
  months: string[];
  months_short: string[];
  weekdays_short: string[];
  /** affiliate: in every affiliate block (D37); absent in older exports. */
  /** direct: next to an airline's own link (D47); absent in older exports. */
  disclosure: { site: string; post: string; affiliate?: string; direct?: string };
}

export interface Origin {
  iata: string;
  name: string;
  /** The article the name takes in a sentence ("o" Porto, "a" Madeira); null or absent: none. */
  article?: "o" | "a" | "os" | "as" | null;
  slug: string;
  /** The origin page, /partidas/<slug>/ (D30). */
  path: string;
  /** Its prices-by-month page, /partidas/<slug>/meses/ (D68); absent in older exports: the
   * site then builds no such page and links none. */
  months_path?: string;
  routes: { active: number; dormant: number };
  low_prices: number;
  promotions_live: number;
}

export interface RouteMonth {
  month: string;
  typical_low: number | null;
  average: number | null;
  days: number;
  /** Added in v1 (D58): the verdict shows only at medium or high; absent in older exports. */
  confidence?: Confidence | null;
}

/** One day of a route's price calendar: the cheapest fresh offer departing that day (D30). */
export interface CalendarDay {
  times?: DepartureTimes;
  stops?: number | null;
  airline_link?: string;
  partner_link?: string;
  airline?: string | null;
  arrival_airport?: string | null;
  baggage?: boolean | null;
  found_date?: string | null;
  found_at?: string | null;
  dep: string;
  ret: string;
  obs: number;
  price: number;
}

/** Passengers carried on the route's airport pair, from Eurostat avia_par_pt (D45): a count,
 * never a price. `months`: the dataset's last twelve months, ascending; pax 0 = none reported. */
export interface RouteDemand {
  pax_month: number;
  period: string;
  months: { month: string; pax: number }[];
}

/** Same flights, airports and fare class. Both prices have their own observation. */
export interface PriceDrop {
  current: Offer;
  previous: Offer;
  days: number;
  percent: number;
  source: "ryanair";
  seen_at: string;
  previous_seen_at?: string;
  week?: { day: string; quote: { obs: number; price: number; seen_at: string } | null }[];
  booking_link: string;
}

export interface Route {
  key: string;
  origin: string;
  destination: string;
  city: string;
  city_en: string | null;
  kind: Kind;
  status: "active" | "dormant";
  airports: string[];
  rules: { direct_only: boolean; min_nights: number; max_nights: number; max_transfers: number | null };
  path: string;
  months: RouteMonth[];
  cheapest: Offer | null;
  drop?: PriceDrop;
  calendar: CalendarDay[];
  counts: { observations: number; low_prices: number; promotions_live: number; promotions_expired: number };
  discovered_at: string | null;
  last_observed_at: string | null;
  /** null: Eurostat has no series for the pair, or it was never fetched (show nothing). */
  demand: RouteDemand | null;
}

export interface Photo {
  file: string;
  photographer: string;
  photographer_url: string;
  /** The photo's files on the site (D79); absent in an older export. */
  images?: { large: string; small: string; card?: string; wide?: string };
  focus_y?: number;
  source: string;
  source_url: string;
  license: string;
}

export interface Destination {
  code: string;
  city: string;
  city_en: string | null;
  slug: string;
  /** The destination hub, /destinos/<slug>/ (D30). */
  path: string;
  kinds: Kind[];
  airports: string[];
  routes: string[];
  photo: Photo | null;
  /** D66: the article the city takes in a sentence ("a" Madeira, "as" Maldivas); null or absent: none. */
  article?: "o" | "a" | "os" | "as" | null;
}

export type LinkKind = "partner" | "airline";

export interface AlsoSeen {
  seen_at?: string;
  source: string;
  label: string;      // "Aviasales via Kiwi.com", "Ryanair"
  obs: number;
  eur: number;
}

/** One page per promotion (D53): the lead item is the page, `dates` its live dates. */
export interface PromotionGroup {
  id: number;
  path: string;
  lead: boolean;
  dates: number[];
}

export interface Promotion {
  id: number;
  route: string;
  status: "approved" | "published" | "expired";
  live: boolean;
  path: string;
  offer: Offer;
  typical_low: number | null;
  baseline_days: number;
  discount_pct: number | null;
  rule: "median" | "price_cap";
  detected_at: string;
  approved_at: string | null;
  published_at: string | null;
  checked_at: string;
  booking_link: string | null;
  /** D47: the price source of the offer and its link (travelpayouts = the Aviasales cache,
   * ryanair = the airline's own fare finder); absent in older exports. */
  source?: string;
  /** D47: partner = tracked Travelpayouts link (site disclosure), airline = the airline's own
   * page, no commission (labels.disclosure.direct). Absent in older exports: partner. */
  link_kind?: LinkKind;
  /** D47: the source as pages name it (Aviasales, Ryanair), for the button's note. */
  seller?: string;
  /** D47: the newest price of the same trip at every other source, cheapest first, each on its
   * observation: a comparison the page shows as such. Empty when not live. */
  also_seen?: AlsoSeen[];
  /** Its Instagram post once published (D36); absent in exports before the field existed. */
  post_url?: string | null;
  expired: { reason: string | null; latest: { obs: number; price: number } | null } | null;
  /** D53: while live, the price the last recheck saw (within the tolerance of `offer.price`)
   * on its own observation: shown as the price. Absent or null: the offer's price. */
  latest?: Offer | { obs: number; price: number } | null;
  /** D53: the route's promotion this date belongs to; absent or null in older exports and in
   * the fixtures: the item is a page of its own. */
  promotion?: PromotionGroup | null;
  images: { slides: string[]; thumb: string | null; og: string | null } | null;
}

/** One row of low-prices/<ORIGIN>.json, in the order of `cols`. */
export type LowPriceRow = [
  obs: number, dest: string, price: number, dep: string, ret: string, found: string | null,
  fetched: string, airline: string | null, stops: number | null, airport: string | null,
  typical: number, link: string | null, baggage?: boolean | null, found_at?: string | null,
  /** D70: `airline` = the airline's own offer, `link` its own page (no commission,
   * labels.disclosure.direct). Absent in older exports: partner. */
  link_kind?: LinkKind,
];

export interface LowPrices {
  version: 1;
  origin: string;
  generated_at: string;
  run: number | null;
  cols: string[];
  rows: LowPriceRow[];
  truncated: number;
}

/** One long weekend of the holiday calendar (pontes.json, D31), past ones included. Dates are
 * ISO calendar dates. No display text: titles come from format.ts (`ponteTitle`). */
export interface Ponte {
  slug: string;
  name: string;
  holiday: { date: string; name: string; optional: boolean };
  days_off: { first: string; last: string };
  bridge: string | null;
  window: { start: string; end: string };
  origins: { iata: string; path: string }[];
}

export interface Pontes {
  version: 1;
  source: string;
  pontes: Ponte[];
}

/** One school break of one network (school-holidays.json, D61), past ones included: the first
 * and last day without lessons and the travel window a day wider on each side. No display text:
 * titles come from format.ts (`schoolHolidayTitle`). */
export interface SchoolHoliday {
  slug: string;        // "natal-2026-continente"
  name: string;        // "Férias de Natal"
  network: string;     // a key of SchoolHolidays.networks
  start: string;
  end: string;
  window: { start: string; end: string };
  origins: { iata: string; path: string }[];
}

export interface SchoolHolidayNetwork {
  key: string;
  name: string;         // "Continente", "Madeira", "Açores"
  source: string;       // the official text (https)
  source_name: string;  // how to cite it
}

/** Empty `breaks` until a human reviewed the calendar (D61), or in an older export. */
export interface SchoolHolidays {
  version: 1;
  reviewed: boolean;
  last_checked?: string | null;
  networks: SchoolHolidayNetwork[];
  breaks: SchoolHoliday[];
}

/** The affiliate blocks of itineraries and tips (D37). */
export type Programme = "esim" | "insurance" | "activities";
/** Destination programmes (D73): one link per destination hub, never an MDX block. */
export type DestinationProgramme = "hotels";

/** affiliates.json (D37): each block programme's brand (null: not configured) and one tracked link
 * per (published article, configured programme its front matter lists). */
export interface Affiliates {
  version: 1;
  programmes: Record<Programme, { brand: string } | null>
    & Partial<Record<DestinationProgramme, { brand: string } | null>>;
  /** article = "<collection>/<entry id>", e.g. "itineraries/paris-em-3-dias". */
  links: { article: string; programme: Programme; url: string }[];
  /** D73: a tracked link per (destination hub code, configured destination programme), to
   * the brand's page about that city. Absent in older exports. */
  destinations?: { destination: string; programme: DestinationProgramme; url: string }[];
}

/** `promotions.json` `outcomes` (D56, #79): what live promotion pages tell visitors about the
 * promotions approved lately: of the last `approved_n` judged `hours` after their approval,
 * `still_valid_pct` were still bookable then. A rate, a count and hours, never a price. Null
 * below the pipeline's minimum; absent in older exports. */
export interface Outcomes {
  approved_n: number;
  still_valid_pct: number;
  hours: number;
}

export interface SiteData {
  meta: Meta;
  labels: Labels;
  origins: { version: 1; origins: Origin[] };
  routes: { version: 1; routes: Route[] };
  destinations: { version: 1; destinations: Destination[] };
  promotions: { version: 1; promotions: Promotion[]; outcomes?: Outcomes | null };
  lowPrices: Record<string, LowPrices>;
  /** Empty when the export predates pontes.json. */
  pontes: Pontes;
  /** No break when the export predates school-holidays.json or the calendar is unreviewed (D61). */
  schoolHolidays: SchoolHolidays;
  /** No programme configured and no links when the export predates affiliates.json. */
  affiliates: Affiliates;
}
