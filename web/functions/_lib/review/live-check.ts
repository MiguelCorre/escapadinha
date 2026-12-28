// The approval gate's live price check, ported from the pipeline (D26, D29). The pipeline's
// version is `pipeline.price_now`: one prices_for_dates request for the deal's route-month
// (`collector/travelpayouts.py` request_params + parse_response), then `recheck.recheck`.
// The snapshot gives the exact query and the route rules (`live_check.query` / `.rules`), so the
// only thing ported here is the parsing and the rule. The query is sent as is: on a route that
// takes only nonstop flights it asks for nonstop fares (`direct=true`, D39), like the
// collection. The shared cases in contract/review/v1/fixtures/live-check-cases.json run
// against both sides (`queries`: the request itself).
//
// The deal's own stop counts come from the snapshot (`transfers` / `return_transfers`); only a
// snapshot made before they were added falls back to `direct` (see dealAllowed).
// One click is one request, as in the pipeline: no retry on a 5xx (D29, D112). The known
// difference: no pause is kept after a refusal (it lives in the pipeline's database, which this
// Function never writes; the message says when the next click is worth it).
// A provider failure reads the same on both sides (`checkFailure` / `pipeline.check_failure`).
import { eurPlain, lisbonFrom, numericDayMonth } from "../../../src/lib/format";
import { lisbonDay } from "../../../src/lib/dates";
import type { LiveCheck, Rules } from "./types";

export const API_URL = "https://api.travelpayouts.com/aviasales/v3/prices_for_dates";

/** What failed at the provider, like the pipeline's TravelpayoutsError.kind (plus "network"). */
export type FailureKind = "http" | "api" | "token" | "network";

/** A provider answer the check can't use; the message is technical (never shown). */
export class ProviderError extends Error {
  constructor(message: string, readonly kind: FailureKind, readonly status: number | null = null,
    readonly retryAfter: string | null = null) {
    super(message);
  }
}

/** The live check failed: `message` is the reviewer's pt-PT reason, `detail` the technical one. */
export class CheckError extends Error {
  constructor(message: string, readonly detail: string) {
    super(message);
  }
}

const CHECK_FAILED = "Não foi possível verificar o preço agora";

const MINUTE_MS = 60_000;
const LONGEST_MS = 7 * 24 * 60 * MINUTE_MS;      // pauses.LONGEST
const HTTP_DATE = /^[A-Z][a-z]{2}, \d{2} [A-Z][a-z]{2} \d{4} \d{2}:\d{2}:\d{2} GMT$/;   // pauses.HTTP_DATE

/** pipeline._come_back: when a rate-limited check is worth repeating. The provider's
 * Retry-After, in seconds or as an HTTP date; a minute when it is shorter, unreadable or
 * longer than a week (a timestamp or a mistake). */
function comeBack(retryAfter: string | null, now: Date): string {
  const value = (retryAfter ?? "").trim();
  const wait = /^\d+$/.test(value) ? Number(value) * 1000
    : HTTP_DATE.test(value) ? Date.parse(value) - now.getTime() : 0;
  return wait > MINUTE_MS && wait <= LONGEST_MS
    ? `a partir de ${lisbonFrom(new Date(now.getTime() + wait))}` : "daqui a um minuto";
}

/** pipeline.check_failure: the pt-PT reason for a failure, without English or response text
 * (cases in live-check-cases.json `failures`). */
export function checkFailure(exc: unknown, now: Date): string {
  let why = "resposta inesperada do Travelpayouts";
  if (exc instanceof ProviderError) {
    why = exc.kind === "http" && exc.status === 429 ? `o Travelpayouts está a limitar os pedidos. Tenta ${comeBack(exc.retryAfter, now)}`
      : exc.kind === "http" ? `o Travelpayouts respondeu com o erro HTTP ${exc.status}`
      : exc.kind === "api" ? "o Travelpayouts devolveu um erro"
      : exc.kind === "token" ? "falta o token do Travelpayouts (TRAVELPAYOUTS_TOKEN)"
      : "o Travelpayouts não respondeu";
  }
  return `${CHECK_FAILED}: ${why}.`;
}

/** What the check needs from a snapshot deal. */
export interface CheckTarget {
  price_eur: number;
  departure_date: string;
  return_date: string;
  direct: boolean | null;
  transfers?: number | null;            // absent in snapshots made before they were exported
  return_transfers?: number | null;
  typical_low_eur?: number | null;      // the deal's stored typical low (D53's promotion rule)
  live_check: { query: Record<string, string | number>; rules: Rules;
    arrival_iata?: string | null; airline_code?: string | null;
    tolerance_pct?: number; threshold?: number; min_saving?: number };
}

