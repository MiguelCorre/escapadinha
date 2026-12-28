// pt-PT formatting for the site, mirroring src/escapadinha/i18n_pt.py (no OS locale, no Intl
// month names: the words are ours). Dates in the contract are ISO strings; instants are UTC and
// shown in Europe/Lisbon time. The month and weekday words equal labels.json (a test checks it).
// Every pt-PT word for a date, a price or a trip comes from here: pages and components never
// spell out month or weekday names themselves. Day arithmetic is dates.ts's.
import { weekday } from "./dates";
import type { DepartureTimes, Labels } from "./contract";

interface AirportCity { airports: readonly string[]; city: string }

/** D66. Never substitute the city if the actual landing differs from its single airport. */
export function airportInfo(names: Labels["airports"], code: string, place?: AirportCity) {
  return names[code] ?? (place?.airports.length === 1 && place.airports[0] === code
    ? { name: place.city, remote: false } : undefined);
}

/** For booking decisions use the real airport, even if a route is marketed by city. */
export function airportLabel(code: string | null | undefined, names: Labels["airports"], place?: AirportCity) {
  const known = code && airportInfo(names, code, place);
  return known ? `${known.name} (${code})` : code || "";
}

export const MONTHS = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho",
  "agosto", "setembro", "outubro", "novembro", "dezembro"];
export const MONTHS_SHORT = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out",
  "nov", "dez"];
/** Monday first, like Python's date.weekday(). */
export const WEEKDAYS_SHORT = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"];
/** Monday first: the full names ("segunda-feira"), e.g. for a calendar column's `abbr`. */
export const WEEKDAYS = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira",
  "sábado", "domingo"];

const NBSP = " ";
const MINUS = "−";

/** A price in parts, so a component can style the sign without parsing the text. */
export interface EurParts {
  amount: string;     // "49,50"
  currency: string;   // "€"
  text: string;       // "49,50 €" (no-break space)
}

/** 49.5 -> {amount: "49,50", currency: "€", text: "49,50 €"}. */
export function eurParts(amount: number): EurParts {
  const digits = Number.isInteger(amount) ? String(amount) : amount.toFixed(2).replace(".", ",");
  return { amount: digits, currency: "€", text: `${digits}${NBSP}€` };
}

/** 49 -> "49 €", 49.5 -> "49,50 €", 1299 -> "1299 €" (no-break space before the sign). */
export function eur(amount: number): string {
  return eurParts(amount).text;
}

/** Bag input is exact to hundredths of a centimetre or kilogram. */
export function measurement(hundredths: number, unit: "cm" | "kg"): string {
  return String(hundredths / 100).replace(".", ",") + NBSP + unit;
}

/** i18n_pt.eur with a plain space ("58 €"), as the pipeline writes the recheck's reasons. */
export function eurPlain(amount: number): string {
  const { amount: digits, currency } = eurParts(amount);
  return `${digits} ${currency}`;
}

/** A discount in parts: the true minus sign and the percentage. */
export interface DiscountParts {
  sign: string;       // "−"
  value: string;      // "44%"
  text: string;       // "−44%"
}

/** A whole percentage below the usual price: 44 -> {sign: "−", value: "44%", text: "−44%"}. */
function percentParts(pct: number): DiscountParts {
  const value = `${pct}%`;
  return { sign: MINUS, value, text: `${MINUS}${value}` };
}

/** 0.4397 -> parts of "−44%" (rounded like the slides). */
export function discountParts(fraction: number): DiscountParts {
  return percentParts(Math.round(fraction * 100));
}

/** 0.4397 -> "−44%" (true minus sign, rounded like the slides). */
export function discount(fraction: number): string {
  return discountParts(fraction).text;
}

/** A whole percentage below the usual price: 44 -> "−44%". */
export function discountPercent(pct: number): string {
  return percentParts(pct).text;
}

function parts(iso: string): { y: number; m: number; d: number; weekday: number } {
  const [y, m, d] = iso.split("-").map(Number);
  return { y, m, d, weekday: weekday(iso) };
}

