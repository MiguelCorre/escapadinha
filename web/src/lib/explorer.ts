// The explorer's rules (D31), shared by the server-rendered pages (/explorar/, /pontes/...) and
// the client island, so a list looks and filters the same with and without JavaScript. Pure and
// browser-safe: no Node modules, no fetch. Input rows are low-prices/<ORIGIN>.json rows as the
// contract gives them; every result keeps its row, so its price stays traced to `obs` (D2).
import type { CalendarDay, LowPriceRow, Ponte, SchoolHoliday } from "./contract";
import { daysBetween, weekday } from "./dates";
import { count } from "./format";
import { lowPricesHtml, type LowPriceItem, type Places } from "./low-prices";

export type { Places } from "./low-prices";

export interface Filters {
  after?: string | null;       // today in Lisbon: a trip that leaves today or left is no result
  maxPrice: number | null;     // euros, inclusive
  month: string | null;        // departure month, YYYY-MM
  earliest?: string | null;    // inclusive local departure day
  latest?: string | null;      // inclusive local return day
  minNights: number | null;
  maxNights: number | null;
  directOnly: boolean;         // no stop in either direction (unknown stops are not direct)
  weekendOnly: boolean;
  fridayEvening?: boolean;
  ponte: string | null;        // a ponte's slug (pontes.json)
  ferias: string | null;       // a school break's slug (school-holidays.json, D61)
}

export const NO_FILTERS: Filters = {
  maxPrice: null, month: null, minNights: null, maxNights: null, directOnly: false,
  weekendOnly: false, ponte: null, ferias: null,
};

export type PonteWindow = Pick<Ponte, "holiday" | "window">;
/** A school break as the filter needs it (D61): its travel window, like a ponte's. */
export type BreakWindow = Pick<SchoolHoliday, "slug" | "window">;

/** One destination: its cheapest matching row and how many other matching dates it has. */
export type ExploreResult = LowPriceItem;

/** Weekend rule (D31): out on Friday or Saturday, back on the Sunday or Monday of the same
 * weekend, so 1 to 3 nights (Saturday-Sunday to Friday-Monday); the cap keeps out a Friday
 * departure that comes back on a Sunday a week later. The explorer's checkbox says so. */
export function isWeekendTrip(dep: string, ret: string): boolean {
  const out = weekday(dep);
  const back = weekday(ret);
  const n = daysBetween(dep, ret);
  return (out === 4 || out === 5) && (back === 6 || back === 0) && n >= 1 && n <= 3;
}

/** Two nights only. The return is its departure from the destination, not its arrival home. */
export function fridayTrip({ dep, ret, times }: Pick<CalendarDay, "dep" | "ret" | "times">): boolean {
  return !!times && weekday(dep) === 4 && daysBetween(dep, ret) === 2
    && times[0] >= "17:00" && times[1] >= "16:00";
}

/** The ponte rule (D31, pontes.schema.json): departure and return both inside the travel
 * window, from the evening before the first day off to the morning after the last one. */
export function fitsPonte(dep: string, ret: string, p: PonteWindow): boolean {
  return fitsWindow(dep, ret, p.window);
}

/** The one window rule (D31, D61): departure and return both inside it. */
export function fitsWindow(dep: string, ret: string, { start, end }: { start: string; end: string }): boolean {
  return start <= dep && dep < ret && ret <= end;
}

export function matches({ price, dep, ret, stops, times }: Pick<CalendarDay, "price" | "dep" | "ret" | "stops" | "times">,
  f: Filters, ponte: PonteWindow | null | undefined,
  ferias: BreakWindow | null | undefined): boolean {
  const n = daysBetween(dep, ret);
  if (f.after && dep <= f.after) return false;
  if (f.maxPrice != null && price > f.maxPrice) return false;
  if (f.month && !dep.startsWith(`${f.month}-`)) return false;
  if ((f.earliest && dep < f.earliest) || (f.latest && ret > f.latest)) return false;
  if (f.minNights != null && n < f.minNights) return false;
  if (f.maxNights != null && n > f.maxNights) return false;
  if (f.directOnly && stops !== 0) return false;
  if (f.weekendOnly && !isWeekendTrip(dep, ret)) return false;
  if (f.fridayEvening && !fridayTrip({ dep, ret, times })) return false;
  if (f.ponte && !(ponte && fitsPonte(dep, ret, ponte))) return false;
  if (f.ferias && !(ferias && fitsWindow(dep, ret, ferias.window))) return false;
  return true;
}

/** Destination city code -> passengers per month on the route from the explorer's origin
 * (routes.json `demand.pax_month`, D45); a destination without a figure is absent. */
export type Demand = Record<string, number>;
export type Order = "preco" | "data" | "desconto";

/** Whether the displayed set contains at least one actual affiliate CTA. */
export function hasPartner(results: ExploreResult[]): boolean {
  return results.some(({ row }) => row[14] !== "airline" && !!row[11]);
}

/** Destinations whose low prices pass the filters, each at its cheapest, sorted by price; at the
 * same price the busier route first (`demand`, D45), then the earlier departure. */
export function explore(rows: LowPriceRow[], f: Filters,
  pontes: (PonteWindow & { slug: string })[], demand: Demand = {},
  ferias: BreakWindow[] = [], order: Order = "preco", times?: Places["times"]): ExploreResult[] {
  const ponte = f.ponte ? pontes.find((p) => p.slug === f.ponte) ?? null : null;
  const feriasWindow = f.ferias ? ferias.find((b) => b.slug === f.ferias) ?? null : null;
  const byDest = new Map<string, ExploreResult>();
  for (const r of rows) {
    if (!matches({ price: r[2], dep: r[3], ret: r[4], stops: r[8], times: times?.[r[0]] },
      f, ponte, feriasWindow)) continue;
    const seen = byDest.get(r[1]);
    if (!seen) byDest.set(r[1], { row: r, more: 0 });
    else if (cheaper(r, seen.row, demand)) byDest.set(r[1], { row: r, more: seen.more + 1 });
    else seen.more += 1;
  }
  return [...byDest.values()].sort((a, b) => {
    const criterion = order === "data" ? a.row[3].localeCompare(b.row[3])
      : order === "desconto" ? a.row[2] / a.row[10] - b.row[2] / b.row[10] : 0;
    return criterion || (cheaper(a.row, b.row, demand) ? -1 : 1);
  });
}

function cheaper(a: LowPriceRow, b: LowPriceRow, demand: Demand): boolean {
  if (a[2] !== b[2]) return a[2] < b[2];
  const pax = (r: LowPriceRow) => demand[r[1]] ?? -1;
  if (pax(a) !== pax(b)) return pax(a) > pax(b);
  if (a[3] !== b[3]) return a[3] < b[3];
  return a[0] < b[0];
}

// --- HTML of the results -------------------------------------------------------------------

/** The line above the list: "Partida: Lisboa · 2 destinos, do mais barato para o mais caro." */
export function statusText(n: number, originName: string, order: Order = "preco"): string {
  if (n === 0) {
    return `Partida: ${originName} · nenhum destino com estes filtros. Experimenta outro orçamento, mês ou datas.`;
  }
  const sorted = order === "data" ? "por data de partida"
    : order === "desconto" ? "por desconto face ao habitual" : "do mais barato para o mais caro";
  return `Partida: ${originName} · ${count(n, "destino", "destinos")}, ${sorted}.`;
}

/** The <li> items of a result list (the page wraps them in its <ul>): the shared low-price row
 * (low-prices.ts) with each destination as its headline. */
export function resultsHtml(results: ExploreResult[], places: Places): string {
  return lowPricesHtml(results, places, { headline: true });
}