const EPS = 1e-9;

/** recheck.still_promotion: `threshold` and `min_saving_eur` below the typical low. */
function stillPromotion(price: number, typicalLow: number, threshold: number, minSaving: number): boolean {
  return price <= typicalLow * (1 - threshold) + EPS && typicalLow - price >= minSaving - EPS;
}

interface Offer {
  origin: string | null;
  airport: string | null;
  airline: string | null;
  departure: string;
  return: string;
  price: number;
  transfers: number | null;
  return_transfers: number | null;
  found_date: string | null;
}

export interface Recheck {
  valid: boolean;
  price_eur: number | null;
  reason: string;
}

const DAY_MS = 86_400_000;

const iso = (ms: number) => new Date(ms).toISOString().slice(0, 10);
const dayMs = (isoDate: string) => Date.parse(`${isoDate}T00:00:00Z`);

function nightsBetween(departure: string, ret: string): number {
  return Math.round((dayMs(ret) - dayMs(departure)) / DAY_MS);
}

/** A valid calendar date or null (Python's date(y, m, d) raising ValueError). */
function makeDate(y: number, m: number, d: number): string | null {
  const ms = Date.UTC(y, m - 1, d);
  const dt = new Date(ms);
  if (y < 1 || dt.getUTCFullYear() !== y || dt.getUTCMonth() !== m - 1 || dt.getUTCDate() !== d) return null;
  return iso(ms);
}

/** travelpayouts._near: the date with this day/month within one day of the UTC date. */
function near(day: number, month: number, utcDay: string): string | null {
  const year = Number(utcDay.slice(0, 4));
  for (const y of [year - 1, year, year + 1]) {
    const candidate = makeDate(y, month, day);
    if (candidate && Math.abs(dayMs(candidate) - dayMs(utcDay)) <= DAY_MS) return candidate;
  }
  return null;
}

const LINK_DATES = /^\/search\/[A-Z]{3}(\d{2})(\d{2})[A-Z]{3}(\d{2})(\d{2})\d/;

/** travelpayouts.local_dates: local trip dates from the Aviasales link, else the UTC dates. */
function localDates(link: string | null, departureUtc: string, returnUtc: string): [string, string] {
  const m = LINK_DATES.exec(link ?? "");
  if (!m) return [departureUtc, returnUtc];
  const dep = near(Number(m[1]), Number(m[2]), departureUtc);
  const ret = near(Number(m[3]), Number(m[4]), returnUtc);
  return dep === null || ret === null ? [departureUtc, returnUtc] : [dep, ret];
}

/** travelpayouts.found_date: `search_date=DDMMYYYY` in the link. */
function foundDate(link: string | null): string | null {
  if (!link) return null;
  let value: string | null;
  try {
    value = new URL(link, "https://www.aviasales.pt").searchParams.get("search_date");
  } catch {
    return null;
  }
  const m = /^(\d{2})(\d{2})(\d{4})$/.exec(value ?? "");
  return m ? makeDate(Number(m[3]), Number(m[2]), Number(m[1])) : null;
}

function validDate(value: unknown): value is string {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}(?:[T ]|$)/.test(value)) return false;
  const [y, m, d] = value.slice(0, 10).split("-").map(Number);
  return makeDate(y, m, d) !== null && Number.isFinite(Date.parse(value));
}

function validStops(value: unknown): boolean {
  return value == null || (typeof value === "number" && Number.isInteger(value) && value >= 0);
}