/** "2026-11-06" -> "sex, 6 nov". */
export function shortDate(iso: string): string {
  const { m, d, weekday } = parts(iso);
  return `${WEEKDAYS_SHORT[weekday]}, ${d} ${MONTHS_SHORT[m - 1]}`;
}

/** "2026-10-07" -> "07/10/2026". */
export function numericDate(iso: string): string {
  const [y, m, d] = iso.split("-");
  return `${d}/${m}/${y}`;
}

/** "2026-10-05" -> "05/10" (Python's `%d/%m`, as the recheck's reasons print it). */
export function numericDayMonth(iso: string): string {
  const [, m, d] = iso.split("-");
  return `${d}/${m}`;
}

/** Time in UTC for the seven-day evidence table. Its calendar days are UTC too. */
export function utcTime(instant: string): string {
  return new Date(instant).toISOString().slice(11, 16);
}

/** "2026-11-06" -> "6 de novembro". */
export function dayMonth(iso: string): string {
  const { m, d } = parts(iso);
  return `${d} de ${MONTHS[m - 1]}`;
}

/** "2026-10-14" -> "14 de outubro de 2026" (e.g. when an article's facts were checked). */
export function dayMonthYear(iso: string): string {
  return `${dayMonth(iso)} de ${parts(iso).y}`;
}

/** [4, 5, 9] -> "abril, maio e setembro" (months 1-12, in the given order). */
export function monthList(months: readonly number[]): string {
  const words = months.map((m) => MONTHS[m - 1]);
  return words.length < 2 ? words.join("") : `${words.slice(0, -1).join(", ")} e ${words.at(-1)}`;
}

/** "6 a 9 de novembro","27 de novembro a 4 de dezembro"; with years when it crosses one. */
export function dateRange(start: string, end: string): string {
  const a = parts(start);
  const b = parts(end);
  if (a.y !== b.y) return `${dayMonth(start)} de ${a.y} a ${dayMonth(end)} de ${b.y}`;
  if (a.m === b.m) return `${a.d} a ${dayMonth(end)}`;
  return `${dayMonth(start)} a ${dayMonth(end)}`;
}

/** "2026-11-30" -> "segunda-feira, 30 de novembro". */
export function longDate(iso: string): string {
  return `${WEEKDAYS[parts(iso).weekday]}, ${dayMonth(iso)}`;
}

/** "2026-12-01" -> "terça-feira, 1 de dezembro de 2026". */
export function longDateYear(iso: string): string {
  return `${longDate(iso)} de ${parts(iso).y}`;
}

/** "2026-10" -> "outubro de 2026". */
export function monthYear(month: string): string {
  const [y, m] = month.split("-");
  return `${MONTHS[Number(m) - 1]} de ${y}`;
}

/** "2026-12" or "2026-12-09" -> "dezembro". */
export function monthName(iso: string): string {
  return MONTHS[Number(iso.split("-")[1]) - 1];
}

const LISBON = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Europe/Lisbon",
  year: "numeric", month: "2-digit", day: "2-digit",
  hour: "2-digit", minute: "2-digit", hourCycle: "h23",
});

/** Time elapsed before `now`. Same thresholds as i18n_pt.time_ago, even with clock skew. */
export function timeAgo(utc: string, now: Date): string {
  const minutes = Math.max(0, Math.floor((now.getTime() - Date.parse(utc)) / 60_000));
  if (minutes === 0) return "há menos de 1 min";
  if (minutes < 60) return `há ${minutes} min`;
  const hours = Math.floor(minutes / 60);
  if (hours < 48 && minutes % 60 === 0) return `há ${hours} h`;
  if (hours < 48) return `há ${hours} h ${String(minutes % 60).padStart(2, "0")}`;
  return `há ${Math.floor(hours / 24)} dias`;
}

/** When a traveller found a price (D59): the exact Lisbon time when it is known
 * ("01/11/2026 às 13:05"), else the day ("01/11/2026"), else null. The build never writes a
 * relative time: "há 2 h" is added in the browser by src/lib/found-ago.ts. */
