// Manual estimates stay in the tab. Do the sums in cents and round a split only once.
import { dayNumber, daysBetween } from "./dates";
import { eurParts, numericDate } from "./format";

type QuotedFields = Partial<Record<"obs" | "origin" | "arrival" | "dep" | "ret" | "fare", string>>;

/** Read the selected observation, never the price or dates in the address bar. */
export function budgetQuote({ obs, origin, arrival, dep, ret, fare }: QuotedFields) {
  const day = (s?: string): s is string => !!s && /^\d{4}-\d{2}-\d{2}$/.test(s)
    && new Date(dayNumber(s)).toISOString().slice(0, 10) === s;
  const amount = cents(fare ?? "");
  if (!obs || !/^[1-9]\d*$/.test(obs) || !origin || !/^[A-Z]{3}$/.test(origin)
      || (arrival && !/^[A-Z]{3}$/.test(arrival)) || !day(dep) || !day(ret) || !amount) return null;
  const length = daysBetween(dep, ret);
  if (length < 0 || length > 365) return null;
  const route = arrival ? `${origin} → ${arrival}` : `Partida de ${origin}`;
  return { obs, fare: eurParts(amount / 100).amount, nights: String(length),
    label: `${route} · ${numericDate(dep)} a ${numericDate(ret)}` };
}

export interface BudgetInput {
  people: string;
  nights: string;
  fare: string;
  extras: string;
  transfers: string;
  accommodation: string;
  other: string;
}
export interface Estimate {
  people: number;
  total: number;
  perPerson: number;
  outsideFare: number;
}

export function cents(text: string): number | null {
  const match = text.trim().match(/^(\d{1,6})(?:[,.](\d{1,2}))?$/);
  return match ? Number(match[1]) * 100 + Number((match[2] ?? "").padEnd(2, "0")) : null;
}

export function estimate(input: BudgetInput): Estimate | null {
  if (!/^\d{1,2}$/.test(input.people) || Number(input.people) < 1 ||
      !/^\d{1,3}$/.test(input.nights) || Number(input.nights) > 365) return null;
  const people = Number(input.people);
  const optional = (x: string) => cents(x.trim() || "0");
  const fare = cents(input.fare);
  const extras = optional(input.extras);
  const transport = optional(input.transfers);
  const room = optional(input.accommodation);
  const other = optional(input.other);
  if (fare == null || extras == null || transport == null || room == null || other == null) return null;
  const outsideFare = (extras + transport) * people + Number(input.nights) * room + other;
  const total = fare * people + outsideFare;
  return { people, total, outsideFare, perPerson: Math.round(total / people) };
}

/** A blank field on both sides leaves a cost out. If only one traveller has
 * entered a cost, ask for a deliberate zero before declaring a winner. */
export function unpairedCost(a: BudgetInput, b: BudgetInput) {
  for (const key of ["extras", "transfers", "accommodation", "other"] as const) {
    if (key === "accommodation" && (!Number(a.nights) || !Number(b.nights))) continue;
    if (Boolean(a[key].trim()) !== Boolean(b[key].trim())) {
      return { key, option: a[key].trim() ? "B" : "A" };
    }
  }
  return null;
}

/** Return a signed difference in cents. Compare group totals, never rounded shares. */
export function difference(a: Estimate, b: Estimate): number {
  return a.total - b.total;
}
