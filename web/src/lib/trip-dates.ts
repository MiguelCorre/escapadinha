// A trip's dates and nights as HTML that breaks only between them, never inside a date
// ("qua, 16 / dez" on a phone). One owner for the pages (TripDates.astro) and the rows the
// explorer's island draws (low-prices.ts); the words come from format.ts. Browser-safe.
import { daysBetween } from "./dates";
import { nights, shortDate } from "./format";

const nowrap = (text: string, extra = "") => `<span class="whitespace-nowrap${extra}">${text}</span>`;

/** `dates`: "dom, 13 dez → qua, 16 dez"; `nights`: "3 noites", nothing where a list does not
 * say them. Both are format.ts output: letters, digits, commas and the arrow. */
export function tripDatesHtml(dates: string, nights?: string): string {
  const parts = dates.split(" → ");
  const legs = parts.map((p, i) => nowrap(i < parts.length - 1 ? `${p} →` : p)).join(" ");
  return nights ? `${legs} ${nowrap(`· ${nights}`, " font-normal text-muted")}` : legs;
}

/** Rebuild the text from ISO days. Never interpolate markup or a pre-rendered summary from the page. */
export function calendarTripHtml(dep: string, ret: string): string {
  const dates = `${shortDate(dep)} → ${shortDate(ret)}`;
  return '<span class="sr-only">Partida e regresso </span>' + tripDatesHtml(dates, nights(daysBetween(dep, ret)));
}
