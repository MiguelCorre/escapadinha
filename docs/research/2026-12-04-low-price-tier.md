# Why does the site show so few low prices? (2026-12-04)

*A read-only measurement on three of the bucket's daily backups (2026-11-20, 2026-11-27,
2026-12-04), each opened read-only and copied into memory (`backtest.open_copy`). No API call,
no change to the bucket or to `data/escapadinha.db`. Every number below is the output of
`scripts/low_price_funnel.py <copy.db>`; rerun it to update them. `now` is each copy's last
collection run (about 23:54 UTC the evening before), never the wall clock.*

## Question

On 2026-12-04 the live site listed 7 low-price rows, to 5 destinations, all from Lisboa and
Porto. Faro, Madeira, Ponta Delgada and Terceira had none, so the explorer, the ponte pages and
the home page's "Preços baixos por partida" (D67) were almost empty for them. deferias.pt shows
many deals at any time. Which rule keeps our list short: the threshold (`low_threshold` 0.15),
the freshness window (`max_offer_age_days` 3), the maturity gate (`min_baseline_days` 7,
`min_dates_per_day` 2, `low_confidence` medium), or the exclusion of the airlines' own offers
from the rows (D47)? And can one of them be widened without showing prices that are not low?

## Method

The script repeats the export's own computation (`site_data.build_export`: the newest offers
of every route-month from `pipeline.latest_offers`, the comparison sources left out, then
`detector.low_prices` per active route with the route's rules) and counts the routes at each
gate. For the variants it changes one value of the detector's config and counts the rows and
the destinations again. A "destination" is a route with at least one low price.

## Result 1: the gate that stops a route

Copy of 2026-12-04 (last collection run 6903), active routes per origin:

| origin | routes | no offer in the latest prices | offers, none within the route's rules | none fresh (3 days) | fresh offers | of which no mature month | of which a mature month |
|---|---|---|---|---|---|---|---|
| LIS | 91 | 16 | 1 | 6 | 68 | 27 | 41 |
| OPO | 87 | 29 | 5 | 8 | 45 | 15 | 30 |
| FAO | 23 | 14 | 0 | 1 | 8 | 3 | 5 |
| FNC | 11 | 5 | 0 | 1 | 5 | 4 | 1 |
| PDL | 4 | 3 | 0 | 0 | 1 | 1 | 0 |
| TER | 2 | 2 | 0 | 0 | 0 | 0 | 0 |
| all | 218 | 69 | 6 | 16 | 127 | 50 | 77 |

The 77 routes with a fresh offer in a mature month, by their best discount against the month's
typical low:

| best discount | 15 % or more | 10 to 15 % | 5 to 10 % | 0 to 5 % | above the typical low |
|---|---|---|---|---|---|
| routes (2026-12-04) | 6 | 3 | 2 | 3 | 63 |
| routes (2026-11-27, of 78) | 9 | 2 | 4 | 2 | 61 |
| routes (2026-11-20, of 78) | 6 | 4 | 4 | 2 | 62 |

The fresh, eligible offers themselves on 2026-12-04: 540 above their month's typical low, 117
in a month whose typical low is immature, 102 in a month with no typical low, 75 at or below it
(39 of them 15 % or more below).

**Reading.** On all three days about four routes in five that the detector can judge have
their best current price *above* the typical low. That is what a typical low is: the median of
the daily lows, so a current price is under it about half the time and 15 % under it rarely.
The list is short because few prices are low, not because a gate hides them.

The islands' origins are a supply problem, not a rule problem: 24 of the 40 active routes from
Faro, Madeira, Ponta Delgada and Terceira have no offer at all in the cache's latest prices,
and only 6 have a fresh offer in a mature month.

## Result 2: the variants

Low-price rows / destinations with one, as exported (partner sources only):

| variant | 2026-11-20 | 2026-11-27 | 2026-12-04 | from FAO, FNC, PDL, TER |
|---|---|---|---|---|
| today's rule | 6 / 3 | 12 / 9 | 7 / 5 | 0 on every day |
| `low_threshold` 0.10 | 11 / 7 | 21 / 11 | 15 / 8 | 0 |
| `low_threshold` 0.05 | 17 / 11 | 34 / 15 | 23 / 11 | 0 |
| `min_dates_per_day` 1 | 21 / 17 | 40 / 20 | 36 / 19 | 0 |
| with the airlines' own offers (D47) | 32 / 6 | 40 / 9 | 39 / 6 | 1 destination on one day |

Only on 2026-12-04:

| variant | rows / destinations |
|---|---|
| `max_offer_age_days` 5 | 9 / 4 |
| `max_offer_age_days` 7 | 21 / 5 |
| `min_baseline_days` 5 | 8 / 6 |
| `low_threshold` 0.10 and `max_offer_age_days` 7 | 29 / 7 |

- **The threshold.** At 10 % the list gains 2 to 4 destinations, all from Lisboa and Porto. A
  price 10 % under the median of the daily lows is inside a route's ordinary day-to-day
  movement (D44: the median route-month has a coefficient of variation of 0.20). Calling it
  "low" would weaken the word, for three more rows.
- **The freshness window.** A longer window adds rows on the same routes (dates), and its
  prices are older, so more of them are gone. It is also the promotions' window (one value):
  not a change to make for the list's length.
- **The maturity gate.** `min_dates_per_day` 1 is the one variant that triples the
  destinations, and it is the rule D40 added on purpose: a day that saw one departure date is
  three times as likely to be a high outlier, which makes the typical low too high and every
  price look low. Not a candidate.
- **The airlines' own offers.** Ryanair's fares are most of the low offers (32 of 39 on
  2026-12-04), but they sit on routes that already have a row: one more destination on one of
  the three days. They would add dates, not places, and the rows need a link kind first (D47).

No variant gives a single row to Faro, Madeira, Ponta Delgada or Terceira.

## Recommendation

1. **Keep the low-price rules as they are.** No variant adds enough to pay for what it gives
   up, and none helps the four origins that have nothing.
2. **Show the prices of now, said as such.** The contract already carries, for every active
   route, the cheapest fresh offer per departure day (`routes.json` `calendar`): 127 routes on
   2026-12-04, against 5 with a low price. A page per origin that lists them by departure
   month, the cheapest first, with the verdict "baixo / habitual / alto" where the month can
   judge (D58), answers "where can I go in February, and for how much" without calling an
   ordinary price a deal. This is D68.
3. **Later, if the list of dates matters:** teach a low-price row its link kind so the
   airlines' own offers can join (D47). It adds dates on routes already listed.
4. **The islands need supply, not rules:** 24 of their 40 routes have no cached offer. The
   airline source's hot list (D47) and the daily pass (D42) are where that would change.
