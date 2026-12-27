// An origin's prices by departure month (D68, /partidas/<origem>/meses/): for every month with a
// price found now, each destination at its cheapest (routes.json `calendar`: the cheapest fresh
// offer per departure day, D30), the cheapest destination first. These are the prices of now,
// not the low-price tier (D24): a row says "baixo", "habitual" or "alto" only when the month can
// judge it (price-insight.ts, D58). Every price keeps its observation (D2). Pure: no Astro.
import type { CalendarDay, Detector, Route, SiteData } from "./contract";
import { daysBetween } from "./dates";
import { priceInsight, type PriceInsight } from "./price-insight";

/** A month lists this many destinations before the rest fold into a <details>: a layout
 * choice, not data. */
export const MONTH_ROWS_SHOWN = 15;

/** A route may be known even when its monthly price page has nothing to show. */
export function hasMonthPrices(data: SiteData, origin: string): boolean {
  return data.routes.routes.some((r) => r.origin === origin && r.status === "active" && r.calendar.length > 0);
}

export interface MonthPrice {
  route: Route;
  /** The route's cheapest calendar day that departs in the month. */
  day: CalendarDay;
  nights: number;
  /** The verdict against the month's typical low; null when the month cannot judge (D58). */
  insight: PriceInsight | null;
}

export interface MonthGroup {
  /** "2027-02" */
  month: string;
  rows: MonthPrice[];
}

/** The cheaper day; ties: the earlier departure, then the lower observation id. */
function cheaper(a: CalendarDay, b: CalendarDay): CalendarDay {
  if (a.price !== b.price) return a.price < b.price ? a : b;
  if (a.dep !== b.dep) return a.dep < b.dep ? a : b;
  return a.obs <= b.obs ? a : b;
}

/** Every departure month with a price found now from `origin`, in order; in a month, one row
 * per destination (its cheapest day), the cheapest first, then the busier route (D45), then the
 * city name. Dormant routes have no calendar and never show. */
export function pricesByMonth(data: SiteData, origin: string, det: Detector = data.meta.detector): MonthGroup[] {
  const months = new Map<string, Map<string, { route: Route; day: CalendarDay }>>();
  for (const route of data.routes.routes) {
    if (route.origin !== origin || route.status !== "active") continue;
    for (const day of route.calendar) {
      const month = day.dep.slice(0, 7);
      const best = months.get(month) ?? new Map<string, { route: Route; day: CalendarDay }>();
      const seen = best.get(route.key);
      best.set(route.key, { route, day: seen ? cheaper(seen.day, day) : day });
      months.set(month, best);
    }
  }
  return [...months.keys()].sort().map((month) => ({
    month,
    rows: [...months.get(month)!.values()]
      .sort((a, b) => a.day.price - b.day.price
        || (b.route.demand?.pax_month ?? -1) - (a.route.demand?.pax_month ?? -1)
        || a.route.city.localeCompare(b.route.city, "pt"))
      .map(({ route, day }) => ({ route, day, nights: daysBetween(day.dep, day.ret),
        insight: priceInsight(day.price, route, day.dep, det) })),
  }));
}

/** How many destinations have a price found now from `origin`, in any month. */
export function pricedDestinations(groups: readonly MonthGroup[]): number {
  return new Set(groups.flatMap((g) => g.rows.map((r) => r.route.key))).size;
}