export function foundAt(foundAtUtc: string | null | undefined, foundDate: string | null): string | null {
  if (foundAtUtc) return lisbonTimestamp(foundAtUtc);
  return foundDate ? numericDate(foundDate) : null;
}

/** The words before the time a price was found (D70): a traveller found a partner's price; an
 * airline's own price carries the airline's own update time. */
export function foundBy(own: boolean, airline: string | null): string {
  return own ? `Preço publicado pela ${airline ?? "companhia aérea"} a` : "Encontrado por um viajante a";
}

/** UTC instant -> "12/10/2026 às 22:17" in Lisbon time. */
export function lisbonTimestamp(utc: string): string {
  const p = Object.fromEntries(LISBON.formatToParts(new Date(utc)).map((x) => [x.type, x.value]));
  return `${p.day}/${p.month}/${p.year} às ${p.hour}:${p.minute}`;
}

/** The first whole Lisbon minute at or after a UTC instant: a time to come back at is never too
 * early (i18n_pt.lisbon_from). */
export function lisbonFrom(utc: Date): string {
  return lisbonTimestamp(new Date(utc.getTime() + 59_999).toISOString());
}

/** The definite article a place name takes in a sentence (origins.json and, D66,
 * destinations.json `article`): "o" Porto, "a" Madeira, "as" Maldivas; null or absent: none. */
export type PlaceArticle = "o" | "a" | "os" | "as" | null | undefined;
export interface NamedPlace { name: string; article?: PlaceArticle | string | null }
export type Preposition = "de" | "em" | "para" | "desde" | "a partir de";

const CONTRACTED: Record<"de" | "em", Record<"o" | "a" | "os" | "as", string>> = {
  de: { o: "do", a: "da", os: "dos", as: "das" },
  em: { o: "no", a: "na", os: "nos", as: "nas" },
};

/** A preposition and a place, contracted the pt-PT way (D66): ("em", Madeira, "a") -> "na Madeira",
 * ("de", Porto, "o") -> "do Porto", ("para", Maldivas, "as") -> "para as Maldivas",
 * ("a partir de", Porto, "o") -> "a partir do Porto", ("em", Lisboa) -> "em Lisboa". */
export function atPlace(prep: Preposition, place: NamedPlace): string {
  const article = place.article as PlaceArticle;
  if (!article) return `${prep} ${place.name}`;
  if (prep === "de" || prep === "em") return `${CONTRACTED[prep][article]} ${place.name}`;
  if (prep === "a partir de") return `a partir ${CONTRACTED.de[article]} ${place.name}`;
  return `${prep} ${article} ${place.name}`;
}

/** A place with its article and no preposition: "a Madeira", "Lisboa". */
export function placeName(place: NamedPlace): string {
  return place.article ? `${place.article} ${place.name}` : place.name;
}

/** "a, b e c" (pt-PT: "e" before the last item, no comma before it). */
export function listJoin(items: readonly string[]): string {
  return items.length < 2 ? items.join("") : `${items.slice(0, -1).join(", ")} e ${items.at(-1)}`;
}

/** A preposition and a list of places (D66): "desde a Madeira e a Terceira", "para Lisboa e o
 * Porto"; with "de" / "em" every place takes the contracted preposition ("de Lisboa e do Porto"). */
export function atPlaces(prep: Preposition, places: readonly NamedPlace[]): string {
  if (places.length === 0) return "";
  if (prep === "de" || prep === "em") return listJoin(places.map((p) => atPlace(prep, p)));
  const [first, ...rest] = places;
  return listJoin([atPlace(prep, first), ...rest.map(placeName)]);
}

