import type { CalendarDay, DepartureTimes } from "./contract";
import { addDays } from "./dates";

interface Alternative {
  obs: number;
  percent: number;
}

// D107. Cross-date comparisons of the same length and advertised terms.
// Never describe these as a historical price drop on either trip.
function comparable(day: CalendarDay): day is CalendarDay & { times: DepartureTimes } {
  return !!day.airline_link && !day.partner_link && !!day.airline && !!day.arrival_airport
    && day.stops === 0 && typeof day.baggage === "boolean"
    && day.times?.length === 2 && day.times.every(t => /^(?:[01]\d|2[0-3]):[0-5]\d$/.test(t))
    && Number.isFinite(day.price) && day.price > 0;
}

/** One route, one fare per departure. Try both weeks even across a month
 * or year boundary. On a tie prefer the later departure for more lead time. */
export function alternativeWeeks(calendar: CalendarDay[]): Map<number, Alternative> {
  const available = calendar.filter(comparable);
  const byDate = new Map(available.map(day => [day.dep, day]));
  const result = new Map<number, Alternative>();
  for (const day of available) {
    const original = Math.round(day.price * 100);
    let cheapest = original;
    for (const shift of [7, -7]) {
      const other = byDate.get(addDays(day.dep, shift));
      if (!other || other.obs === day.obs || other.ret !== addDays(day.ret, shift)
          || day.airline !== other.airline || day.arrival_airport !== other.arrival_airport
          || day.baggage !== other.baggage || day.times[0] !== other.times[0]
          || day.times[1] !== other.times[1]) continue;
      const price = Math.round(other.price * 100);
      const saving = original - price;
      if (price > 0 && price < cheapest && saving >= 500 && saving * 10 >= original) {
        result.set(day.obs, { obs: other.obs, percent: Math.floor(100 * saving / original) });
        cheapest = price;
      }
    }
  }
  return result;
}