/** travelpayouts.parse_response: round trips within the nights range; the rest is dropped. */
function parseResponse(payload: any, check: CheckTarget["live_check"]): Offer[] {
  if (payload?.success !== true) throw new ProviderError(`API error: ${payload?.error || "unknown"}`, "api");
  if (String(payload.currency).toUpperCase() !== "EUR" || !Array.isArray(payload.data)) {
    throw new ProviderError("Expected an EUR fare list", "api");
  }
  const { query, rules } = check;
  const offers: Offer[] = [];
  let readable = false;
  for (const item of payload.data) {
    if (!item || typeof item !== "object"
      || (query.origin && item.origin != null && item.origin !== query.origin)
      || (query.origin && item.origin_airport != null && item.origin_airport !== query.origin)
      || (item.destination_airport != null && typeof item.destination_airport !== "string")
      || (item.airline != null && typeof item.airline !== "string")
      || (item.currency !== undefined && String(item.currency).toUpperCase() !== "EUR")
      || !validStops(item.transfers) || !validStops(item.return_transfers)
      || (item.link != null && typeof item.link !== "string")) continue;
    const price = item.price;
    const departureAt = item.departure_at;
    const returnAt = item.return_at;
    if (!validDate(departureAt) || !validDate(returnAt) || typeof price !== "number" || !Number.isFinite(price) || price <= 0) continue;
    const link: string | null = item.link ?? null;
    // Same narrow search-area exception as travelpayouts.search_codes. The
    // actual arrival remains SHJ, so this cannot confirm a DXB airport deal.
    const codes = query.destination === "DXB" && item.destination_airport === "SHJ"
      ? ["DXB", "SHJ"] : [query.destination];
    const different = query.destination && item.destination != null && item.destination !== query.destination;
    if (different && (!link || !codes.includes(item.destination))) continue;
    // datetime.fromisoformat(x).date(): the date as written, in the timestamp's own offset.
    const [departure, ret] = localDates(link, String(departureAt).slice(0, 10), String(returnAt).slice(0, 10));
    if (query.departure_at && departure.slice(0, 7) !== query.departure_at) continue;
    if (link) {
      const ddmm = (day: string) => day.slice(8, 10) + day.slice(5, 7);
      const path = link.split("?", 1)[0];
      if (!codes.some(code => {
        const prefix = `/search/${query.origin}${ddmm(departure)}${code}${ddmm(ret)}`;
        return (!different || code === item.destination) && path.startsWith(prefix)
          && /^[0-9]+$/.test(path.slice(prefix.length));
      })) continue;
    }
    readable = true;
    const nights = nightsBetween(departure, ret);
    if (nights < rules.min_nights || nights > rules.max_nights) continue;
    offers.push({
      departure, return: ret, price,
      origin: item.origin_airport ?? null, airport: item.destination_airport ?? null, airline: item.airline ?? null,
      transfers: typeof item.transfers === "number" ? item.transfers : null,
      return_transfers: typeof item.return_transfers === "number" ? item.return_transfers : null,
      found_date: foundDate(link),
    });
  }
  if (payload.data.length && !readable) throw new ProviderError("No readable fares for this request", "api");
  return offers;
}

type Trip = Pick<Offer, "departure" | "return" | "transfers" | "return_transfers">;

/** models.RouteRules.allows: within the nights range and the stop limit. Unknown transfer
 * counts never pass a limit. */
function allows(rules: Rules, o: Trip): boolean {
  const nights = nightsBetween(o.departure, o.return);
  if (nights < rules.min_nights || nights > rules.max_nights) return false;
  const limit = rules.direct_only ? 0 : rules.max_transfers;
  if (limit === null) return true;
  return o.transfers !== null && o.return_transfers !== null && o.transfers <= limit && o.return_transfers <= limit;
}

/** RouteRules.allows for the deal itself, on its observation's stop counts. A snapshot made
 * before it carried them only says `direct`: then a non-direct deal is assumed within a limit
 * of one or more stops (it passed detection; the run's recheck uses the real counts). */
function dealAllowed(rules: Rules, deal: CheckTarget): boolean {
  const trip = { departure: deal.departure_date, return: deal.return_date };
  if (deal.transfers !== undefined && deal.return_transfers !== undefined) {
    return allows(rules, { ...trip, transfers: deal.transfers, return_transfers: deal.return_transfers });
  }
  if (deal.direct === null) return allows(rules, { ...trip, transfers: null, return_transfers: null });
  const assumed = deal.direct ? 0 : 1;          // not direct: at least one stop somewhere
  return allows(rules, { ...trip, transfers: assumed, return_transfers: assumed });
}

/** recheck._rule_broken */
function ruleBroken(rules: Rules, deal: CheckTarget): string {
  const nights = nightsBetween(deal.departure_date, deal.return_date);
  if (nights < rules.min_nights || nights > rules.max_nights) {
    return `fora do intervalo de ${rules.min_nights}–${rules.max_nights} noites da rota`;
  }
  if (rules.direct_only) return "não é ida e volta com voos diretos (regra direct_only)";
  return `tem mais de ${rules.max_transfers} escala(s) num dos sentidos (regra max_transfers)`;
}

