import type { CalendarDay, Offer, Origin, PriceDrop, Route, SiteData } from "./contract";
import { fridayTrip } from "./explorer";
import { calendarPath } from "./calendar-path";
import { dropPath } from "./drop-alert";

export interface Spotlight {
  route: Route;
  origin: Origin;
  offer: Offer;
  href: string;
  seen?: string;
  drop?: PriceDrop;
}

/** A dated card must lead back to the quoted comparison or a selectable
 * calendar entry. A generic route link could silently switch the trip. */
export function highlightedFare(route: Route) {
  const { drop, cheapest } = route;
  if (drop) return { offer: drop.current, seen: drop.seen_at,
    href: dropPath(route.path, drop.current.obs, drop.previous.obs) };
  if (!cheapest) return;
  const day = route.calendar.find((d) => d.obs === cheapest.obs && d.price === cheapest.price
    && d.dep === cheapest.departure && d.ret === cheapest.return);
  if (day) return { offer: cheapest, seen: day.found_at ?? undefined, href: calendarPath(route.path, day) };
}

/** Never call an inexpensive route a price drop. When there is no identical
 * comparison, show a separate selection of current calendar fares instead.
 * Interleave origins so a single airport cannot occupy the whole first row. */
export function spotlight(data: SiteData, limit = 6): Spotlight[] {
  const active = data.routes.routes.filter((r) => r.status === "active");
  const dropping = active.some((r) => r.drop);
  const buckets = data.origins.origins.map((origin) =>
    active.flatMap((route): Spotlight[] => {
      if (route.origin !== origin.iata || (dropping && !route.drop)) return [];
      const fare = highlightedFare(route);
      return fare ? [{ route, origin, ...fare, drop: route.drop }] : [];
    }).sort((a, b) => (b.drop?.percent ?? 0) - (a.drop?.percent ?? 0)
      || a.offer.price - b.offer.price || a.route.key.localeCompare(b.route.key)));
  return spread(buckets, limit);
}

interface Weekend { route: Route; origin: Origin; day: CalendarDay }

/** Search all recorded calendar dates, independently of any promotion or discount. */
export function fridayHighlights(data: SiteData, limit = 3) {
  const buckets = data.origins.origins.map((origin) =>
    data.routes.routes.flatMap((route): Weekend[] => {
      if (route.status !== "active" || route.origin !== origin.iata) return [];
      return route.calendar.filter(fridayTrip).map((day) => ({ route, origin, day }));
    }).sort((a, b) => a.day.price - b.day.price || a.day.dep.localeCompare(b.day.dep)));
  const origins = buckets.filter((b) => b.length).map((b) => b[0].origin);
  return { origins, items: spread(buckets, limit) };
}

function spread<T extends { route: Route }>(buckets: T[][], limit: number): T[] {
  const selected: T[] = [];
  const destinations = new Set<string>();
  while (selected.length < limit) {
    const n = selected.length;
    for (const list of buckets) {
      const index = list.findIndex((x) => !destinations.has(x.route.destination));
      if (index < 0) continue;
      const [choice] = list.splice(index, 1);
      selected.push(choice);
      destinations.add(choice.route.destination);
      if (selected.length === limit) break;
    }
    if (selected.length === n) break;
  }
  return selected;
}
