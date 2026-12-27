// Loaded only for the wider calendar view. No discount is inferred here.
import type { CalendarDay, Labels } from "./contract";
import type { CalendarRoute, IslandConfig } from "./explorer-data";
import { matches, type Filters, type Order } from "./explorer";
import { daysBetween } from "./dates";
import { airportLabel, count, dateRange, eur, flightTimes, nights, stopsText } from "./format";
import { esc } from "./low-prices";
import { calendarPath } from "./calendar-path";

export interface CalendarMatch { route: CalendarRoute; day: CalendarDay; dates: number }

export function calendarSearch(routes: CalendarRoute[], filter: Filters, config: IslandConfig, order: Order): CalendarMatch[] {
  const holiday = config.pontes.find((p) => p.slug === filter.ponte);
  const school = config.ferias?.find((p) => p.slug === filter.ferias);
  const results: CalendarMatch[] = [];
  for (const route of routes) {
    const dates = route.days.filter((d) => matches(d, filter, holiday, school));
    if (!dates.length) continue;
    const day = dates.reduce((a, b) => b.price < a.price || (a.price === b.price && b.dep < a.dep) ? b : a);
    results.push({ route, day, dates: dates.length });
  }
  return results.sort((a, b) => (order === "data" ? a.day.dep.localeCompare(b.day.dep) : 0)
    || a.day.price - b.day.price || a.route.city.localeCompare(b.route.city, "pt"));
}

export function calendarHtml(results: CalendarMatch[], airports: Labels["airports"] = {}): string {
  return results.map(({ route, day, dates }) => {
    const stop = day.stops == null ? "" : ` · ${stopsText(day.stops)}`;
    const airport = airportLabel(day.arrival_airport, airports);
    const remote = day.arrival_airport && airports[day.arrival_airport]?.remote;
    const href = calendarPath(route.path, day);
    const photo = route.photo ? `<img class="thumb object-cover" src="${esc(route.photo)}" width="192" height="192" alt="" loading="lazy">` : "";
    return `<li data-route="${esc(route.key)}" data-obs="${day.obs}" class="card card-hover relative flex flex-col gap-sm p-md">
      <div class="flex flex-wrap items-center justify-between gap-xs">
        ${photo}<h3 class="min-w-0 flex-1 font-display text-title"><a class="plain-link after:absolute after:inset-0" href="${esc(href)}">${esc(route.city)}</a></h3>
        <span class="num text-title font-bold text-accent" data-obs="${day.obs}">${eur(day.price)}</span>
      </div>
      <p class="font-semibold">${dateRange(day.dep, day.ret)} · ${nights(daysBetween(day.dep, day.ret))}</p>
      ${day.times ? `<p class="num text-small">${esc(flightTimes(day.times)!)}</p>` : ""}
      <p class="text-small text-muted">Ida e volta por pessoa${stop}</p>
      ${airport ? `<p class="text-small text-muted">Chegada a ${esc(airport)}${remote ? ' <span class="tag tag-warning">longe do centro</span>' : ""}</p>` : ""}
      <p class="mt-auto text-small font-semibold text-accent">Ver calendário · ${count(dates, "data", "datas")} →</p>
    </li>`;
  }).join("");
}
