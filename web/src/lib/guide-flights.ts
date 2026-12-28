import type { CalendarDay, SiteData } from "./contract";
import { calendarPath } from "./calendar-path";
import { daysBetween, lisbonDay } from "./dates";
import { atPlace, capitalized } from "./format";
import { bestMonths } from "./routes";

export interface GuideFlight {
  origin: string;
  from: string;
  path: string;
  day: CalendarDay;
  nights: number;
}

/** Find relevant dates instead of advertising a cheap fortnight alongside a weekend.
 * One return flight per origin. Flight times are not guaranteed, so show the exact stay. */
export function guideFlights(data: SiteData, destination: string, days: number): GuideFlight[] {
  const flights: GuideFlight[] = [];
  for (const route of data.routes.routes) {
    if (route.status !== "active" || route.destination !== destination) continue;
    const origin = data.origins.origins.find((o) => o.iata === route.origin);
    if (!origin) continue;
    const [match] = route.calendar
      .map((day) => ({ day, nights: daysBetween(day.dep, day.ret) }))
      .filter((trip) => trip.nights >= Math.max(1, days - 1) && trip.nights <= days + 1)
      .sort((a, b) => a.day.price - b.day.price || a.day.dep.localeCompare(b.day.dep));
    if (match) flights.push({ origin: origin.iata, from: capitalized(atPlace("de", origin)),
      path: calendarPath(route.path, match.day), ...match });
  }
  return flights.sort((a, b) => a.day.price - b.day.price || a.from.localeCompare(b.from, "pt"));
}

/** Compare months within the same route. A single measured month is no basis
 * for a recommendation. These route statistics are separate from bookable dates. */
export function guideMonths(data: SiteData, destination: string) {
  const thisMonth = lisbonDay(data.meta.generated_at).slice(0, 7);
  return data.origins.origins.flatMap((origin) => {
    const route = data.routes.routes.find((r) =>
      r.status === "active" && r.destination === destination && r.origin === origin.iata);
    if (!route) return [];
    const months = bestMonths(route, thisMonth);
    if (months.length < 2) return [];
    return [{
      key: route.key, from: capitalized(atPlace("de", origin)),
      path: `${route.path}#titulo-meses`, months,
    }];
  });
}

const TOPICS: Record<string, string> = {
  voos: "Voos", aeroportos: "Aeroportos", bagagem: "Bagagem", seguros: "Seguros",
  telemovel: "Telemóvel", documentos: "Documentos", direitos: "Direitos", "check-in": "Check-in",
  orcamento: "Orçamento", transportes: "Transportes", alojamento: "Alojamento",
};

export function topicName(topic?: string): string | undefined {
  return topic ? TOPICS[topic] ?? capitalized(topic.replaceAll("-", " ")) : undefined;
}