/** "Desde o Porto": a sentence's first word. */
export function capitalized(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** ("Porto", "o") -> "desde o Porto", ("Lisboa", null) -> "desde Lisboa" (origins.json article). */
export function fromPlace(name: string, article?: string | null): string {
  return atPlace("desde", { name, article });
}

/** A ponte page's title: "Ponte de 1 de dezembro desde o Porto". */
export function ponteTitle(ponteName: string, origin: { name: string; article?: string | null }): string {
  return `${ponteName} ${fromPlace(origin.name, origin.article)}`;
}

/** A school break's name with its year and network (D61): "Férias de Natal 2026 (Madeira)". */
export function schoolHolidayName(name: string, start: string, networkName: string): string {
  return `${name} ${start.slice(0, 4)} (${networkName})`;
}

/** A school break page's title: "Férias de Natal 2026 (Madeira) desde Lisboa". */
export function schoolHolidayTitle(name: string, start: string, networkName: string,
  origin: { name: string; article?: string | null }): string {
  return `${schoolHolidayName(name, start, networkName)} ${fromPlace(origin.name, origin.article)}`;
}

/** 141591 -> "141 591": pt-PT groups thousands with a space (no-break). For counts such as
 * passengers (D45), never for prices: a price is `eur`, with its sign. */
export function integer(n: number): string {
  const digits = String(Math.round(Math.abs(n)));
  const grouped = digits.replace(/\B(?=(\d{3})+(?!\d))/g, NBSP);
  return n < 0 ? `${MINUS}${grouped}` : grouped;
}

/** The review pages' line (#79, D56): "Destas promoções (Ryanair, confiança média), 83%
 * desapareceram em 24 h (últimos 14 dias, 342)". The same rule as `i18n_pt.survival_line`: a rate
 * and a count, never a price. */
export function survivalText(sourceLabel: string, confidencePt: string | null, gonePct: number,
  days: number, n: number): string {
  const group = confidencePt ? `${sourceLabel}, confiança ${confidencePt}` : sourceLabel;
  return `Destas promoções (${group}), ${gonePct}% desapareceram em 24 h (últimos ${days} dias, ${integer(n)})`;
}

/** The live promotion pages' line (#79, D56, `promotions.json` `outcomes`): "Das últimas 36
 * promoções aprovadas, 28% ainda estavam ativas 24 horas depois." Track expiry, not seat inventory: a
 * rate, a count and hours, never a price, no countdown. */
export function publishedText(approvedN: number, stillValidPct: number, hours: number): string {
  return `Das últimas ${integer(approvedN)} promoções aprovadas, ${stillValidPct}% ainda estavam `
    + `ativas ${hours} horas depois.`;
}

/** The price verdict's words (D58, src/lib/price-insight.ts): ("baixo", "2026-12") →
 * "Preço baixo para dezembro"; without the month (D68: a row under that month's own heading)
 * "Preço baixo". */
export function priceVerdict(verdict: "baixo" | "habitual" | "alto", month?: string): string {
  return month ? `Preço ${verdict} para ${monthName(month)}` : `Preço ${verdict}`;
}

/** (1, "noite", "noites") -> "1 noite"; 0 and 2+ take the plural. */
export function count(n: number, singular: string, plural: string): string {
  return `${n} ${n === 1 ? singular : plural}`;
}

export function nights(n: number): string {
  return count(n, "noite", "noites");
}

/** Departure times as quoted, distinct from the UTC capture and price update times. */
export function flightTimes(times?: DepartureTimes): string | null {
  return times ? `Ida às ${times[0]} · Volta às ${times[1]}` : null;
}

/** The baggage line (D43): true -> "com mala de porão incluída", false -> "sem mala de porão"
 * (`ownFare`, an airline's own basic fare, D81: also the one small bag it does include);
 * unknown (null or absent) -> null, so the page prints no line rather than guessing. Same words
 * as the pipeline's i18n_pt.BAGGAGE (captions and slides). */
export function baggageText(baggage: boolean | null | undefined, ownFare = false): string | null {
  if (baggage == null) return null;
  if (baggage) return "com mala de porão incluída";
  return ownFare ? "sem mala de porão, só uma mala pequena debaixo do banco" : "sem mala de porão";
}

/** A trip's stops (the most in either direction): 0 -> "voos diretos", 1 -> "1 escala"; unknown
 * (null) -> null, so the page says nothing rather than guessing. */
export function stopsText(stops: number | null): string | null {
  if (stops == null) return null;
  return stops === 0 ? "voos diretos" : count(stops, "escala", "escalas");
}