/** recheck.recheck on a prices_for_dates payload (pure). `now` is the fetch time. */
export function recheckPayload(deal: CheckTarget, payload: unknown, now: Date): Recheck {
  const rules = deal.live_check.rules;
  const latest = parseResponse(payload, deal.live_check);
  if (deal.departure_date <= lisbonDay(now.toISOString())) {
    return { valid: false, price_eur: null, reason: "a data de partida já chegou" };
  }
  if (!dealAllowed(rules, deal)) return { valid: false, price_eur: null, reason: ruleBroken(rules, deal) };
  const sameTrip = latest.filter((o) => allows(rules, o)
    && o.origin === deal.live_check.query.origin
    && (deal.transfers == null || o.transfers === deal.transfers)
    && (deal.return_transfers == null || o.return_transfers === deal.return_transfers)
    && (deal.transfers !== undefined || deal.direct !== true || (o.transfers === 0 && o.return_transfers === 0))
    && (!deal.live_check.arrival_iata || o.airport === deal.live_check.arrival_iata)
    && (!deal.live_check.airline_code || o.airline === deal.live_check.airline_code)
    && o.departure === deal.departure_date && o.return === deal.return_date);
  if (!sameTrip.length) {
    return { valid: false, price_eur: null, reason: "a fonte já não mostra esta tarifa nas mesmas condições" };
  }
  const today = iso(now.getTime());
  const since = iso(dayMs(today) - rules.max_offer_age_days * DAY_MS);
  const fresh = sameTrip.filter((o) => !o.found_date || (o.found_date >= since && o.found_date <= today));
  const best = (fresh.length ? fresh : sameTrip).reduce((a, b) => (b.price < a.price ? b : a));
  if (best.found_date && best.found_date > today) {
    return { valid: false, price_eur: null, reason: "a data de observação é futura" };
  }
  // D53: a rise within the tolerance holds while the price is still a promotion against the
  // deal's typical low (recheck.recheck; a snapshot without the fields: tolerance 0).
  const tolerance = deal.live_check.tolerance_pct ?? 0;
  const rose = best.price > deal.price_eur + EPS;
  if (best.price > deal.price_eur * (1 + tolerance) + EPS) {
    return { valid: false, price_eur: best.price, reason: `o preço subiu para ${eurPlain(best.price)}` };
  }
  const typicalLow = deal.typical_low_eur ?? null;
  if (rose && typicalLow !== null && deal.live_check.threshold !== undefined && deal.live_check.min_saving !== undefined
    && !stillPromotion(best.price, typicalLow, deal.live_check.threshold, deal.live_check.min_saving)) {
    return { valid: false, price_eur: best.price,
      reason: `o preço subiu para ${eurPlain(best.price)} e já não é promoção face ao preço habitual (${eurPlain(typicalLow)})` };
  }
  // detector.is_fresh: the day it was found (else the day we fetched it) within the window.
  const seen = best.found_date ?? today;
  if (seen < since) {
    return { valid: false, price_eur: best.price,
      reason: `o preço foi visto pela última vez a ${numericDayMonth(seen)}, há mais de ${rules.max_offer_age_days} dias` };
  }
  if (rose) {
    return { valid: true, price_eur: best.price,
      reason: `subiu para ${eurPlain(best.price)}, dentro da tolerância de ${Math.round(tolerance * 100)}%` };
  }
  return { valid: true, price_eur: best.price, reason: `continua a ${eurPlain(best.price)}` };
}

/** UTC to the second with a Z (db.utc_iso), what the contracts carry. */
export function utcIso(date: Date): string {
  return date.toISOString().replace(/\.\d{3}Z$/, "Z");
}

/** pipeline.price_now: the deal's route-month priced now, judged by the recheck rule.
 * Throws CheckError (pt-PT reason from `checkFailure`) when the provider fails. */
export async function liveCheck(deal: CheckTarget, deps: { token: string; fetch: typeof fetch; now: () => Date }): Promise<LiveCheck> {
  try {
    if (!deps.token) throw new ProviderError("TRAVELPAYOUTS_TOKEN is not set", "token");
    const params = new URLSearchParams(Object.entries(deal.live_check.query).map(([k, v]) => [k, String(v)]));
    let res: Response;
    try {
      res = await deps.fetch(`${API_URL}?${params}`, {
        headers: { "X-Access-Token": deps.token, Accept: "application/json" },
      });
    } catch (exc) {
      throw new ProviderError((exc as Error).message || "no answer", "network");
    }
    if (res.status !== 200) {
      throw new ProviderError(`HTTP ${res.status}: ${(await res.text()).slice(0, 200)}`, "http", res.status,
        res.headers.get("Retry-After"));
    }
    const payload: unknown = await res.json().catch(() => {
      throw new ProviderError("the answer is not JSON", "api");
    });
    const now = deps.now();
    return { ...recheckPayload(deal, payload, now), checked_at: utcIso(now) };
  } catch (exc) {
    throw new CheckError(checkFailure(exc, deps.now()), (exc as Error)?.message ?? String(exc));
  }
}
