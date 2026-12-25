# Can Kayak alone take a stale promotion down? (2026-12-25)

Question: Google Flights stopped answering (D82), so the D65 rule could not fire. Is Kayak alone
right often enough? Decision: D83.

Read-only on a copy of the bucket's database (last run 10097, 2026-12-25 20:49 UTC), code of
`master` at `1e186f6`. Kayak readings since 2026-10-26. 41 cache deals, 25 compared with the probe
while open. The preset had no Kayak-only mode then: computed with `recheck.contradicting` and the
preset's truth rules; for both engines that gives the preset's own deals. "Too early" = more than
1 h before Ryanair itself changed the price.

## Engines, at 10 % and 5 EUR, 12 h, same airport

| | Both | Kayak | Google Flights |
|---|---|---|---|
| Cache deals it could judge | 18 | 20 | 23 |
| Fires | 8 | 9 | 9 |
| Confirmed stale / unconfirmed | 4 / 4 | 5 / 4 | 4 / 5 |
| Known false positives | 0 | 0 | 0 |
| Of the 15 known stale deals | 5 | 6 | 6 |
| Median hours before the expiry | 11 | 12 | 21.5 |
| Ryanair controls taken down too early | 0 of 155 | 4 of 183 | 1 of 222 |

## Kayak alone, by margin

| Margin | Fires | Confirmed | Unconfirmed | Of 15 | Hours early | Too early, of 183 |
|---|---|---|---|---|---|---|
| 5 %, 5 EUR | 9 | 5 | 4 | 6 | 12 | 5 |
| 10 %, 5 EUR | 9 | 5 | 4 | 6 | 12 | 4 |
| **10 %, 10 EUR** | **8** | **4** | **4** | **5** | **13.7** | **0** |
| 10 %, 15 EUR | 7 | 3 | 4 | 4 | 12 | 0 |
| 15 %, 5 EUR | 9 | 5 | 4 | 6 | 12 | 2 |
| 15 %, 10 EUR | 8 | 4 | 4 | 5 | 13.7 | 0 |
| 20 %, 5 EUR | 7 | 3 | 4 | 4 | 12 | 1 |
| 20 %, 10 EUR | 7 | 3 | 4 | 4 | 12 | 0 |

A maximum age of 6, 24 or 48 h changes nothing (at 10 %, 5 EUR). Kayak alone at 10 EUR catches deal
459 and misses 283 (the weakest proof) against the old rule; 163, 408, 412 and 417 are in both.

The 4 controls taken down too early at 5 EUR (456, 481, 510, 512) had Kayak 6 to 9 EUR above; in
three the next search, within the hour, was back within 1 EUR of the promotion.

The 4 unconfirmed fires (412, 415, 460, 461) also fire with both engines: the cache did not find
those trips at that price again.

## Kayak against Ryanair's own price, same trip and airport

| | Within 6 h | Within 1 h |
|---|---|---|
| Pairs | 1228 | 294 |
| Median | -0.12 EUR | +0.02 EUR |
| p10 / p90 | -5.98 / +3.02 EUR | -2.98 / +2.58 EUR |
| Above 10 % and 5 EUR | 44 (3.6 %) | 7 (2.4 %) |
| Above 10 % and 10 EUR | 7 (0.6 %) | 0 |

## Limits

0 of 183 still allows a true rate of about 1.6 %. The controls are Ryanair only. The cache sample is
small. The rule now depends on one site, which has paused the probe before ("press and hold").
