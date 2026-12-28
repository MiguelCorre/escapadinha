// Server only. Directions are tied to the airport the aircraft actually lands at
// AND the city being visited. No route search, affiliate links or timetable calls.
import type { Route } from "./contract";
import links from "./airport-transport.json";

export interface AirportTransport {
  code: string;
  destination: string;
  source: string;
  tip: string;
  url: string;
}

const byAirport = new Map<string, AirportTransport>(links.map((link) => [link.code, link]));

export function transportTo(destination: string, airport: string | null | undefined) {
  const link = airport && byAirport.get(airport);
  return link && link.destination === destination ? link : undefined;
}

export function transportId(link: AirportTransport) {
  return `chegar-${link.code}`;
}

/** Keep the cheapest offer first. The route catalogue may omit an actual arrival,
 * or list another airport that doesn't figure in any of this route's prices. */
export function arrivals(route: Route) {
  return [route.cheapest?.arrival_airport, route.drop?.current.arrival_airport,
    ...route.calendar.map((o) => o.arrival_airport)].filter((code): code is string => !!code);
}

export function travelOptions(destination: string, codes: readonly string[]) {
  return Array.from(new Set(codes), (code) => transportTo(destination, code))
    .filter((trip): trip is AirportTransport => trip !== undefined);
}
