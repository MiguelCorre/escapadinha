# How fast we see a price move, and how often we know the baggage (2026-12-25)

Question (Miguel): are the prices right, do we say whether baggage is included, and do we see a
drop early enough for a visitor to buy? Decision: D81.

Read-only on a copy of the bucket's database, generation 3084 (2026-12-25 17:20), and the run
archives. "14 days" is the last fourteen before that.

## Rhythm of the Ryanair source

| Measure | Value |
|---|---|
| Time between two questions about one (airport pair, month) | median 15.5 h, p90 17 h |
| Pair-months in the rotation | 591 |
| Requests without a single fare | 42 % of 13 440 |
| Drops seen in 14 days | 34 762 |
| Time since the trip was last seen at its old price, at a drop | median 16.0 h, p90 18.5 h |
| Ryanair promotions, 45 days | 88 gone, half within 18.5 h, 67 % within 24 h |
| Cache promotions, 45 days | 9 gone, 3 contradicted by the probe |

The interval between questions is as long as half of the promotions live: a drop could be found
when it was nearly over.

## What the fare finder accepts

Live requests on 2026-12-25 with the site's user-agent, one at a time.

- `arrivalAirportIataCodes=STN,CPH,AGP` returns the same fares per airport as three requests
  (OPO, February: the three airports; OPO and LIS, April: STN, AGP).
- 24 airports came in one page. A list of 32 codes returned 574 fares in one page.
- Airports of the list without a fare in the answer (BRU, CIA, EIN, LTN, NAP, NTE) had none when
  asked alone.
- Without a list the answer is cut at 18 destinations; `pageNumber` gives the next page.
  `offset`, `page` and `nextPage` are ignored; `limit` of 32 or more is a 400.

With groups of up to 24 airports the rotation is an estimated 60 to 75 tasks instead of 591, about
2 h at 20 requests a run. **This is an estimate**: the first production runs' "tasks in rotation"
line gives the real one.

## Baggage

Offers seen in the last 24 h whose baggage was unknown:

| Source | All offers | Cheapest of each route |
|---|---|---|
| Ryanair | 6 587 of 6 587 | 109 of 109 |
| Aviasales cache | 1 543 of 1 568 | 153 of 161 |

Ryanair publishes the answer: "All our fares include one small personal bag which can be brought
on board" (40 x 30 x 20 cm, under the seat); cabin and checked bags are paid options
([bag policy](https://help.ryanair.com/hc/en-gb/articles/12888036565521-Ryanair-s-Bag-Policy),
read 2026-12-25). The cache's comes from the GraphQL match (D43), which asked only about
candidates and low prices.

## The probe

- `backtest_detector.py --preset probe`: 41 cache deals, 25 compared. The production rule (D65)
  fires on 8: 4 confirmed stale, 4 unconfirmed, no known false positive, none on 250 Ryanair
  controls. It catches 5 of the 15 deals known stale, a median 11 h before the recheck. No change.
- Google Flights gave a price in 1 of 200 searches on 2026-12-21 and 22 (the runs with results since
  2026-12-10); Kayak answered all 200. Share of searches that pass each step:

| Period | Searches | Outbound list | Return list | Booking options | Priced |
|---|---|---|---|---|---|
| 26-31 Oct | 1240 | 82 % | 91 % | 91 % | 68 % |
| 1-19 Nov | 5200 | 79 % | 87 % | 89 % | 61 % |
| 20-29 Nov | 1420 | 66 % | 72 % | 77 % | 36 % |
| 3-9 Dec | 1550 | 58 % | 68 % | 77 % | 30 % |
| 21-22 Dec | 200 | 64 % | 13 % | 6 % (1 of 16) | 0.5 % |

  The probe's code did not change in the period. The records do not say what the page showed, so
  the cause is open: Google not serving the later lists, or a changed page. D81 keeps the page's
  text from now on. The rule needs both engines, so it can hardly fire meanwhile.
