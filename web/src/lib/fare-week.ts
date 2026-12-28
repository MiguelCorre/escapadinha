import type { PriceDrop } from "./contract";
import { daysBetween } from "./dates";

/** No interpolation or truncated scale. Each bar starts at zero and retains its receipt.
 * The reference is seven complete UTC days. The current price is a later observation,
 * separate from that series, even when it was first found yesterday. */
export function fareWeek(drop: PriceDrop) {
  const { week, previous, current } = drop;
  if (!week) return [];
  const recorded = week.flatMap(({ quote }) => quote ? [quote] : []);
  const prices = recorded.map((q) => q.price);
  if (week.length !== 7 || recorded.length < drop.days || drop.days < 3
      || week.some(({ day, quote }, i) => daysBetween(week[0].day, day) !== i
        || (quote && !quote.seen_at.startsWith(day + "T")))
      || Math.min(...prices) !== previous.price || current.price >= previous.price
      || !recorded.some((q) => q.obs === previous.obs && q.price === previous.price
        && q.seen_at === (drop.previous_seen_at ?? previous.fetched_at))) {
    throw new Error(`Invalid reference week for observation ${current.obs}`);
  }
  const peak = Math.max(...prices);
  return [...week, { day: null, quote: { obs: current.obs, price: current.price, seen_at: drop.seen_at } }]
    .map(({ day, quote }) => ({ day, quote, width: quote ? 100 * quote.price / peak : null }));
}
