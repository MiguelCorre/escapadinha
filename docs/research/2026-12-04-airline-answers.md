# The airline's answers the site did not read (2026-12-04)

Question: Faro has 23 active routes and Ryanair flies most of them, yet its prices-by-month
page (D68) listed 9 rows. Where do the prices go?

Measured with `scripts/airline_answers.py <copy.db>` (read-only, `backtest.open_copy`, the
export's own computation) on the bucket's daily backups of 2026-11-20, 2026-11-27 and
2026-12-04. Decision: D69.

## Cause

The export read `pipeline.latest_offers`: the offers of the latest collection run or later.
That is right for the cache, which is asked for every route on every run: an offer the latest
run did not return was replaced. It is wrong for an airline source (D47). The airline step
asks 20 (airport pair, month) tasks a run, in rotation, so the latest run holds about 20 of
the 317 pair-months Ryanair answers. The other answers, at most 13 to 15 hours old, were in
the database and were left out of every route's cheapest price and calendar.

The rotation, on the three copies: 316 to 319 pair-months answered in three days; the newest
answer of a pair-month is 5 to 9 hours old at the median, 12 to 15 hours at the 90th
percentile; all but one were answered within 24 hours.

## Effect on the calendars (cheapest fresh offer per departure day)

| Copy | Reading | Routes with a price | Route-months | Calendar days |
|---|---|---|---|---|
| 2026-11-20 | latest run only | 132 | 298 | 845 |
| 2026-11-20 | newest answer per pair-month | 169 | 470 | 4706 |
| 2026-11-27 | latest run only | 121 | 280 | 882 |
| 2026-11-27 | newest answer per pair-month | 161 | 467 | 4303 |
| 2026-12-04 | latest run only | 127 | 264 | 739 |
| 2026-12-04 | newest answer per pair-month | 172 | 456 | 5480 |

Per origin on 2026-12-04 (routes with a price, route-months): Lisboa 68 → 73, 153 → 189;
Porto 45 → 71, 93 → 195; Faro 8 → 19, 11 → 55; Madeira 5 → 8, 6 → 16; Ponta Delgada and
Terceira unchanged (Ryanair does not fly from them; the cache has 1 route and none).

## Effect on the low prices

The low-price rule (D24) is unchanged. Destinations with a low price, all origins:

| Copy | Partner rows only (today's rows) | With the airline's own offers as rows |
|---|---|---|
| 2026-11-20 | 3 | 26 (Porto 16, Lisboa 7, Faro 2, Madeira 1) |
| 2026-11-27 | 9 | 22 (Lisboa 11, Porto 8, Faro 2, Madeira 1) |
| 2026-12-04 | 5 | 31 (Porto 18, Lisboa 10, Faro 3) |

The note of the same day (`2026-12-04-low-price-tier.md`) said the airline's offers "add only
dates". That was measured on the latest run's offers, so it saw 20 pair-months of 317. On
every pair-month's newest answer the airline's offers add destinations: 13 to 26 more.

## What D69 does, and what it leaves

- `pipeline.latest_offers` adds, for each airline source, the newest answer of every
  pair-month within `airlines.<source>.answer_hours` (24): `db.newest_answers`. The window
  bounds a paused source and a pair-month whose newest answer was empty.
- The partner's low-price rows are computed without the airline's offers, so a cheaper
  airline offer of the same dates does not take a partner row away.
- Not changed: detection (it reads the run's own offers), the recheck, the typical low, the
  freshness rule (`is_fresh` reads the day the price was found: for an airline offer its
  `priceUpdated`), the low-price thresholds.
- The airline's own offers as low-price rows need a link kind on the row (D47): a separate
  change, measured here.
