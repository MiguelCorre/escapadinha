# Escapadinha

**Ponto Nómada** helps travellers in Portugal compare round trips from Lisbon, Porto, Faro,
Madeira, Ponta Delgada and Terceira. Escapadinha is the project and CLI name. The pipeline
keeps fare history and produces the static site at [pontonomada.pt](https://pontonomada.pt/).
The site combines calendar dates, measured price drops, promotions, destination guides and
practical travel advice in European Portuguese. Coverage varies by origin and source.

The [December audit](docs/research/2026-12-27-auditoria-ponto-nomada.md) records the data
sample, benchmark, changes, uncertainties and release checks. **Both social publishers are
paused in config.**

## Local checks and exports

These commands use a database copy or a complete local build. They do not publish anything,
request new tracking links or change the remote database.

```bash
uv run python scripts/audit_flights.py <copy.db> --days 30
uv run python scripts/backtest_drops.py <copy.db> --days 14
uv run python scripts/export_reading.py --site web/dist --output output/pdf/guias-de-bolso.zip
```

The A5 reading archive uses the same article print styles as the website. It requires a
non-fixture build with its photos and the Playwright Chromium browser.

**Integrity rule:** every price shown comes from a stored API observation (`price_observations`)
with its source, first `fetched_at` timestamp and the day a traveller found it (`found_date`).
The verbatim API responses of each run are archived as one gzip JSON object (`fetch_runs.archive_key`).
Nothing is estimated or invented. Each rendered deal carries a `meta.json` pointing back to that
row, its first run and the archive object: price → deal → observation → run → raw payload.

## Pipeline

```
Travelpayouts catalogues ──routes discover──▶ routes table (monthly; dormant after 30 days without prices)
Eurostat avia_par_pt ─────┘ (passengers per route-month: page order, far-month pass, thin-route notes, D45)
                                                   │ active routes
Travelpayouts API ──collect──▶ SQLite (price_observations, one row per offer)  (market=pt, every 30 min; months 4–6 once a day, D42)
                       └──────▶ data/objects/archive/runs/<run>.json.gz (raw responses)
                                   │
                               recheck  open deals: same trip still ≤ price, fresh, direct?
                                   │            no → status expired + EXPIRADO.txt
                                detect  two tiers vs the month's typical low (D24, D44):
                                   │      low price  ≥15% below          → route pages (no review)
                                   │      candidate  ≥30% and ≥15 € below, and a new low → a deal for review
                                   │    then the queue again (D40): still a candidate today?
                                   │            no → status expired + EXPIRADO.txt
                                   │    then the probe (D65): both engines saw a cache deal's trip clearly dearer?
                                   │            yes → status expired (contradicted) + EXPIRADO.txt
                                enrich  GraphQL API, same cache (D43): checked bag? which agency?
                                   │      matched by the link's t= token; no match → unknown, no line
                                   ▼
                              deals (status: new)
                                   │
                         render deals ──▶ output/<date>/deal-LIS-LON-12/
                                            slide_01..03.png · caption.txt · meta.json
```

| Module | Role |
|---|---|
| `collector/` | `TravelpayoutsSource` (v3 `prices_for_dates`, rate-limited; asked with the route's rules, `direct=true` on nonstop-only routes), `plan.py` (pure: which route-months a run asks for, the day's pass, D42, narrowed to the busiest routes by demand, D45), `runner.collect` (runs a plan), `catalogue.py` (discovery downloads), `eurostat.py` (the demand dataset, D45), `graphql.py` (GraphQL `prices_round_trip` client + pure offer match, enrichment only, D43) |
| `discovery.py` | Pure: catalogues + supplements → direct routes with kind and pt-PT name |
| `demand.py` | Pure: Eurostat `avia_par_pt` JSON-stat → passengers per route-month (ICAO → IATA → city), the last twelve months and their mean, `rank_routes` (D45); `collector/eurostat.py` fetches and archives it |
| `routes.py` | Routes as data: `sync` (config → `routes` table), `apply_discovery`, `mark_dormant`, `active_routes`, effective rules per route |
| `storage/` | `schema.sql` + plain-SQL repository functions in `db.py`; `objects.py`/`s3.py` (object store: local dir or R2); `sync.py` (database pull/push, run lock, daily backups); `mirror.py` (photos and rendered slides in the store) |
| `run_path.py` | Fast or full path for a run: fingerprint of what the site shows, stored after each full path (D25) |
| `detector.py` | Pure functions: `baseline`, `confidence`, `evaluate` (threshold, euro floor, new low, D44), `low_prices`, `detect_route`, `detect` (both tiers) |
| `backtest.py` | The detector backtest (D44): replay of the stored runs on a read-only copy with several rule sets, failed cycles and re-entries included (D112); `scripts/backtest_detector.py` runs it |
| `outcomes.py` | Pure: promotion outcomes (D56): the expiry kinds, and the survival report (share gone within 2/6/24/48 h of detection and of approval, censored, by source, confidence, approver, lead time, found age, route kind and date breadth); `escapadinha outcomes` runs it |
| `photos.py` | Pixabay search + download, credit stored in `photos` |
| `renderer/` | Jinja HTML/CSS → Playwright Chromium → PNG; `tokens.py` = design-system tokens |
| `captions/` | pt-PT caption templates (price, dates, timestamp, disclosure) and the WhatsApp text |
| `posting.py` | Posting queue rules (D32): pure daily-slot allocation, re-verification verdict, the publisher protocol (dry run) |
| `instagram.py` | Instagram publisher (D36): Graph API carousel + story, error mapping, token refresh |
| `pipeline.py` | Wires the DB to each step; `cli.py` exposes them |
| `site_data.py` | Website data contract v1: JSON export for the Astro site + fixtures (`contract/site/v1/`) |
| `website/` | `astro.py` (`site build`: npm, astro build, images), `routing.py` (`_redirects`/`_headers`), `deploy.py` (wrangler), `crawl.py` (`site crawl`) |

## Setup

Requirements: Windows/macOS/Linux with [uv](https://docs.astral.sh/uv/). uv installs Python 3.14.

```bash
uv sync
uv run playwright install chromium
cp .env.example .env        # then fill in the keys below
uv run escapadinha init-db
```

Keys (`.env`, never committed):

| Variable | Where |
|---|---|
| `TRAVELPAYOUTS_TOKEN` | travelpayouts.com → sign up → *Profile → API token* |
| `TRAVELPAYOUTS_MARKER` | Your partner marker (numeric). Appended to Aviasales links as `marker=` |
| `PIXABAY_API_KEY` | pixabay.com/api/docs: free key, shown on that page once you're logged in |
| `R2_ENDPOINT`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET` | Optional. Cloudflare → R2 → *Manage R2 API Tokens* (Object Read & Write on the bucket only). All four set = database and archives in R2 (see [Database in R2](#database-in-cloudflare-r2-decisions-d21)); any missing = everything stays under `data/` |
| `INSTAGRAM_ACCESS_TOKEN`, `INSTAGRAM_ACCOUNT_ID` | Optional. The Meta app's long-lived token (Instagram Login) and the professional account's id: [docs/runbooks/instagram.md](docs/runbooks/instagram.md). Both set = Instagram posts go out for real (see [Instagram](#instagram-decisions-d36)); either missing = due Instagram posts wait ("À espera do token") |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHANNEL` | Optional. The bot's token from @BotFather and the public channel's @handle (the bot is an admin allowed to post): [docs/runbooks/telegram.md](docs/runbooks/telegram.md). Both set = Telegram messages go out for real (see [Telegram](#telegram-decisions-d38)); either missing = due Telegram posts wait ("À espera do bot") |

In the Travelpayouts dashboard, join the **Aviasales** program and check under its
traffic rules that **Instagram/social media** traffic is allowed before posting.

## Running each step

```bash
uv run escapadinha routes discover         # find direct routes from the 6 airports (+ photos for new destinations, + Eurostat demand per route, D45)
uv run escapadinha routes discover --dry-run --no-photos   # show what would change, store nothing
uv run escapadinha routes list             # every route + active/dormant counts per origin (pt-PT)
uv run escapadinha collect                 # routes with prices × 3 departure months; the day's first run from 06:00 Lisbon: every active route × 6 (D42)
uv run escapadinha airlines                # Ryanair's fare finder for the hot list: open promotions' months on Ryanair first, then the rotation, up to 24 airports a request (D47, D81)
uv run escapadinha recheck                 # re-verifies open deals against the latest run, each at its own source
uv run escapadinha probe setup             # PC only (D48): the probe's own Chrome profile, consent declined once on Google Flights and Kayak
uv run escapadinha probe run               # PC only: Google Flights, then Kayak (D49), for the trips in probe/wanted.json → probe/results/ (docs/runbooks/sonda.md)
uv run escapadinha probe status            # PC only: last run, each engine's pause after a wall, results waiting for the pipeline
docker compose -f docker/probe/compose.yaml build                 # the probe's container (D50): rebuild after every git pull
docker compose -f docker/probe/compose.yaml run --rm probe run    # the same probe, Chrome for Linux on a virtual display, off the desktop
uv run escapadinha detect                  # latest run: low prices + promotion candidates per route; expires queued deals that aren't candidates today (D40)
uv run escapadinha enrich                  # latest run: baggage, selling agency and exact found time for its low prices and candidates (GraphQL, D43)
uv run escapadinha stats LIS-LON           # history size, min/max, current median
uv run escapadinha photos fetch            # one Pixabay photo per destination (cached); the pinned one when config has a pin
                                           # to swap a photo you don't like: its number in config.yaml `photos.pins` (D80)
uv run escapadinha render deals            # renders deals with status 'new' → 'rendered'
uv run escapadinha render deals --deal-id 12
uv run escapadinha render guide voos-baratos-dicas
uv run escapadinha export site-data        # website data contract v1 (JSON) → web/src/data
uv run escapadinha run                     # review events → (monthly discovery) → collect → recheck → detect → enrich → publish due posts, then render → export → site build (Astro) → deploy only if something changed → review snapshot
uv run escapadinha queue list              # upcoming posts (Instagram slots, Telegram), Lisbon time; --all adds published/cancelled; Instagram token and Telegram channel notices
uv run escapadinha queue retry 12 telegram  # a Telegram send whose answer was lost, not in the channel: back in the queue (D38)
uv run escapadinha instagram token         # PC only: the Instagram token the pipeline renewed, to copy into the secret (D36)
uv run escapadinha run --full              # the same, always with render → export → site build → deploy
uv run escapadinha store status            # R2 only: bucket database, lock, backups, local copy
uv run escapadinha store pull              # R2 only: bucket database → data/escapadinha.db
uv run escapadinha store push              # R2 only: data/escapadinha.db → bucket (takes the lock)
```

### Routes are discovered (DECISIONS D23)
`routes discover` (and `run`, when the last discovery is 30+ days old; the time is kept in the
`meta` table) builds the route list from Travelpayouts' own data, never from scraping:
- the static catalogue `data/routes.json` (airline routes; rows with `transfers: 0` departing
  LIS, OPO, FAO, FNC, PDL or TER), arrival airports mapped to city codes with
  `data/airports.json`, names from `data/pt/cities.json` (Portuguese, else English);
- two supplements with the token, because the static catalogue is years out of date: the popular
  directions per origin (`v1/city-directions`, nonstop ones only) and the nonstop fares found
  recently from each origin (`v3/prices_for_dates` with no destination, `direct=true`, one call
  per departure month). Only destinations are used; these prices are never stored;
- the curated `routes.long_haul` list (LIS and OPO).

Kind: Portugal → `domestic` ("Portugal"), Europe and North Africa → `europe`, anything else only
when it is on the long-haul list for that origin. Existing routes keep their name, kind and
rules; discovery only fills in airports and the English name. `routes.city_names` fixes
catalogue names (e.g. `HAM: Hamburgo`; the catalogue says "Finkenwerder").

**Dormancy:** after each collection that didn't fail completely, an active route with no price
seen for `dormant_after_days` (30; counted from its newest sighting, or from `discovered_at` if
it never had one) becomes `adormecida` and is not collected. The next discovery that finds it
again reactivates it; the following collection that asks for it is its probe (for a route that
never had a price, the next daily pass: a run that didn't ask for a route never puts it to
sleep): with prices it stays, without it goes back to sleep. Nothing is deleted. Excluded routes
are left alone.

**Demand (DECISIONS D45):** the same discovery fetches Eurostat's `avia_par_pt` (passengers
carried per month on each airport pair with a Portuguese airport; public API, no key; reuse
authorised with the source acknowledged, which the site's "Como funciona" page does) and gives
every stored route `demand_pax_month` (the mean of the dataset's last twelve months, a month
without a value counting 0), `demand_period` (the last of those months) and the months themselves
(`route_demand`). Partner airports are summed into our city codes (Orly + Charles de Gaulle +
Beauvais = PAR) through the provider's `airports.json`; Eurostat labels pairs by ICAO, so
`demand.ICAO_IATA` maps the codes (a partner not in it adds nothing). The dataset lags about two
years (on 2026-10-19 the latest month was 2024-12), so the request asks for `demand.since_months`
(36) of history. Routes Eurostat has no pair for (small routes are not disseminated) keep NULLs and
behave as before. The answer is archived as it came under `archive/eurostat/`; a failed fetch is
reported with the discovery's other errors and the previous figures stay. `routes discover` prints
the summary: `Procura (Eurostat avia_par_pt, dados até 2024-12): 210 de 360 rotas com passageiros
por mês, 8 sazonais; mais procuradas: LIS-LON 200 779, …`. What the figure drives: the order of
origin pages and destination hubs (price, then demand), ties in the explorer, which routes the
day's pass asks the far months (below) and the route page's notes ("Rota com pouca procura: os
preços aparecem raramente" when a route has no recent price and fewer than
`demand.thin_pax_month` (5000) passengers a month; "Rota sazonal" when months had none). A
passenger count is never a price: it has no "€" and no `data-obs`.

**Photos:** every destination of an active route gets a Pixabay photo automatically (query:
`photos.queries` override, else the English city name), at most `photos.max_per_run` (20) per
discovery or run, so ~160 destinations take eight runs. Failures are retried next time.
**To choose a photo by hand (D80)**, put its Pixabay number (the end of the photo's page URL,
`https://pixabay.com/photos/…-<number>/`) in `photos.pins`, for example `BCN: 4940349`; `null`
means that Pixabay has no true photo of the place, so it shows none. The next run after the merge
fetches the pinned photo, stores its credit and publishes it, for destinations with dormant routes
too; while a pinned photo can't be fetched, the photo there was stays and the run says so.
`photos fetch --force` on a PC is not a way to swap one: it writes that PC's database, not the
one the pipeline publishes from.
The slides and the site use the selected photo. The site keeps a 720 × 900 WebP portrait in
`photos-web/`. Each build also makes a 360 × 450 card, a 720 × 360 mobile cover and a 192 × 192
thumbnail in `website/images.py` (D79, D98). The published image and credit must agree.
A missing, unreadable or mismatched photo gets a cobalt placeholder and a line in the report.

### What a run collects: the day's pass (DECISIONS D42)
Every run asks the routes that have returned a price for the next 3 departure months
(`collector.months_ahead`). Once a Lisbon day, the first run at or after 06:00 Lisbon
(`collector.daily_pass_hour`; the very first run too, when no pass was ever recorded) is **the
day's pass**. It covers every active route and goes up to 6 months (`collector.daily_months_ahead`).
- **months 4–6** build typical lows months before departure (Christmas, Carnaval, Easter), so a
  month enters the 3-month window with 30–45 days of history instead of ~7. The cache keeps a
  found day for about 7 days. The busiest 80 routes by Eurostat passengers keep these months.
  Up to `collector.extra_deep_routes` (60) other routes also get them, ranked by distinct
  discovery days in the regular search window (at least 7 of the previous 30 days, D84).
  Without any demand data, every active route gets them.
- **routes that never returned a price** (no `last_observed_at`; 121 of 360 on 2026-10-15) are
  asked only by the pass until their first price. Open promotions always get checked.
- **airline-only routes** (D96) can wait up to `collector.empty_cache_hours` between
  complete empty checks of all near months if the airline supplied prices and the cache
  supplied none in the last 30 days. A failed month, a promotion, a new price in the
  cache or the daily pass restores the normal checks. This never delays the airline.
- **dormant domestic routes** (D103) get a separate check at the end of the daily
  pass. Up to `collector.domestic_recovery_routes` included routes (20) rotate by
  Lisbon day, near months only. The regular plan changes only after reactivation.
  A successful or partial run needs an eligible return with known source date,
  correct airports and fresh evidence. Invalid options stay in the archive.

The far month of an open promotion is asked on every run, so its recheck never waits for the pass.
The site shows each route-month's newest prices: for months 4–6, those of the latest pass (or
newer), so a run between two passes changes nothing on the site. The pass is kept in the `meta`
table (`collector.daily_pass`, Lisbon day and run id). If more than 10% of its requests failed
the next run tries again. `collect` and the Actions summary say which pass ran. Historical examples include
`daily pass: months 1–6 of 360 routes · 2160 requests` (with demand data: `daily pass: months
1–6 of 80 routes, months 1–3 of 280 routes · 1320 requests`) or `regular pass: months 1–3 of 239
routes; 121 never-seen routes wait for the daily pass · 717 requests`. When the last recorded
pass started more than 30 h ago, `run` warns after the collection, in the log and the summary:
`Warning: the last daily pass (#57, 2026-10-15) started 30 h 05 min ago, more than 30 h: …`.

**Budget:** one request per asked route and departure month. On 2026-10-13 a run was 360
routes × 3 = 1080 requests in 5 min 40 s one at a time (≈190/min, latency-bound); with
`collector.workers: 8` in flight they take ~2 min, bound by the limit. The source allows 600/min;
`collector.requests_per_minute: 550` caps it client-side. A 403 or 429 ends the pass.
Open promotions go first. On interrupted passes the next run prioritises the
least recently answered missing months. A refusal, skipped scopes or more
than 10% missing answers puts the release in degraded mode. It can still
withdraw expired fares and show valid airline evidence. It defers approvals,
new affiliate links and publishing, then marks the job failed. The first
healthy pass refreshes the site (D108, D111).
Per day at 12 runs (D42): before the daily pass 360 × 3 × 12 = 12,960 requests; with it, one pass
of 360 × 6 = 2,160 and 11 runs of 239 × 3 = 717: 10,047. It saves requests from 4 runs a day up
(4,320 → 4,311 at 4, the fallback's cadence if the scheduler Worker is down, D41). Once the
never-seen routes are dormant the far months cost about 717 requests a day of their own.
Billed runner time is ~33 min/day (GitHub rounds each job up to the minute: the pass ~5, each
regular run ~2.2, plus review-triggered runs), ≈ 1000 min/month of the 2000 free ones (D41; see
*Minutes used* below).

Output for review lives in `output/<YYYY-MM-DD>/`:
- `deal-<ORIG>-<DEST>-<id>/slide_01.png … slide_03.png`: cover, details, CTA + disclosure
- `caption.txt`: pt-PT caption, ready to paste
- `meta.json`: observation id, run id (first run that saw the price), `archive_key` (its raw
  responses), source, `fetched_at`, `found_date`, typical low, tracked `affiliate_url` (or
  `affiliate_error`), raw `booking_url`, photo credit

### Observations are stored once (DECISIONS D18)
The API returns the same cached offers run after run (at 10 routes, 6644 rows held 606 distinct
offers). An offer is identified by source, route, departure/return timestamps, airline, flight
number, price and found date. A repeat updates `last_seen_at`, `last_run_id` and `seen_count`
(once per run); `run_id` and `fetched_at` keep the first sighting. `collect` prints new vs.
repeated offers, `stats` the seen counts. "The prices of the latest run" are the offers whose
`last_run_id` is that run or later (a live check counts as a sighting). The site reads each
route-month's newest prices: the latest run's, and for the months only the day's pass asks for,
the latest pass's or later (`pipeline.latest_offers`, D42).

Raw responses leave the database: each run (including live checks) writes
`archive/runs/<run id>.json.gz` through the `ObjectStore` interface (`storage/objects.py`:
get/put/list/delete/lock). Without R2 keys the store is `data/objects/`; with them, the R2 bucket.
Upgrading from schema v6 collapses duplicates (rows with a deal keep their id), parks the old
`raw_json` values and archives them per run on the next command (`reconstructed: true`), then
VACUUMs. On the real database: 9.4 MB → 0.65 MB plus 0.8 MB of archives.

### The airlines' own fares next to the cache (DECISIONS D47)

The cache reaches us a median 12.5 h after a traveller found a fare (research 2026-10-24).
Ryanair's own fare finder (`farfnd/v4/roundTripFares`, the JSON behind ryanair.com's Fare
Finder) answers in under half a second with the cheapest round trip per departure day, live, so
right after every collection `run_airlines` asks it for a **hot list**: the months of the open
promotions on Ryanair flights first. Published drops due for a check can use a fifth
of the remaining slots by advancing their group in the ordinary rotation (D94).
The rotation covers airport pairs with direct Ryanair offers. There are at most
`airlines.ryanair.max_requests_per_run` requests in all,
including extra pages. The rotation extends from three to at most six months when whole
months fit in `rotation_tasks` (90 group-months, D84). One request asks
up to `pairs_per_request` (24) airports from one origin, with one nights range, for one month
(D81): the fares are the ones a request per airport gives. Its offers are stored like any other (`source` `ryanair`, `gate`
`Ryanair`, `found_at` = Ryanair's own `priceUpdated`, the link to ryanair.com for the dates) under
their own run row (scope `airlines`), and detection reads them with the collection's.

Separately verified airport codes in `airlines.ryanair.checked_airports` fill spare
slots in existing groups while `checked_on` is within `lookback_days` (D96).
Keep the actual arrival code, e.g. NRN for FAO-DUS. This requires a matching route
and airport in the catalogue. It never supplies a price. A fresh eligible reply
on a successful or partial run can reactivate a dormant route. The airline step
lists such routes in its summary.

The site reads every pair-month's **newest answer**, not only the latest run's (D69): the
rotation takes several runs (roughly 2–3 hours for 90 tasks at two runs an hour, longer
with rechecks or extra pages), so a
route's cheapest price and calendar use the answer each pair-month last gave, for `airlines.ryanair.answer_hours` (6) at most
(`pipeline.latest_offers`, `db.newest_answers`). `uv run python scripts/airline_answers.py
<copy.db>` measures both readings on a database copy, read-only
(`docs/research/2026-12-04-airline-answers.md`).

`/alertas/` (D72, D99) lists two independent Atom subscriptions for the whole country
and for each departure airport. `/promos/feed.xml` carries active approved promotions.
`/alertas/descidas.xml` carries automatic price comparisons on identical flights. Airport
feeds use `/partidas/<origem>/feed.xml` and `/partidas/<origem>/descidas.xml`. A drop link
includes the observations for both prices, so a saved entry can be distinguished from a
later offer on the same route. No account or email address is involved.

The home page has a route finder under its heading (D71): a departure airport and a
destination open that route's page (`web/src/lib/route-finder.ts`, `RouteFinder.astro`). It is
ours, with no price and no third party; the partner's search widget stays on route and
destination pages (D34).

Ryanair's fare finder prices its basic fare, so its offers are stored without a checked bag and
the site says "sem mala de porão, só uma mala pequena debaixo do banco" (D81, `ryanair.BAG_POLICY`).
Days older than `every_price_days` (14) keep each trip's cheapest price of the day only
(`db.thin_airline_history`): what the typical low reads, without the size.

Ryanair's own offers are low-price rows too (D70), under the same rule as the cache's (one
offer per trip, the cheapest). Such a row's button opens ryanair.com ("Ver voo na Ryanair")
and the row says "Ligação direta ao site da companhia aérea: não recebemos comissão por esta
reserva"; no partner link is made for it.

The rules (D13 as amended by D47): one plain request at a time, a user-agent that names the site,
no retries, and the first 403, 429 or challenge page stops the pass and pauses the source for
`blocked_hours` (`escapadinha airlines` prints "paused until …"). Never a step around a barrier:
Wizz Air's endpoints sit behind a WAF challenge and are not read.

A promotion from a Ryanair fare links to ryanair.com (no commission; the page shows the direct
disclosure instead of the affiliate one), is rechecked **at Ryanair only** (the price must hold
where the link goes), and lists the same trip's newest price at every other source as "Também
visto" (a comparison, never a confirmation). The review page on the phone cannot check or approve
such a deal: the automatic approval or `deal approve` on the PC do.

### The browser probe on the PC: Google Flights and Kayak as comparisons (DECISIONS D48, D49)

The agencies (eDreams, Booking, Kiwi…) have no price API for us; the page that compares them live
is Google Flights, and only a person at home can read it without the barrier circumvention D47
forbids. So a probe runs **on Miguel's PC** (`escapadinha probe run`, every 30 minutes from the
Windows Task Scheduler, `docs/runbooks/sonda.md`): it reads `probe/wanted.json`, which every
pipeline run writes after detection (open promotions' trips first, then the cheapest fresh offer
of each route in rotation), searches each trip in a visible Chrome with its own profile at a
human pace (results → cheapest nonstop outbound → cheapest return → booking options), and writes
one `probe/results/<stamp>.json` with the page's own texts. Since D49 each trip is then searched
on Kayak too (kayak.pt, one page: the cheapest nonstop itinerary's price and airlines; the page
names no seller), in the same browser, one search at a time. The next pipeline run imports the
file as sources `google_flights` and `kayak`: **comparison sources**, never a candidate, a low
price, a route page or a button; they show as "Também visto · Google Flights via eDreams · 55 €"
and "Kayak · 44 €" next to a promotion, one entry per source and seller. A wall (consent page,
"unusual traffic", captcha, Kayak's "press and hold") ends the run for that engine and pauses it
for a day (`probe/state.json`, per engine); the other engine goes on; nothing hides the probe and
nothing retries around it. Since D50 the probe runs in a container on the same PC
(`docker/probe/`): Google Chrome for Linux on a virtual display (headed, not headless), the
profile in the volume `pontonomada-probe`, the code baked into the image (rebuild after a
change), the R2 keys from `.env` at run time; the Windows task calls `docker compose run`.

### Baggage and agency from the GraphQL API (DECISIONS D43)
After detection, `enrich` (part of `run`, never fails it) asks the Aviasales GraphQL Flights Data
API (`POST /graphql/v1/query`, same token, same 7-day cache as the REST prices, 60 requests a
minute) about the run's promotion candidates and low prices: one `prices_round_trip` query per
(route, departure, return), candidates first, then low prices by discount, at most
`collector.enrich_per_run` (60) queries a run, skipping offers already matched. Each stored
offer is matched to the GraphQL row with the same `t=` token in its link (the same ticket from
the same search at the same agency price; the REST price is rounded to the euro and its airline
code can differ from `main_airline`, so the token is the reliable key; without a link the
fallback is the airline, the local dates and a value that rounds to the price). The match fills
`with_baggage`, `baggage_code` (`0PC` = no checked bag), `gate` (the selling agency) and
`found_at` (exact UTC time a traveller found it) on `price_observations` (schema v14). Rows
that disagree leave a field unknown; no row leaves all four null and nothing is printed: the
baggage line ("sem mala de porão" / "com mala de porão incluída") appears in captions, the
WhatsApp text, the slides, promotion pages and low-price rows only when known, the agency only
on the review pages. Since D81 it also asks about each route's cheapest price of now when it is
the cache's (after the candidates and the low prices, at most once a day per offer), and the
route page prints its baggage. Prices never change. Answers are archived like the REST ones, under their
own `enrich` run (`escapadinha enrich` prints "N GraphQL requests, M of K offers matched").
Both GraphQL steps follow the price client's rules (D112): a 403 or 429 ends the queries without
a retry and pauses this API alone (the prices go on; a `Retry-After` over a week is ignored), 16 timeouts in a row or three minutes end
them too, and the offers left are asked on a later run ("N left for the next run").
`paging.limit` is capped at 400 by the API; the cheapest rows come first.

## Configuration (`config.yaml`)

- `routes`: routes live in the database (`routes` table, `escapadinha routes list`); config
  only shapes them (DECISIONS D17):
  - `kinds`: default rules per kind. `europe` and `domestic` (the "Portugal" category): nonstop both ways,
    2–10 nights. `long_haul`: up to 1 stop each way, 7–21 nights. `direct_only` wins over
    `max_transfers` (stops per direction). Offers outside a route's rules are not collected
    (nights), are never deals and never count towards its typical low.
  - A route that takes only nonstop flights both ways (`direct_only`, or `max_transfers: 0`)
    asks the API for nonstop fares only (`direct=true`, DECISIONS D39). The cache keeps one
    offer per date pair, the cheapest, so a cheaper fare with a stop would otherwise hide the
    nonstop one (57 % of the rows on these routes were thrown away for a stop). Routes that
    allow a stop keep the plain call; the request count is the same.
  - `overrides`: exceptions keyed by route (`"LIS-LON": { max_nights: 7 }`) or by destination
    (`"LON"`: every route to London; a route key beats its destination), plus an optional
    `price_cap_eur`. Since 2026-10-28 (D52) every destination with active routes has an entry
    with the stay length that makes sense for it, researched in
    `docs/research/2026-10-28-stay-length.md` (official tourism boards and established guides;
    each config line names its source): Paris 2–5 nights, Madeira 3–10, New York 4–8. Offers
    outside the range are not collected, never deals and not part of the typical low, so a
    10-night Paris trip is never a promotion. Removing an override restores the kind default
    on the next command.
  - `exclusions`: route keys (`LIS-LON`) or destinations (`LON`) that are never discovered nor
    collected (now `MOW`, `LED`, `IEV`, `MSQ`: the old catalogue still lists them).
  - `long_haul`: 20 curated long-haul destinations (`destination`, `city_pt`, `origins`
    default LIS and OPO), added as `long_haul` routes.
  - `origins`, `discover_every_days` (30), `dormant_after_days` (30), `city_names`: discovery,
    see "Routes are discovered".
  - `seed`: the 10 original routes (city codes like `LON`, `PAR` work), inserted once into an
    empty table. Changing it later has no effect; discovery adds the rest.
- `collector`: `months_ahead` (3 = this month + 2, every run), `daily_months_ahead` (6, the
  day's pass) and `daily_pass_hour` (6, Lisbon: the day's first run from then is the pass; D42),
  `deep_routes` (80: how many routes, by demand rank, the pass asks the far months; D45),
  currency, `requests_per_minute` (550). Nights come from each route's rules. GraphQL enrichment (D43):
  `graphql_requests_per_minute` (55, the API allows 60) and `enrich_per_run` (60 queries a run, one per trip;
  0 turns it off).
- `demand` (D45): `since_months` (36: how much of Eurostat's monthly series to ask for; it lags
  about two years) and `thin_pax_month` (5000: below it a route without a recent price says
  "rota com pouca procura"; exported as `meta.demand.thin_pax_month`).
- `photos`: `queries` (Pixabay search per destination code), `pins` (the photo chosen by hand per
  destination code: its Pixabay number, or `null` for none, D80) and `max_per_run` (20).
- `posting` (D32): `instagram_slots` (Lisbon time, default `09:00`, `13:00`, `19:00`),
  `max_per_day` (3 Instagram posts per Lisbon day), `max_check_age_hours` (6: a due post waits
  until a recheck or the approval verified the price this recently), `max_attempts` (5 publisher
  errors cancel a post) and `publishers` per channel (`instagram: instagram`, whose due posts
  wait while its secrets are unset; `telegram: telegram`, the same with its own; `dry-run` only
  logs, and settles the post).
- `instagram` (D36): `login` (`instagram`: Instagram API with Instagram Login on
  graph.instagram.com, the default; `facebook`: graph.facebook.com for an account linked to a
  Page, with a Page token that never expires: no refresh), `api_version` (`v23.0`),
  `refresh_days` (10: the token is renewed when fewer days remain), `images_wait_hours` (24:
  JPEGs still not on the site this long after the slot make each further wait a failed attempt).
- `telegram` (D38): `images_wait_hours` (24: the cover JPEG still not on the site this long
  after the approval makes each further wait a failed attempt).
- `origins_pt`: origin names in captions (LIS Lisboa … FNC Madeira, PDL Ponta Delgada, TER Terceira).
- `origins_article`: the article a name takes in a sentence (`OPO: o` → "desde o Porto", `FNC: a`,
  `TER: a`; unlisted origins take none), exported in `origins.json` for the site's titles.
- `destinations_article` (D66): the same for destinations by city code (`FNC: a` → "para a
  Madeira", "na Madeira"; `MLE: as`, `DXB: o`), exported in `destinations.json`; the site
  contracts it with the preposition (`format.atPlace`: "do Porto", "na Madeira").
- `detector`:
  - `threshold: 0.30` and `min_saving_eur: 15`: a promotion candidate needs
    `price ≤ typical_low × (1 − 0.30)` **and** `typical_low − price ≥ 15 €`.
  - `low_threshold: 0.15`: a low price needs `price ≤ typical_low × (1 − 0.15)` (must be ≤ `threshold`).
  - `lookback_days: 90` is how far back daily lows count.
  - A month's typical low is **mature** (D40) after enough daily lows, counting only days that
    saw `min_dates_per_day: 2` different departure dates (one-date days are three times as likely
    to be high outliers): `min_baseline_days: 7` for low prices and the site's typical lows,
    `min_baseline_days_promo: 10` spanning `min_baseline_span_days: 9` (first to last day) for
    promotion candidates (`min_baseline_days_promo ≥ min_baseline_days` is enforced).
  - `max_offer_age_days: 3` defines the freshness window. Prices travellers found in the last
    3 days are candidates, and older days form the baseline.
  - Confidence in a typical low (D44): `low` below the maturity gate, `high` with at least
    `confidence.high_days: 14` daily lows whose coefficient of variation is at most
    `confidence.high_max_cv: 0.25`, `medium` otherwise. `low_confidence: medium` is what low prices
    need (`high` is stricter). Posts claim "−x %" only at medium or high.
  - `require_new_low: true` and `new_low_margin: 0.05`: a candidate must also be 5 % below the
    cheapest offer seen for the route-month in the lookback window (every day, counted or not).
  - `baseline_min_lead_days: 7`: fares found less than a week before departure stay out of the
    typical low (they run dearer); they can still be candidates against it.
  - `dedupe_days: 7` stops the same trip being re-flagged unless it gets cheaper.
  - `max_deals_per_route: 1` caps deals per route per run (biggest discount first).
- `site.max_new_links_per_build: 300` (new low-price partner links per collection run, ≤ 900;
  the site data export creates them). Route pages list at most five low prices
  (`LOW_PRICES_PER_ROUTE` in `web/src/lib/routes.ts`).
- `site.data_dir: output/site-data/v1` (where `export site-data` writes; `web/src/data` once the
  Astro package exists), `site.max_low_prices_per_origin: 1500` (row cap per low-price file) and
  `site.expired_promotions_days: 30` (expired promotions stay in the export this long).
- `site.search_widget` (D34): the Aviasales search form's script `src` from Travelpayouts'
  widget constructor (https, a Travelpayouts widget host, the website's Project as `trs=` and,
  when `TRAVELPAYOUTS_MARKER` is set, our marker as `shmarker=`: validated); set since
  2026-10-15 (pt, EUR, aviasales.pt, website Project) by following
  [docs/runbooks/search-widget.md](docs/runbooks/search-widget.md). Test configs reset it to null
  (they use other Projects). `site.analytics_token: null`:
  Cloudflare Web Analytics runs in the zone's automatic setup, so no beacon token (it would count
  visits twice). Both go to the website contract's `meta.json` (null in fixtures).
- `affiliate.programmes` (D37): the affiliate blocks' programmes, `esim` (Yesim,
  `https://yesim.tech`), `activities` (Tiqets, `https://tiqets.com`) and `insurance` (`null`: none
  usable yet, EKTA closed). Each one `brand` + https `url` (the brand's own page, never a
  `marker=` link), optional `destinations` (city code → a deeper page). See "Affiliate links".
  `hotels` (D73, `null` until Miguel connects a hotel programme:
  [docs/runbooks/hoteis.md](docs/runbooks/hoteis.md)) is a destination programme: `brand`,
  `url` and `search`, the brand's search page with one `{city}` (the city's English name).
- `collector.market: pt` and `collector.booking_base: https://www.aviasales.pt` use prices from
  the Portuguese market, and links open in euros with a 24h clock. Aviasales' UI is English/Russian only.

### Deals expire
Every run rechecks `new`, `rendered`, `approved` and `published` deals against their source.
Compare the same dates, airports, airline and known product conditions, within the current
route rules, freshness window and D53 price tolerance. The site only recommends departures
after today in Lisbon. An answered route-month with no matching fare withdraws it. A failed
request or a rotation that skipped that airport does not constitute a check. After
`detector.max_unchecked_hours` (6) without confirmation the deal expires. A timeout never
records a verification or a new price. A standalone export applies the same deadline even
when the stored status has not yet been updated. Expired deals have a reason and the run
marks their output folders with `EXPIRADO.txt` ("NÃO PUBLICAR").
The collection, the live check and the review Function ask the same query
(`collector.travelpayouts.request_params` from the route's rules, D39), so on a direct-only
route a deal's nonstop fare no longer "disappears" when a cheaper fare with a stop shows up
for the same dates.

**Against today's typical low (D40).** After detection, every run also judges each deal still
waiting for review (`new`, `rendered`) again, with the detector's own rule, against its month's
current typical low and the route's current rules: a typical low mature for promotions, and the
deal's price 30 % and 15 € below it (a `price_cap` deal: under its cap while the typical low is
not mature). A deal that would not be detected now expires like the recheck's, with the reason:
`preço habitual ainda sem dados suficientes (5 de 10 dias)` or `já não é promoção face ao preço
habitual atual (101 €): 80 € fica 21% abaixo; são precisos 30% e 15 €`. Approved deals are left
to the price recheck (a human approved them on the figures the review showed). The 6 deals
waiting on 2026-10-16 were detected on 4–6-day typical lows; on the database of run 58 this rule
expires all of them (none of their months had 10 counted days; D40 has the replay).

**When the probe contradicts the cache (D65).** A deal from the Travelpayouts cache is
rechecked only at the cache, which can keep a price for days after it stopped being bookable.
Right after the re-evaluation, every run also sets each open cache deal (`new`, `rendered` and
`approved`) against the PC probe's searches of the same trip (D48, D49): when the deal is
nonstop both ways (the probe reads only nonstop itineraries) and **both** Google Flights and
Kayak searched it at the deal's arrival airport after its price was found (its exact found time,
else the first time the pipeline fetched it), each
engine's newest such search is at most 12 h old, and its cheapest option is at least 10 % **and**
5 € above the deal's price, the deal expires with kind `contradicted` and a reason that names the
engines and the search time, never a price: *o Google Flights e o Kayak mostraram esta viagem bem
mais cara (pesquisa de 11/11 às 14:39)*. The thresholds are `detector.probe_expiry` in
`config.yaml` (`enabled: false` turns it off). No probe search, an old one, an engine missing
(paused after a wall), a search before the price was found or at another airport: nothing
happens. A deal from an airline's own fare (D47) is never touched, and a probe price never
confirms, makes or links a promotion: it only takes one down. It runs inside `detect`, so a new
deal the probe already saw dearer is expired before the automatic approval can publish it; an
approval through the review Function (which sees no probe rows) is taken down by the next run.
An error in the rule prints one red line and never stops the run.
Measured with the backtest's `probe` preset (`docs/research/2026-11-11-probe-expiry.md`).

### A rise of a euro is not an expiry; a bounce is not a new deal (DECISIONS D53)

Since 2026-10-28 a deal (one trip, one observation) stays valid while its latest price is at
most `detector.recheck_tolerance_pct` (5 %) above the price it was detected at **and** still a
promotion against its stored typical low (`threshold` and `min_saving_eur`): the recheck's
reason reads *subiu para 59 €, dentro da tolerância de 5%*, the pages show the latest price on
its own observation, and the review Function applies the same rule (shared cases). Beyond the
tolerance, or no longer a promotion, it expires as before. The same trip is flagged again only
when at least `reflag_margin_pct` (5 %) and `reflag_margin_eur` (2 €) cheaper than its last
deal, open or expired within `dedupe_days` (before: any cheaper price, and expired deals were
ignored, so a fare bouncing 55 → 61 → 55 made three deals). Measured on the copy of 28/10 with
`scripts/backtest_detector.py --preset churn` (`docs/research/2026-10-28-one-promotion-per-route-proposal.md`).

### Observed fare drops (D85)

The home and route pages can show a fall in the **same return fare**. Both observations
come from the airline and identify the same airports, dates, departures and baggage terms.
The quoted fare must beat the lowest price in the seven days before yesterday (at least
three distinct days observed) by both 10% and 5 euros. It must also be no dearer than the
mature monthly typical low, be seen within six hours, and have no cheaper sighting today
or yesterday. This display creates no deal, automatic approval or social post.

The seven-day chart leaves missing days blank. Independent observations must span
three discovery dates and three collection dates. A later sighting of an older
observation may lower the comparison price but cannot supply that history (D91).
Successful full paths remember the displayed evidence in `site.drop_checks`.
Between 90 minutes and six hours after that check, a published drop can move
forward in the existing rotation. A fresh reply resets eligibility. This does
not raise the request ceiling or override the pause on a challenge.

`collector.coverage.Receipts` (D100) separates a price stored during collection
from one proved by a completed run. It distinguishes a complete empty response,
an incomplete page and a failed request per source, route, month and airline
airport. The check applies to history, the current listings and rechecks.
An interrupted repeat cannot move the last confirmed time forward.

### What counts as a deal: two tiers (DECISIONS D24)
Every price is measured against the route's **typical lowest price for the same departure
month**: the median of daily lows, where each day's low is the cheapest price travellers found
that day. Each run yields two outputs:

- **Low prices** (*preços baixos*): fresh offers at least `low_threshold` (15 %) below the typical
  low, one per trip dates. Not reviewed: the route pages list the latest run's low prices
  automatically, each with its found date and its own tracked link. They need a mature
  typical low (`min_baseline_days` daily lows); a `price_cap_eur` never makes a low price.
- **Promotion candidates**: fresh offers at least `threshold` (30 %) **and** `min_saving_eur`
  (15 €) below the typical low, at most `max_deals_per_route` per route per run, not the same
  trip again within `dedupe_days` unless cheaper, never an offer that already is a deal. They
  become deals in status `new` for review. The 15 € floor keeps small-fare routes out of the
  queue: on a 40 € route, 26 € is 35 % off but saves 14 €, so it is only a low price. They need
  a typical low mature for promotions: `min_baseline_days_promo` (10) daily lows spanning
  `min_baseline_span_days` (9) days.

**A mature typical low (D40).** A day's low counts only when that day saw `min_dates_per_day`
(2) different departure dates. With 4-day baselines 7 of the first 11 deals were not 30 % below
once more days were known (research `docs/research/2026-10-15-data-reliability.md`). On the
database of 2026-10-15 (runs 19–57) the old rules gave 8 candidates and 32 low prices on 10
routes; these give none of either until the busiest route-months reach 10 counted days (from
about 20–25 October). The reviewer sees each deal's baseline: "−39% vs. mínimo habitual 99 €
(10 dias em 12, de 54 € a 110 €)", i.e. 10 daily lows over a 12-day window, the cheapest and
dearest of them (each traced to its observation).

**Confidence, new low and lead time (D44).** On a mature route a −30 % day is a one-in-ten day
(the daily lows spread with a CV of about 0,20), so a candidate must also be a **new low**: at
least `new_low_margin` (5 %) below the cheapest offer seen for the route-month in the lookback
window. Each typical low gets a **confidence**: `low` below the maturity gate, `high` with
`confidence.high_days` (14) daily lows spread by at most `confidence.high_max_cv` (0,25),
`medium` in between; low prices need `low_confidence` (`medium`). The typical low takes only
offers found at least `baseline_min_lead_days` (7) before departure. A deal stores its confidence
and new-low flag at detection; the review pages show "· confiança média · novo mínimo", and a
post says "−x % face ao habitual" only at medium or high confidence (else, for a new low, "o
preço mais baixo que vimos nesta rota"). The values were measured with the backtest below and
are Miguel's to set (`docs/research/2026-10-18-detector-backtest.md` §5).

`detect` prints both per route (column "Lows" and the deals created; "Baseline" ends with the
confidence).

**Backtest (D44).** Any change to these rules is measured first:

```bash
uv run escapadinha store pull
uv run python scripts/backtest_detector.py data/escapadinha.db --preset d44 --days 14 --candidates --state
uv run python scripts/backtest_detector.py data/escapadinha.db --preset data-reliability --runs 19-57
uv run python scripts/backtest_detector.py data/escapadinha.db --preset stays --days 14
uv run python scripts/backtest_detector.py data/escapadinha.db --preset probe --json probe.json
```

The `stays` preset (D52) keeps the detector and compares the kinds' nights ranges alone with the
per-destination ranges of `routes.overrides`, so a change to a destination's stay length is
measured like a threshold change.

The `probe` preset (D65) replays no detector: for every cache-source deal the probe searched
while it was open, it sets the probe's Google Flights and Kayak prices of the same trip against
the deal's price over time, with the Ryanair-source deals as a control set (their price is the
airline's own), and grids the expiry rule's margin, age and engines with the false positives
named by deal (`docs/research/2026-11-11-probe-expiry.md`). Its rows with both engines, the
deal's airport and the found-time guard are decided by the shipped rule's own code
(`recheck.contradicting`), so the grid measures what the pipeline does.

Read-only: the database file is opened read-only and copied into memory. The script replays every
finished collection cycle of the window, a failed one too, with one rule set per column. It rechecks
the simulated deals before each detection, so a trip can leave and return as in production (D91,
D109; `returned` counts the same dates within `dedupe_days`, D112). The queue's re-evaluation, the
probe's expiry, rejections and posts are not simulated. It judges each candidate with
the pipeline's own recheck over the next 24 h and against today's typical low, counts low prices
and new lows per route kind, and (`--state`) lists every route-month's typical low with and
without the lead-time filter. `--json out.json` writes the same figures as data. The first preset
reproduces the replay table of `docs/research/2026-10-15-data-reliability.md`.

**Promotion outcomes (D56).** The backtest measures rules before they ship; the outcomes report
measures what happened to the promotions afterwards:

```bash
uv run escapadinha store pull
uv run escapadinha outcomes --days 14 --json out.json    # --db <file> reads another copy
```

Of the deals detected in the last N days, the share the recheck found **gone** within 2, 6, 24
and 48 hours of detection (and of approval, for the approved ones), with the median life, overall
and by source, confidence, approver (the rules, a human, nobody), lead time, found age, route
kind and date breadth (other cheap dates on the route-month at detection). A deal still open, or
that expired as *superseded* or *rules*, counts as surviving until its last check, never as gone.
The Travelpayouts source's row carries its caveat (a cache keeps prices that may be gone). The
database is copied into memory, read-only, and upgraded there. The first report, which
reproduces the research of 2026-11-03: `docs/research/2026-11-03-promotion-outcomes.md`. Both
review pages print the 24 h figure next to each queue item (below).

Comparing against all fares would be wrong. A route's cheapest dates are always far below the
median of all fares, so that rule flags almost every route on every run. On the first real data
it flagged 9 of 10 routes.

The source cache records when each price was found and covers about a week, so baselines
exist from the **first run**. Until a month's typical low is mature for promotions, `detect`
reports **warming up** (column "Baseline": days counted / `min_baseline_days_promo`, and the
span) and flags no promotion. The one exception is a route with an explicit
`price_cap_eur` (`rule = price_cap`); the caption then makes no "% below" claim.

Every deal names its arrival airport. Remote airports (for example Paris-**Beauvais**,
Milan-**Bérgamo**) also appear in the headline: "Porto → Paris (Beauvais)".

## Approval queue

```bash
uv run escapadinha review            # opens http://127.0.0.1:8765 (local only; Ctrl+C to stop)
```

The page (in Portuguese) has four tabs: **Por rever**, **Aprovados**, **Publicados** and **Fechados**
(expired or rejected). Each deal shows its three slides, the caption with a copy button, the
affiliate link, and the facts behind it: price, typical low (with its days, their window and the
cheapest and dearest daily low, D40), discount, arrival airport, found/checked dates and the last
recheck.

- **Verificar preço agora** fetches that route and month from the API now and rechecks the deal
  (without R2 keys: stored as a `live_check` run, a moved price expires the deal; with R2 keys
  it only reports, and the next run's recheck expires it).
- **Aprovar** checks the price live first. If it moved, the approval is refused with the reason
  and nothing is written: the next collection's recheck expires the deal. A deal without an
  affiliate link can't be approved.
- **Rejeitar** (optional note) and **Marcar como publicado** (optional post URL) record the decision.
  With the Instagram secrets set, the pipeline posts approved promotions itself and writes this
  decision for you ([Instagram](#instagram-decisions-d36)); mark by hand only what you posted
  yourself.
- Approved deals show the **WhatsApp text** with a copy button (also on the phone page).
- Each item awaiting review says how often promotions like it vanished (D56): *Histórico:
  Destas promoções (Ryanair, confiança média), 85% desapareceram em 24 h (últimos 14 dias,
  313)*, from the outcomes report for its source and confidence over `review.outcomes_days`
  (14) days, only when at least `review.outcomes_min_n` (20) such deals were judged (both pages;
  the snapshot's optional `survival`, v1). A rate and a count, never a price.
- Visitors get the same honesty on every live promotion page (#79, Miguel 2026-11-05): *Das
  últimas 36 promoções que publicámos, 28% ainda estavam disponíveis 24 horas depois.* (the
  approved deals of the same window, judged 24 h after approval; `promotions.json` `outcomes`,
  null below the same minimum). A count, a rate and hours: never a price, never a countdown.
- Approved deals keep being rechecked every 30 min. If the price moves before you post, the deal
  expires and the page tells you.

The CLI applies the same rules:

```bash
uv run escapadinha deal check 12          # the price now, then each channel's post (when, or its link)
uv run escapadinha deal approve 12 --note "bom deal"
uv run escapadinha deal reject 12 --note "datas fracas"
uv run escapadinha deal published 12 --url https://www.instagram.com/p/...
```

Status flow: `new → rendered → approved → published`. `rejected` and `expired` are final;
`expired` is only set by price checks (and, before approval, the queue's re-evaluation, D40;
on a cache deal, the probe's contradiction, D65).
Every expiry records when and why (D56, schema v19): `expired_at` and `expired_kind`, **gone**
(the fare went away at its source), **superseded** (a cheaper date or a new typical low took its
place), **rules** (it breaks a route rule) or, since schema v20, **contradicted** (both probe
engines saw the trip clearly dearer, D65; the report counts it as gone). `deal check` on an expired deal fetches nothing and
prints the reason and *expirou a 24/10/2026 às 14:05 (desaparecida)*; deals that expired before
v19 were backfilled from their last check and say *hora aproximada*.

### Automatic approval for the website (DECISIONS D46)

Since 2026-10-24 the pipeline approves the best candidates itself, so they reach the site
without waiting for a tap. In the full path, right after rendering, `escapadinha auto-approve`
(the run does it) takes every `rendered` candidate that passes the rules in `review.auto_approve`
(`config.yaml`): rule `median`, at least `medium` confidence in the typical low (D44; `high`
until 2026-10-26, when every one of the 43 waiting candidates was a direct Ryanair new low at
medium confidence), a new low, nonstop both ways and a known found time at most 48 h old (no
cap on how many a day since 2026-10-28, D51). If the source only has a day, age starts at
midnight UTC. With `require_airline_history` enabled, an airline's own fare must also have
enough prior coverage on that carrier and airport pair for the same departure month. A
candidate short of history stays available for human review. The pipeline then
approves it exactly as you would: the **live price check is the gate** (a moved price writes
nothing; the next recheck expires the deal), the approval is an ordinary review event (actor
`auto:regras`, note *aprovação automática (D46)*), applied in the same run, so the deploy that
follows publishes the promotion page. Both review pages list it under **Aprovados** with that
note; **Rejeitar** there takes it down (the page expires, as always). Everything else waits for
you under **Por rever** with the reason it was left (*confiança média (precisa de alta)*, *não é um
novo mínimo*, …) in the run log. `enabled: false` turns it off.

### One promotion per route, all its dates on one page (DECISIONS D53)

A **promotion** groups a route's deals (dates): every candidate detection makes joins the
route's open promotion, or opens one (`promotions` table, `deals.promotion_id`, schema v18; the
upgrade grouped the deals that existed). Review decisions stay per date (one event per deal,
D26): the first approved date puts the promotion on the site, each further date that passes
the rules (automatic approval, D46) or Miguel joins the page on the next full path, and a
rejected date leaves it. The promotion **closes** when no date is left open (`pipeline.close_empty_promotions`,
after applied events, the recheck and the re-evaluation), with the last date's reason; a new
cheap date later opens a new promotion (the old page stays, D35).

- **Site:** one page per promotion at `/promos/<id of the deal that opened it>-<origem>-<destino>/`
  (a URL that never changes while dates come and go); the **lead** is the cheapest live date
  (headline price, card, JSON-LD), the page lists every live date with its own price (`data-obs`),
  baggage and booking link ("Datas em promoção"); the home shows one card per promotion ("2
  datas a este preço ou perto"). The contract stays v1: every item of `promotions.json` keeps its
  fields and gains an optional `promotion {id, path, lead, dates}`; a member item's `path` is
  the promotion's, so its old URL gets a 301 from the path history (`website/routing.py`).
  A live item's `latest` is the last verified offer, including its price, observation id,
  found date and baggage. D88 stores that id in `deals.checked_observation_id` (schema v23)
  even when the amount is unchanged. Earlier exports with just `{obs, price}` still load.
  The page and the social material share the observation. The discount uses the original
  baseline. A trip two deals share (both open, the dearer one outlives a bounce) is listed
  once, by its cheapest deal, and dates are ordered by their current price.
- **Review pages** (local and phone): the dates of one promotion grouped, cheapest first, under
  a header with *Aprovar todas* / *Rejeitar todas* (one decision per date, in turn: an approval
  checks each price); the snapshot carries `promotion {id, path, dates}` per deal (optional, v1).
- **Posting queue** (paused, D46, but correct): one post per promotion. Only the first approved
  date queues posts; a post goes out for the promotion's cheapest live date at send time, with
  the other dates in its text ("📆 Outras datas em promoção"); when the promotion closes its
  posts are cancelled with the promotion's reason. `posting_queue.promotion_id` (v18).

### Review decisions are events (D26)

Approve, reject and published never change the database directly. The page, the CLI and the
review Function on Cloudflare (on the phone, below) each write one **review event** to the object store
(`review/events/pending/<time>-<id>.json`, shape in `contract/review/v1/event.schema.json`), and
the pipeline applies them:

- **Without R2 keys** the database is on this PC, so the decision is applied right away (same
  output as before) and the event goes to `review/events/archive/<YYYY-MM>/` under `data/objects/`.
- **With R2 keys** the event goes to the bucket and the next `escapadinha run` applies it (first
  step of every run). The CLI and the page say *pendente* and list the pending decisions; a deal
  with a pending decision accepts no other one until it's applied. They decide on your local
  copy, so they refuse while the bucket has a newer database ("corre `escapadinha store pull`
  primeiro") and say so when the deal isn't in your copy ("O deal N não existe nesta base de
  dados.").
- When applied, each event is checked again against the deal's status at that moment. One that no
  longer fits (the deal expired meanwhile, was already decided, doesn't exist, the file is broken)
  is archived as *recusada* with the reason and the run carries on. Applying the same event twice
  does nothing.
- An **approval expires after 24 hours** (`review.approve_max_age_hours` in `config.yaml`): if its
  live price check is older than that when a run applies it, it's refused ("Aprovação com mais de
  24 h: verifica o preço outra vez.") and you approve again, with a fresh check. Reject and
  published have no age limit.

At the end of every run the pipeline writes **`review/snapshot.json`** (`contract/review/v1/
snapshot.schema.json`): the queue, approved deals, the latest published and closed ones, each with
price, dates, discount, caption, slide links, the live-check query and last recheck, plus the
pending decisions, the latest outcomes and the review rules (`review_rules.approve_max_age_hours`,
so a review UI can warn before an approval gets too old). Slides of deals still under review are copied to
`review/slides/<id>/` as WebP (they aren't on the public site yet).

### Posting queue (DECISIONS D32)

> **Paused since 2026-10-24 (D46).** Miguel's decision: nothing goes out on Instagram or Telegram
> until he says so; only the website publishes. `posting.publishers` is `paused` for both channels:
> approvals still queue their posts, every due post waits (*Em pausa por decisão do Miguel…* in
> `queue list`), nothing is settled. To resume, switch the names back to `instagram` / `telegram`
> after looking at `queue list`: the backlog would go out for every promotion still valid.
> On 2026-11-05 Miguel closed the channels' tickets (#21, #24, #27, #50; D57): the website is the
> product, and nothing more is planned for either channel.

When a run applies an approval it queues the promotion twice: **Instagram** at the next free daily
slot (09:00, 13:00, 19:00 Lisbon time, at most 3 a day; `posting` in `config.yaml`) and
**Telegram** at once. Every run, after detection and before the fast/full path decision (so after
its recheck, and on the fast path too), publishes the posts that are due:

- a promotion that **expired** or was **rejected** cancels its queued posts, due or not, with the
  reason (*cancelada: A promoção expirou: o preço subiu para 80 €.*); one you marked published by
  hand cancels its Instagram post (Telegram still goes if its price was verified in the last 6 h;
  published promotions aren't rechecked, so after that it is cancelled rather than waiting);
- a due post goes out only if the price was verified (the run's recheck, else the live check you
  ran before approving: its time, not the approval's) in the last 6 h; otherwise it waits for a
  run that verifies it;
- at most one Instagram post per run, so a backlog never goes out in a burst;
- a publisher error keeps the post queued and retries next run; after 5 errors it is cancelled.

Publishers plug in through `posting.publishers`. A channel on the **dry-run publisher** only
logs what would be posted (`[dry-run] Telegram · deal 12 · Lisboa → Londres · 58 € · agendada
para ...` and the full text) and settles the post. Instagram (`instagram: instagram`) and
Telegram (`telegram: telegram`) without their secrets are not a dry run: their due posts **wait**
("À espera do token: …", "À espera do bot: …", no attempt counted), so no promotion loses its
post before the secrets are set; an expiry or a rejection still cancels them as usual.

```bash
uv run escapadinha queue list         # 2 publicações agendadas: Instagram deal 12 ... 01/12/2026 às 09:00 · agendada
uv run escapadinha queue list --all   # also published and cancelled posts: publisher, post link, story, reason
```

### Instagram (DECISIONS D36)

With `INSTAGRAM_ACCESS_TOKEN` and `INSTAGRAM_ACCOUNT_ID` set (`.env` and Actions secrets; setup
in [docs/runbooks/instagram.md](docs/runbooks/instagram.md)), a due Instagram post goes out
through the Graph API (Instagram API with Instagram Login, `graph.instagram.com`):

1. the promotion's JPEG slides on the site (`https://pontonomada.pt/img/promos/<id>/slide_NN.jpg`,
   written by `site build` next to the WebP ones) must answer 200 to a HEAD (redirects followed,
   https only); right after an approval the slot can come before the full path deployed them,
   and the post *waits* (no attempt counted) for up to `instagram.images_wait_hours` (24) after
   its slot; after that each run counts a failed attempt, so 5 of them cancel it with the reason;
2. the API's publishing limit (`content_publishing_limit`) must leave room for the carousel and
   its story, else it waits;
3. a **carousel**: one container per slide, each polled until Meta has processed it, then the
   carousel with the caption, polled the same way (about a minute at most; longer: the next run
   continues with the same carousel container), published, its permalink fetched;
4. a `published` decision with that permalink (`pipeline.mark_published`, actor
   `instagram-publisher`; review event v1 takes any actor text): applied at once without R2 keys,
   by the next run with them; the promotion's page then links the post (**Ver no Instagram**);
5. a **story** with the cover slide. If it fails, the carousel stays published and only the
   story is retried, for up to 6 h after the carousel (then *não sai*).

Nothing is ever posted twice: every container and media id is stored on the queue row as soon as
Meta returns it, the caption is stored at the first attempt and reused by every retry, and
before creating a carousel the publisher looks for one with that caption among the account's
latest posts (a run that died right after publishing). Graph errors: an invalid or expired token
(code 190, on any call, also with Facebook Login), rate or publishing limits and missing
permissions **wait**; media Meta refuses for good **cancels** the post with the reason; anything
else is a failure, retried up to `posting.max_attempts` (5).

**The token** lasts 60 days. When fewer than `instagram.refresh_days` (10) remain (or, for a new
token whose expiry is unknown, once it is a day old), the run renews it. GitHub secrets can't be
written from a run, so the new token is kept in the object store (`private/instagram/token.json`,
never in the database or a log) and later runs use it; the run log and `queue list` say
*"Token do Instagram renovado a …: atualiza o secret INSTAGRAM_ACCESS_TOKEN"*. To update it:
`uv run escapadinha instagram token` on the PC (refused on CI) prints it; paste it into the
`INSTAGRAM_ACCESS_TOKEN` secret (GitHub → Settings → Secrets and variables → Actions) and `.env`.
An expired or refused token posts nothing: due posts wait and the run log and `queue list` say
why, until Meta accepts a token again. With `login: facebook` nothing is refreshed: use a Page
token that never expires (runbook).

### Telegram (DECISIONS D38)

With `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHANNEL` (the public channel's @handle, e.g.
`@pontonomada`, or its numeric id: anything else pauses Telegram, with a notice) set (`.env` and
Actions secrets; setup in [docs/runbooks/telegram.md](docs/runbooks/telegram.md)), a promotion's
Telegram post goes out on the first run after its approval through the Bot API (`sendPhoto`):

1. the photo is the cover slide's JPEG on the site (`…/img/promos/<id>/slide_01.jpg`), which
   Telegram fetches by URL; it must answer 200 to a HEAD first, else the post *waits* for the
   deploy (no attempt counted) for up to `telegram.images_wait_hours` (24) after the approval,
   then each run counts a failed attempt. In practice the approval's own run deploys it and the
   message goes out on the next run;
2. the caption is the WhatsApp text (stored partner link and the disclosure), plain text, never
   cut: over Telegram's 1024 characters the post is cancelled with the reason;
3. the message id and link (`https://t.me/<handle>/<id>`) are stored on the queue row.
   `queue list` shows the link next to the promotion's posts still to go, `queue list --all` on
   the row itself, and `deal check <id>` lists each channel's post with its link. The promotion
   is not marked published: Instagram is its main channel.

Nothing is sent twice: a record of each send goes to the object store
(`posting/telegram/deal-<id>.json`) before the request and gets the message id after it. A send
Telegram refused, or that never reached it (no connection), is retried; one whose answer was lost
(a timeout after the request went out, an unreadable answer, a run killed before saving it) is
**cancelled** with *"… pode ter saído. Confirma no canal …"*: Telegram can't tell a bot what is
in its channel, so a lost answer is never resent by itself. `queue list` lists it (*Envio ao
Telegram por confirmar: deal 12 …*) until you check the channel; if it isn't there:

```bash
uv run escapadinha queue retry 12 telegram   # back in the queue (with R2: from the next run), sent once
```

(refused, with the reason, when the message did go out or there is no such send). A message sent
by a run whose database never reached R2 is adopted from the record on the next run. Errors: 429
(rate limit), 401 (the token) and a refused channel (any 403, or a 400 such as *chat not found*,
*need administrator rights*, `CHAT_WRITE_FORBIDDEN`) **wait**, no attempt counted, with a notice
in `queue list` until a message goes out again: a setup mistake loses no post. A message refused
for good (photo dimensions or format, caption too long) is **cancelled** with the reason; a photo
Telegram couldn't fetch right now, 5xx and the rest are failures, retried up to
`posting.max_attempts` (5). The token is part of the API URL: it never appears in an error, a log
or the database.

Every approved promotion also gets a short **WhatsApp text** (pt-PT: destination and arrival
airport, price, dates, when the price was found and when we checked it, the affiliate link and the
disclosure), in the review snapshot (`whatsapp_text`) and on both review pages with a copy button.

### Review on the phone: https://pontonomada.pt/review (DECISIONS D29)

The same queue, in Portuguese, served by a Cloudflare Pages Function from `review/snapshot.json`.
Open **https://pontonomada.pt/review**, sign in with the e-mail code from Cloudflare Access (only
Miguel's e-mail is allowed), and for each candidate you see the slides (swipe), price, dates,
airline, the baggage line and the selling agency when the GraphQL match found them (D43),
discount, found and verified times (Lisbon time), the affiliate link, the caption and
the WhatsApp text (when the snapshot has it) with copy buttons.

- **Verificar preço** asks Travelpayouts now, with the same query and rule as the pipeline
  (`pipeline.price_now`); it stores nothing.
- **Aprovar** runs that check first: a moved price refuses the approval with the reason and writes
  nothing. **Rejeitar** (optional note) and **Marcar como publicado** (optional post link) need
  no check.
- Each decision is one event in `review/events/pending/` (actor = your Access e-mail), then one
  `workflow_dispatch` of `pipeline.yml` (`full: true`, D62) starts the pipeline, which applies it
  within minutes.
  If GitHub can't be reached the page says *a decisão ficou guardada; aplica-se no próximo run*:
  the event is kept and the next scheduled run (≤ 30 min) applies it.
- The page shows when the snapshot was made (and warns when it's over 3 h old), pending decisions
  (a deal with one accepts no other) and recent refusals with their reason. An approval applied
  more than 24 h after its check is refused, as everywhere (D26).

Setup (done once by Miguel, in the dashboards): an Access application on `pontonomada.pt/review`;
on the Pages project (Production) the variables `ACCESS_TEAM_DOMAIN`, `ACCESS_AUD`,
`SITE_BASE_URL` (= config `site.base_url`, named when a request is refused), the secrets
`GITHUB_DISPATCH_TOKEN` (fine-grained PAT, this repo, *Actions: read and write* only, D62) and
`TRAVELPAYOUTS_TOKEN`, and the R2 binding `STORE` to the pipeline's bucket. The Function checks the
Access token itself (signature, audience, issuer, expiry), because `ondestaanocas.pages.dev` is not
behind Access. The step-by-step test from the phone (pt-PT) is
[`docs/runbooks/review-phone.md`](docs/runbooks/review-phone.md).

The code is in `web/functions/` (TypeScript, no npm dependencies) and is tested with the web
package (`cd web && npm test`). It ships with every `site deploy`: wrangler runs in `web/` and
compiles `web/functions/` (relative imports only, no npm package: a package import stops the
deploy), and the deploy hash (and the run's code fingerprint) include those files, so a
Function change redeploys.

## Public website

The website is the Astro package in [`web/`](web/) (see "The Astro package" below), built from
the website data contract (JSON) that the pipeline exports. It's the Instagram "link na bio". The
brand is **Ponto Nómada** (Instagram still `@ondestaanocas` until renamed); it's **live at
https://pontonomada.pt** on Cloudflare Pages (project `ondestaanocas`; the old
`ondestaanocas.pages.dev` and `www` hosts 301 there, D19). It replaced the first site, built with
Jinja from the database, on 2026-10-14 (the cutover, #23, D35).

```bash
uv run escapadinha export site-data   # the contract JSON → web/src/data (site.data_dir)
uv run escapadinha site build         # npm ci if needed, astro build → web/dist, images, _redirects, _headers
uv run escapadinha site preview       # http://127.0.0.1:8766 (web/dist; _redirects not applied)
uv run escapadinha site setup         # one-time: create the Cloudflare Pages project (REST API)
uv run escapadinha site deploy        # upload web/dist + the review Function if they changed (--force to always)
uv run escapadinha site crawl --sitemap https://pontonomada.pt/sitemap.xml   # every URL: 200 or a 301 to a 200
```

| Pages | |
|---|---|
| `/` | Live promotions, then recently expired ones, latest itineraries and tips |
| `/promos/<id>-<origem>-<destino>/` | A promotion: the destination's photo, price, booking button (live only), details, expiry notice (expired: `noindex`) |
| `/voos/<origem>-<destino>/` | A route: promotions, recent low prices, calendar, typical low per month (D30); with none of these, `noindex` (D55) |
| `/partidas/<origem>/`, `/destinos/<destino>/` | Origin pages and destination hubs (+ index pages); routes with nothing to show are plain links after the others, and a hub with no such route and no itinerary is `noindex` (D55) |
| `/explorar/`, `/pontes/<feriado>-<ano>/<origem>/` | Explorer and long weekends (D31) |
| `/ferias-escolares/<férias>-<rede>/<origem>/` | School holidays by network (D61; `content/school-holidays.yaml`, reviewed 2026-11-05) |
| `/roteiros/<slug>/`, `/dicas/<slug>/` | Reviewed itineraries and tips (D33) |
| `/sobre/`, `/privacidade/`, `404.html`, `sitemap.xml`, `robots.txt` | (D34) |
| `/review` | The review queue (Pages Function behind Access, D29) |
| `_redirects`, `_headers` | Cloudflare Pages rules (not pages), see "Domain and redirects" |

- **Only approved deals go public** (by you, or by the rules of D46); an expired one keeps its page for
  `site.expired_promotions_days` (30) after it expired, `noindex` and without a booking button;
  after that its links 301 to its route page. Deals that expired or were rejected before approval
  never appear.
- **Traceable prices:** every element showing a price carries `data-obs`, `data-deal` or
  `data-route` (`web/test/traceability.test.ts`, D2).
- **Images:** `site build` converts each promotion's rendered slides into
  `web/dist/img/promos/<id>/` (`slide_NN.webp` 1080 px, `thumb.webp` 540 px, `og.jpg`), the paths
  `promotions.json` names; on a CI runner the slides come from the object store (each once).
  Each slide is also written as `slide_NN.jpg` (not in the contract, no page shows it): the
  Instagram publisher hands those public URLs to Meta, whose API takes JPEG only (D36).
  When a verified price changes, slides move under `obs-<observation_id>/`. The website
  omits stale images and the queue waits for this version to be deployed. A story keeps
  the carousel's actual cover even if another date first queued the promotion (D90).
  Preserve every quoted fare across retries. A changed observation id with identical
  terms and cents is harmless. A change to a fare or withdrawal of a live promotion
  bypasses the website's usual delay for data-only changes (D91).
- **Travel tools** (D92–D95). Links to a trip preserve the return date. An unavailable
  pair clears calendar buttons until the visitor chooses again. Routes without a
  quote can offer different departure airports with actual prices and dates.
  The current selection links to the arrival airport's transport note in
  `web/src/lib/airport-transport.json`. Check the operator when editing a note.
  The personal-item calculator runs locally in the hand luggage tip. Its three
  limits and source links live in `web/src/lib/luggage.ts`.
- **Flexible dates and total cost** (D105, D107). A selected departure can have
  an alternative a week earlier or later with the same duration, local hours,
  airline, arrival and baggage. Both are direct quotes. Show the cheaper week
  only if it saves at least 10% and 5 EUR. This is separate from historical
  price drops. The local calculator accepts both fares, or two individual
  choices from the calendar or a guide. Compare group totals in cents, including
  optional extras, transport and accommodation. It stores and transmits nothing.
- **Offline site audit** after a build, with the same data and optional database copy.
  `uv run python scripts/audit_site.py --site web/dist --data web/src/data --db <copy.db>`
  checks the static links and fragments, selected dates, booking data, prices,
  observations, seven-day histories, feeds and the six explorer files. In `web/`,
  run `npm run audit:prices -- <site-dir> <data-dir>` on the same pair of directories
  to check the actual price text, attributes and JSON-LD (D104). Both checks run
  locally without opening outbound links.
- **`site build`** (`website/astro.py`) runs `npm ci` only when `web/node_modules` is missing or
  was installed from another `package-lock.json` or by another Node version, platform or
  architecture (a stamp in node_modules), then `npm run build` with `SITE_DATA_DIR`
  = the export, and refuses to go on without an export. It prints pages per type, images,
  redirects and the size (real data, 2026-10-14: 627 pages, 31 MB, ~8 s, ~18 s with `npm ci`).
  Node 22.23.4 or newer is required (on Windows `npm.cmd` is found on the PATH or in `C:\Program Files\nodejs`,
  `website/node.py`). On `run`'s full path npm ci, the build and the deploy share one 20-minute
  budget (`node.FULL_PATH_SECONDS`): a command that hangs fails the run with the end of its
  output, leaving time to push the database inside the job (D35).
- **`site deploy`** uploads `web/dist` with `npx wrangler@<site.wrangler_version>` running in
  `web/`, so the review Function (`web/functions/`) ships in the same deployment. It refuses a
  fixture build (`<html data-fixture="true">`) and skips the upload when the content hash (the
  build plus the Function's sources, ignoring the build's own timestamps) is the last deploy's
  (kept in the database, `meta` `site.deployed`).
- **Run integration:** `escapadinha run` exports, builds and deploys on its full path only
  (something the site shows changed, see [GitHub Actions](#github-actions-decisions-d25)), and
  deploys only when `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID` are set.
- **Old URLs:** `site crawl --sitemap <url or file>` checks every URL of a sitemap on the live
  site (no redirect followed: 200, or a 301 whose target answers 200; anything else is listed
  and the command exits 1). `--base https://<hash>.ondestaanocas.pages.dev` crawls a preview
  deployment instead, `--dist web/dist` a local build with its `_redirects`. The old Jinja site's
  sitemap, saved before the switch, is `docs/cutover/jinja-sitemap-2026-10-14.xml` (363 URLs):
  crawled clean on the live site every day of the cutover week (2026-10-14 to 2026-10-21), after
  which the Jinja code was deleted (#23 phase 2).

### Domain and redirects

- `site.base_url` is the one switch: canonical URLs, Open Graph, sitemap and robots.txt use it
  (through `meta.base_url` of the contract). `site.domain` names the final domain; `site build`
  reminds you while `base_url` isn't on it.
- **Old host → new domain** is a Cloudflare **Bulk Redirect** (account level, free, set up once
  by hand), because Pages `_redirects` can't match on the host (D19). It keeps path and query,
  so every old link opens the same page on the new domain.
- **`_headers`** (generated): `X-Robots-Tag: noindex` on `site.legacy_hosts` other than the
  `base_url` host, and on per-deployment `<hash>.<project>.pages.dev` URLs.
- **`_redirects`** (generated by `site build`, `website/routing.py`, 301): every older path of a
  page whose path changed (history in the database, `meta` key `site.paths`, by stable key:
  `deal:<id>`, `route:<key>`, `destination:<code>`, `origin:<code>`; an old
  `data/site_paths.json` is merged in), short `/promos/<id>` links, promotions no longer on the
  site → their route page, the old guides `/guias/<slug>/` → the tip or itinerary whose
  `legacy_path` names them (else `/dicas/`), and `site.redirects` from config. A rule never uses
  a path that is a page now (Pages applies redirects before files), never points at a path the
  build doesn't serve (left out before Cloudflare's 2000-rule limit counts) or at another rule
  (chains collapse to the final page); left-out rules are printed by `site build`. Within 10 % of
  the limit `site build` warns, above it the build fails instead of dropping old links. The paths
  a build implies are stored as `site.paths` only once it is live (after `site deploy`, or a
  deploy skipped as unchanged); a promotion that left the site is folded into its route's
  history (its old paths and `/promos/<id>` become old paths of the route page).

### Website data contract v1 (DECISIONS D27)

The Astro site (M3, `web/`, see below) is built from JSON files only. Their shape is a JSON Schema
(draft 2020-12) in [`contract/site/v1/`](contract/site/v1/); the Python export writes them and
the tests validate every export against the schemas.

```bash
uv run escapadinha export site-data                 # → site.data_dir (web/src/data)
uv run escapadinha export site-data --out DIR --no-new-links   # no partner-links API request
uv run escapadinha export fixtures --db data/escapadinha.db    # regenerate the committed fixtures
```

| File | Content |
|---|---|
| `meta.json` | Contract version, `generated_at`, latest run id, detector settings, list of files, counts, `fixture` flag |
| `labels.json` | pt-PT names from `i18n_pt.py` (airlines, airports + remote flag, route kinds, months, disclosures: `site`, `post` and, since D37, `affiliate` for the affiliate blocks) |
| `origins.json` | The Portuguese origins (name, slug, origin page path `/partidas/<slug>/`, active/dormant routes, low prices, live promotions) |
| `routes.json` | Every route: kind, status, rules, page path, typical low and plain average per departure month (null while the month has too few days), cheapest fresh offer, calendar (cheapest fresh offer per departure date, D30), counts |
| `destinations.json` | Destination hubs, city, stable hub path `/destinos/<slug>/` (a later same-name city takes its code, history in `site.paths` for 301s), airports, routes from Portugal, photo credit, image sizes and optional vertical focus (`photo.images`, `photo.focus_y`, D79, D98) |
| `promotions.json` | Approved deals, live and expired after approval (for `site.expired_promotions_days`, 30, after expiring): offer, typical low, paths, slide/thumb/OG image paths, tracked link (live only), expiry reason with the recheck price's observation |
| `low-prices/<ORIGIN>.json` | One origin's low prices for the explorer: compact rows `[obs, dest, price, dep, ret, found, fetched, airline, stops, airport, typical, link, baggage, found_at, link_kind]`; `link_kind` `airline` (D70) = the airline's own offer, `link` its own page, no commission |
| `pontes.json` | Every long weekend ("pontes", D31) of `content/holidays.yaml`, past ones too: holiday, days off, bridge day, travel window, one page path per origin. No prices, no display text (added within v1: older exports lack it) |
| `school-holidays.json` | The school breaks of `content/school-holidays.yaml` by network (continente, Madeira, Açores; D61), each with its official source, the travel window and one page path per origin; `breaks` is empty until a human sets `reviewed: true` in the file (added within v1: older exports lack it) |
| `affiliates.json` | Affiliate blocks (D37): each programme's brand (`esim`, `insurance`, `activities`; null while not configured) and one tracked link per (reviewed article, configured programme it lists). Since D73 also `programmes.hotels` and `destinations`: one tracked link per (destination hub, configured destination programme), no price. Added within v1: older exports lack it |

- **Raw values:** ISO dates, UTC timestamps, euros as numbers. pt-PT formatting is the site's job,
  with the names from `labels.json`. `found` (traveller) and `fetched` (us) are separate fields.
- **Traceable:** every price sits next to its observation id; typical lows and averages next to
  their route (recomputable); a promotion's typical low is its deal's stored baseline.
- **Links:** only from the partner links API (`pipeline.low_price_links` / `website_links`); the
  export creates missing ones (from the run's link budget, D24); the Astro build only reads them.
- **Size budget:** a low-price file holds at most `site.max_low_prices_per_origin` (1500) rows,
  biggest discounts kept, ~135 bytes per row (tested ≤ 160), one row per line, sorted and
  deterministic (stable diffs, gzip ~4× smaller).
- **Run integration:** the full path of `run` (D25) exports into `web/src/data` right before
  `site build` (the local disk, not R2; git-ignored).
- **Fixtures** (`contract/site/v1/fixtures/`, committed): ~10 routes from 3 origins of the real
  database, opened read-only and copied into memory. Booking links become
  `https://example.com/parceiro/<sub_id>`, photographers' names a placeholder. When no deal was
  approved yet, the copy marks the newest deal live and an expired one as approved before it
  expired, so both promotion states exist (`meta.fixture: true`: never deploy them). The
  committed set is an untouched export of run 1711 (2026-11-02, #52): `store pull` (or a copy
  of the bucket's database) first, then the command above, then repin the web tests that read
  values off the fixture JSON.

### The Astro package `web/` (DECISIONS D28)

The M3 website is a separate npm package in [`web/`](web/) (Astro 7, static output, Tailwind 4
with the design-system tokens). It reads only the contract JSON, so it builds and tests without
Python. It is the live site since the cutover (#23, D35): home page, promotion pages (live and
expired), route pages, origin pages and destination hubs (D30), the explorer and the ponte pages
(D31), itineraries and tips (D33), SEO (D34). The pipeline builds it with `escapadinha site build`
(above); the npm commands below are for working on it.

```bash
cd web
npm ci                     # Node >=22.23.4 (CI uses 22)
npm run typecheck          # tsc, strict: functions/ without Node types, then src/lib + test
npm test                   # vitest: builds the site from the fixtures and checks the HTML
npm run build:fixtures     # → web/dist from contract/site/v1/fixtures (test data, never deployed)
npm run dev:fixtures       # http://localhost:4321 on the fixtures
npm run build              # → web/dist from SITE_DATA_DIR (default web/src/data, git-ignored):
                           #   needs exported data first, see below; fails without it on purpose
                           # (every build is `astro build --force`: Astro's content cache misses
                           #  front matter schema changes, D37)
npm run lhci               # Lighthouse CI on web/dist (mobile, ≥ 0.9 perf/a11y/SEO)
npm run tokens             # regenerate src/styles/tokens.css + src/lib/tokens.ts after docs/design/tokens.json changes
```

- **Which build:** on a fresh checkout (and in CI) the build to run is `npm run build:fixtures`;
  `npm test` builds the same way. Plain `npm run build` is the build from real data: it reads
  `web/src/data` (or `SITE_DATA_DIR`) and **fails on purpose** while that folder is empty, so a
  site is never built from nothing or silently from the fixtures. To fill it, export the data from
  the repository root: `uv run escapadinha export site-data` (writes `web/src/data`), then
  `cd web && npm run build`, or `uv run escapadinha site build` for the whole step.
- **Data:** `SITE_DATA_DIR` (relative to `web/`) names the contract directory; without it the
  build reads `web/src/data` and stops with a clear message when it is missing. Every file is
  validated against `contract/site/v1/*.schema.json` (ajv) before any page renders; a mismatch
  fails the build naming the file and the field. A fixture build carries `<html data-fixture>`.
- **Pages:** `/` (trip search, observed drops or calendar fares, current promotions,
  Friday-to-Sunday choices when both departure times qualify, and one card per origin
  with its three biggest discounts among the low prices, or its cheapest routes when it has
  none, as links to route pages, never a booking link; the next three pontes; then the
  recently expired promotions as one card per route, the
  most recent, at most `site.home_expired_max` (6) with "+ N promoções nesta rota nos últimos
  30 dias" to the route page, D60), `/promos/feed.xml` (D67: an Atom feed of the live
  promotions, linked from every page), `/partidas/<origem>/feed.xml` for one airport,
  `/alertas/` and its separate drop feeds (D99),
  `/promos/` (the record: every live promotion, then every
  expired one of the last `site.expired_promotions_days` grouped by route, newest first;
  indexed only while a promotion is live; JSON-LD `ItemList` of the live ones, no Offer),
  `/promos/<id>-<origem>-<destino>/`
  (the path from the contract, same URLs as today), `/sobre/` ("Como funciona") and
  `/privacidade/` (linked from every footer), `404.html`, `robots.txt`, `sitemap.xml`,
  `og-default.png`. An expired promotion is `noindex`, has no booking button and says why (the
  recheck's reason).
- **Finding your way (D67):** the menu names every section (Promoções, Explorar, Partidas,
  Destinos, Roteiros, Dicas; `src/lib/nav.ts`) and marks the page's own; the footer is a site
  map with every origin page. Under a promotion: the route's other low prices while it is
  live, "Planeia a viagem" (the itinerary, the route's pages, up to four tips) and the other
  live promotions. An origin page leads with the live promotions that leave from it.
  `/destinos/` is grouped by kind, the destinations with a price found now first (the
  cheapest from any origin), the others as a compact list of names, and has a search box
  (`src/lib/list-filter.ts`).
- **The prices of now, by month (D68):** `/partidas/<origem>/meses/` lists, for each departure
  month, every destination at its cheapest price found now (`routes.json` `calendar`), the
  cheapest first, with "Preço baixo / habitual / alto" where the route's history can judge.
  They are not promotions and the page has no booking link: each row opens its route page.
  `uv run python scripts/low_price_funnel.py <copy.db>` measures, read-only, why the low-price
  list is the length it is (`docs/research/2026-12-04-low-price-tier.md`).
- **SEO (D34):** every page has its canonical URL (contract `base_url` + path), OpenGraph and
  Twitter tags (`og:type` `article` on itineraries and tips). `sitemap.xml` is written after the
  build from the built pages themselves (`src/lib/sitemap.ts`): every page with a canonical URL
  and without `noindex`, so expired promotions, empty or past pontes, empty listings, drafts, and
  route pages and hubs with no data of their own (`src/lib/indexable.ts`, D55) leave it by
  themselves (fixture build: 31 of 81 pages; every fixture route has data). `robots.txt` points at it. JSON-LD
  (`src/lib/structured-data.ts`): `WebSite` + `Organization` on the home page, `Trip` with an
  `Offer` on live promotions (the offer's own price, `data-obs`/`data-deal` on the block, never
  on an expired one), `Article` on itineraries and tips (`dateModified` = `last_checked`), and a
  `BreadcrumbList` with the visible trail (`Breadcrumbs.astro`) on promotion, route, origin,
  destination, itinerary and tip pages. Checked twice: `npm run typecheck` against the schema.org
  vocabulary (`schema-dts`), `web/test/seo.test.ts` with a JSON Schema per type (`test/jsonld.ts`).
- **Search widget and analytics (D34):** with `meta.search_widget` (config `site.search_widget`)
  route and destination pages get "Pesquisar outras datas": a "Pesquisar voos no Aviasales"
  button; the partner's script (`src/lib/search-widget.ts`) is added only when the visitor presses
  it (nothing from the partner loads before, as the privacy page says); never on the home page or
  promotions; nothing at all while unset (the fixture build). With `meta.analytics_token` every
  page gets Cloudflare's beacon script; null now (automatic setup at the edge). The site sets no
  cookies (a test fails on `document.cookie` in the build or the sources).
- **The hour a price was found (D59):** promotion cards and pages, a route page's cheapest offer
  and every low-price row say *Encontrado por um viajante a 01/11/2026 às 13:05* (Lisbon time;
  an airline's own price: *Preço publicado pela Ryanair a …*, `format.foundBy`, D70)
  when the exact time is known (contract `found_at`: the GraphQL match, D43, or the airline's
  own `priceUpdated`, D47), else the day as before. In the browser a few lines of our own
  (`src/lib/found-ago.ts`, from `data-found-at`) append *(há 2 h)*; nothing stored, nothing
  requested; without JavaScript the hour stays. The build never writes a relative time.
- **Price verdict (D58):** next to a route page's "Mais barato agora" and a live promotion's
  price: *Preço baixo para dezembro · mínimo habitual 55,50 €, comparado com o mínimo habitual que
  medimos nesta rota para esse mês*. Baixo = the low-price rule (`low_threshold`), alto = at least
  `site.price_insight.high_margin` (25 %) above the departure month's typical low, habitual in
  between; only on a mature month with confidence medium or high (`routes.json`
  `months[].confidence`), nothing otherwise (`src/lib/price-insight.ts`). Measured before shipping
  on a copy of the database (the PR of #80): over 14 days, 11 % of the route-days with a price
  had a month able to judge it; of those, 38 % baixo, 54 % habitual, 8 % alto.
- **Route, origin and destination pages (D30):** `/voos/<origem>-<destino>/` (the contract's
  `path`, the Jinja site's URLs): promotions on the route, recent low prices (biggest 5 discounts,
  by date, each with its found-on date, our first sight and its own partner link, the disclosure
  under the list), a calendar of the cheapest found price per departure day, the typical low per
  month ("ainda sem dados suficientes" while a month has too few days), a notice on dormant
  routes, links to the origin page and the destination hub. `/partidas/<origem>/`: every
  destination from that airport by kind, with the cheapest price found now. `/destinos/<destino>/`:
  every Portuguese origin with a route there, its cheapest price and best months (lowest typical
  lows). Index pages `/partidas/` and `/destinos/` (nav "Destinos"). Hubs and route pages link the
  city's reviewed itinerary when there is one (`src/lib/itinerary.ts`, `ItineraryLink.astro`);
  hubs also list the reviewed tips whose `destinations` name the city (`src/lib/related.ts`).
- **Itineraries and tips (D33):** MDX files in `web/src/content/itineraries/` and
  `web/src/content/tips/`; the file name is the slug, the page is `/roteiros/<slug>/` or
  `/dicas/<slug>/`, listed on `/roteiros/` and `/dicas/` and (the latest three of each) on the home
  page. Front matter (schemas in `src/lib/content.ts`, checked on every build, drafts included):
  `title`, `description`, `last_checked` (the day every fact was checked), `sources` (`title` +
  https `url` of the official pages), `best_months` (1–12), `reviewed` (default `false`); an
  itinerary adds `destination` (the city code, one itinerary per city) and `days`, a tip `topic`
  and optional `destinations`; `legacy_path` keeps an old site path for the cutover's redirects.
  **Only `reviewed: true` entries are built**, and a reviewed entry needs `last_checked` and at
  least one source; drafts show only in the dev server (`npm run dev` / `dev:fixtures`), with a
  "Rascunho" notice and `noindex`. Each article ends with "Factos verificados a <data>" and its
  sources. **No prices in content:** the pt-PT lint refuses "€", "EUR" and amounts in euros; link
  the official source instead. Test-only entries (`fixture: true`) live in
  `web/test/fixtures/content/` and are built only from fixture data. A fixture build builds the
  real reviewed entries too; there a test-only itinerary wins over a real one for the same city,
  and only test-only articles get (placeholder) affiliate links, so approving real content never
  breaks the fixture build, the web tests or the committed fixtures. The old "guia rápido" is now
  the tip `web/src/content/tips/voos-baratos.mdx` (`/dicas/voos-baratos/`, approved 2026-10-15;
  `legacy_path: /guias/voos-baratos-dicas/`).
- **The D114 articles:** four itineraries (`alicante-em-2-dias`, `breslavia-em-2-dias`,
  `catania-em-2-dias`, `memmingen-em-2-dias`), checked against every source by an independent
  read (75 statements: 69 confirmed, none wrong, 6 not confirmed and removed or reworded) and
  published on Miguel's instruction of 2026-12-28. Sixty-eight itineraries and nine tips in all.
- **The D78 articles:** twelve itineraries (`sao-paulo-em-3-dias`, `toronto-em-3-dias`,
  `boston-em-3-dias`, `rio-de-janeiro-em-3-dias`, `washington-em-3-dias`,
  `birmingham-em-2-dias`, `eindhoven-em-2-dias`, `miami-em-3-dias`, `dusseldorf-em-2-dias`,
  `nantes-em-2-dias`, `oslo-em-3-dias`, `helsinquia-em-3-dias`: destinations with prices and
  no itinerary), written on 2026-12-04 from official sources, checked against every source
  by an independent read (1338 statements confirmed, 14 corrected, 6 removed, 9 unread and
  taken out of the text), edited so that only what the sources say stays, and published on
  Miguel's instruction of the same day. Sixty-four itineraries and nine tips in all.
- **The D77 articles:** eleven itineraries (`nova-iorque-em-3-dias`, `luxemburgo-em-2-dias`,
  `manchester-em-2-dias`, `bristol-em-2-dias`, `faro-em-2-dias`, `hamburgo-em-2-dias`,
  `varsovia-em-3-dias`, `bilbau-em-2-dias`, `toulouse-em-2-dias`, `colonia-em-2-dias`,
  `basileia-em-2-dias`: destinations with prices and no itinerary), written on 2026-12-04
  from official sources, checked against every source by an independent read (1201
  statements confirmed, 38 corrected, 2 removed, none left to confirm), edited so that only
  what the sources say stays, and published on Miguel's instruction of the same day. A
  twelfth, `dubai-em-3-dias`, went through the same check and stays a draft by his decision.
  Fifty-two itineraries and nine tips in all.
- **The D76 articles:** twelve itineraries (`copenhaga-em-3-dias`, `malta-em-3-dias`,
  `atenas-em-3-dias`, `florenca-em-2-dias`, `munique-em-3-dias`, `zurique-em-2-dias`,
  `nice-em-2-dias`, `lyon-em-2-dias`, `bordeus-em-2-dias`, `istambul-em-3-dias`,
  `estocolmo-em-3-dias`, `frankfurt-em-2-dias`: destinations with prices and no itinerary),
  written on 2026-12-04 from official sources, checked against every source by an
  independent read (1292 statements confirmed, 49 corrected, 7 removed, none left to
  confirm), edited so that only what the sources say stays, and published on Miguel's
  instruction of the same day. Forty-one itineraries and nine tips in all.
- **The D75 articles:** twelve itineraries (`sevilha-em-2-dias`, `valencia-em-2-dias`,
  `malaga-em-2-dias`, `marraquexe-em-3-dias`, `veneza-em-2-dias`, `napoles-em-3-dias`,
  `bolonha-em-2-dias`, `marselha-em-2-dias`, `edimburgo-em-3-dias`, `cracovia-em-3-dias`,
  `budapeste-em-3-dias`, `praga-em-3-dias`: destinations with prices and no itinerary),
  written on 2026-12-04 from official sources, checked against every source by an
  independent read (1353 statements confirmed, 39 corrected, 9 removed, none left to
  confirm), edited so that only what the sources say stays, and published on Miguel's
  instruction of the same day. Twenty-nine itineraries and nine tips in all.
- **The D74 articles:** twelve itineraries (`amesterdao-em-3-dias`, `berlim-em-3-dias`,
  `bruxelas-em-2-dias`, `dublin-em-3-dias`, `genebra-em-2-dias`, `lisboa-em-3-dias`,
  `londres-em-3-dias`, `madrid-em-3-dias`, `milao-em-2-dias`, `porto-em-2-dias`,
  `terceira-em-3-dias`, `viena-em-3-dias`) and three tips (`aeroportos-secundarios`,
  `check-in-online`, `documentos-para-viajar`), written on 2026-12-04 from official sources,
  checked again against every source by an independent read the same day (722 statements
  confirmed, 19 corrected, 7 removed) and published on Miguel's instruction, with the
  statements still to confirm removed first. Each file's `# Re-check:` lines say what the next
  review looks at.
- **The #19 articles:** five itineraries (`barcelona-em-3-dias`, `paris-em-4-dias`,
  `roma-em-3-dias`, `madeira-em-3-dias`, `sao-miguel-em-3-dias`: the five destinations with low
  prices in the latest run) and five tips (`bagagem-de-mao`, `esim-ou-roaming`,
  `seguro-de-viagem`, `transportes-aeroportos`, `direitos-dos-passageiros`), each with at least
  three official sources, published (`reviewed: true`) at Miguel's request on 2026-10-15, to be
  read again by a second reader; open questions stay as `# TODO Miguel` lines in each front
  matter. To preview: `cd web && npm run dev:fixtures`, then http://localhost:4321/roteiros/ and
  `/dicas/`. The pt-PT review checklist (facts against the sources, no prices, tone, blocks, then
  `reviewed: true` + `last_checked`) is
  [docs/runbooks/rever-conteudo.md](docs/runbooks/rever-conteudo.md).
- **Affiliate blocks (D37):** an itinerary or tip places `<EsimBlock />`, `<InsuranceBlock />` or
  `<ActivitiesBlock />` where it fits in the MDX body (no import: the pages pass them,
  `src/components/mdx-components.ts`) **and** lists the programme in its front matter, e.g.
  `affiliates: [esim, activities]` (a block whose programme is not listed stops the build). Each
  block shows its pt-PT copy with the brand, the tracked link from `affiliates.json` (through
  `cta.partnerLink`: https only, `rel="sponsored nofollow noopener"`) and the block disclosure
  (`labels.json` `disclosure.affiliate`, "Publicidade: esta ligação é um link de afiliado…"); the
  logic is `src/lib/affiliates.ts`. The front matter must read the same for the site and the
  pipeline (`reviewed: true`, not `yes`; known programmes only): shared cases in
  `web/test/fixtures/content-gate-cases.json`. A programme not configured in `config.yaml`
  (insurance today), or an article whose link wasn't created yet, renders **nothing** and the
  build prints `[affiliates] <article>: <programme> block not shown: …`.
- **Scale:** `web/test/scale.test.ts` builds a synthetic dataset the size of the real data
  (`test/synthetic-data.ts`: 360 routes, 6 origins, 156 destinations, `meta.fixture: true`, made-up
  prices only ever shown in a temporary build) and checks page counts, the build-time budget
  (120 s; ~5 s measured for 528 pages), dormant notices, months without data, internal links and
  price traceability at that size.
- **Explorer** `/explorar/` (D31): without JavaScript, the first origin with low prices, every
  destination at its cheapest, by price; with it, a small island (`src/lib/explorer-island.ts`,
  ~5 KB, no framework) adds the filters: origin, maximum budget, departure month, nights range,
  direct only, weekends only (out Friday/Saturday, back Sunday/Monday of the same weekend: 1–3
  nights), Friday evening to Sunday (both departure times known), departure and return dates,
  pontes and school breaks. "Todos os preços" searches the route calendars instead of the low
  prices (`src/lib/calendar-search.ts`): no discount, no booking link, each result opens its
  route's calendar on the exact dates. The address keeps the filters, so a search can be shared; a
  filter that no longer exists stops the search until it is corrected (D86, D92). It fetches an
  origin's prices only when picked, from `/explorar/dados/<ORIGIN>.json` (the contract's low-price
  rows and calendar days, plus the names they need). Server and island share `src/lib/explorer.ts` (rules and result HTML).
  Check both the origin and the export timestamp before using a new file (D101).
  A site update offers a reload with the current filters. On small screens show
  the number of active extra filters and a shortcut to the matching destinations.
  Each result's headline links to its route page (the contract's route `path`).
- **Pontes** `/pontes/<feriado>-<ano>/<origem>/` (paths from `pontes.json`): one page per long
  weekend and origin with the low prices whose departure and return both fall inside the window;
  `noindex` while there are none (it then shows up to three calendar fares for those dates, D92). A ponte that has passed keeps its page, `noindex`, saying "Esta
  ponte já passou."; titles ("desde o Porto") use the article from config `origins_article`. The calendar is `content/holidays.yaml` (national
  holidays 2026–2027, Código do Trabalho art. 234.º/235.º; add the next year's dates before 2028).
- **Férias escolares** `/ferias-escolares/<férias>-<rede>/<origem>/` (paths from
  `school-holidays.json`, D61): the same page and rule for the school breaks of the continente,
  Madeira and the Açores (the window a day wider on each side), plus the explorer's "Férias
  escolares" filter and a line of links on each origin page. The calendar is
  `content/school-holidays.yaml`, one official text per network, with the articles' review gate:
  nothing is built without `reviewed: true`, which means every date was checked on the official
  text (done 2026-11-05: `docs/research/2026-11-05-ferias-escolares.md` has the dates, where
  they come from and the check). A changed or added date needs the same check.
- **Prices:** every price element carries `data-obs` / `data-deal` / `data-route` (also on `<head>`
  when the title shows a price); `web/test/traceability.test.ts` fails on any price string on a
  built page that isn't an amount of the referenced observation, deal or route in the contract,
  JSON-LD included (every `price` and every price string in a block, against the block's own refs).
- **Links:** `web/test/pages.test.ts` fails on any internal link (`a`, `link`, `img`) that doesn't
  resolve to a built page or file; every route page is linked from its origin page and its hub.
- **Booking links** come from the contract as given (never built here); `src/lib/cta.ts` shows a
  button only for a live price with an https link, always with `labels.disclosure.site` next to it.
  Low prices (route pages, explorer, ponte pages, the island) are drawn by one function,
  `src/lib/low-prices.ts`; a row whose partner link is not created yet (per-run link budget) says
  "Ligação de reserva disponível em breve." instead of a button.
- **pt-PT:** formats only in `src/lib/format.ts`, day arithmetic (weekday, nights, Lisbon day of
  an instant) only in `src/lib/dates.ts` (mirrors `i18n_pt.py`: "49,50 €", "sex, 6 nov",
  "12/10/2026 às 22:17" Lisbon time); `web/test/pt-lint.test.ts` fails on Brazilian words
  ("você", "celular", "equipe", …) or English UI text in the templates, and on every itinerary and
  tip (drafts too) also on euro amounts, decimal points ("3.5 km"), ISO or English dates,
  capitalised months ("6 de Novembro"), "20 %", "9 am" and the pt-BR gerund ("estou visitando").
- **Design:** `src/styles/tokens.css` is generated from `docs/design/tokens.json` and replaces
  Tailwind's default colours, fonts, sizes, radii and shadows (`src/lib/tokens.ts` is the same data
  for code: theme-color, the OG image, the review page; no other colour is allowed, a test checks
  it); fonts come from `assets/fonts/`
  through Astro's Fonts API (metric-matched fallbacks, `font-display: optional`): Fraunces' roman
  file preloaded on every page, the italic [title subset](docs/design/costa.md) only on the
  home page, Source Serif 4 at optical size 18 on itineraries and tips. Prices, labels
  and forms use the device's own sans (`font-ui`, D79). The logo comes from `assets/logo-light.svg`.
- **CI:** `.github/workflows/web.yml` runs on pull requests touching `web/`, `contract/`, the
  tokens, fonts or logo: `npm ci`, `npm run typecheck`, `npm test`, fixture build, Lighthouse CI (reports kept as an
  artifact). Measured locally on 2026-10-13: performance 0.94, accessibility 1, SEO 1 on all
  three page types; on 2026-10-14 (D30) route 0.91–0.93, origin 0.95, destination 0.95–1 (accessibility,
  best practices and SEO 1), and 0.92–0.98 on the full-size synthetic build's largest pages; (D31)
  the explorer 0.92 / 1 / 1 and a ponte page 0.95 / 1 / 1; (D33) the test itinerary and tip 0.95 / 1 / 1;
  (D34, 12 URLs with `/privacidade/` and `/sobre/`) performance 0.92–0.95, accessibility, best
  practices and SEO 1 everywhere.

## Visual directions (M2, issue #11)

Three candidate looks for Ponto Nómada, each as a home page and a promotion page built from
the real database and the cached photos. Miguel chose **A · Caderno de Viagem** (DECISIONS D20); the pages stay as the reference for #12. The look of today is "Calçada" (D79), described in the design system.

```bash
uv run escapadinha design directions               # writes output/directions/ (7 pages + photos)
uv run escapadinha design directions --deal-id 2   # choose the promotion shown on the promo pages
```

Open `output/directions/index.html` in a browser (double-click works; fonts load from Google
Fonts, so be online). For dark mode, switch the OS theme or use the "Tema" button on each page.
To view on a phone on the same network:
`uv run python -m http.server 8781 --directory output/directions --bind 0.0.0.0`.

| Folder | Direction |
|---|---|
| `a-caderno/` | A · Caderno de Viagem: editorial magazine (Fraunces + Source Serif 4) |
| `b-por-do-sol/` | B · Pôr do Sol: warm sunset/sea, closest to the brand sketch (DM Serif Display + DM Sans) |
| `c-quadro/` | C · Quadro de Partidas: airport departure board (Space Grotesk + JetBrains Mono) |

- **Real data only.** The DB is opened read-only. Prices are promotions (approved, published
  or expired; never new/rendered/rejected) and *preços baixos*: direct offers from the latest
  run, found inside the freshness window, below the route's typical low for that month.
  Expired promotions are marked and have no booking link. Every page carries the disclosure.
- **Palettes live in Python** (`design_directions/directions.py`) and are emitted as CSS
  tokens, so the WCAG contrast table on each page is computed from the same values. Body text
  pairs must reach 4.5:1 in light and dark (tests enforce it); text on photos is checked on
  its scrim over a white pixel (worst case).

## Affiliate links

Each deal gets **one tracked link** from the Travelpayouts partner links API, created at render
time for the **Instagram** Project (`affiliate.projects.instagram`, currently 584711 =
instagram.com/ondestaanocas; the older `affiliate.project_id` key still works). The link is short,
like `https://aviasales.tpo.lu/UQWMX2Ed`, and carries `sub_id=deal-<id>` so the dashboard shows
stats per deal. It's stored on the deal and reused on later renders.

The **website** uses its own Project once `affiliate.projects.website` is set (until then it shows
the deal's link). Its links are created by `export site-data` with `sub_id=site-deal-<id>` and cached
per Project in the database (`meta` key `site.links`, so a CI runner reuses them; an old
`data/site_links.json` is merged in). A website link that fails falls back to the deal's own
tracked link and is retried on the next build. A Project's URL can't change once it joined a
program, so a new domain or handle means a new Project (runbook steps 8–9).

**Low prices** get one link each, for the website Project (falls back to Instagram's), with
`sub_id=site-low-<observation id>`, stored in the `partner_links` table (in the database, so it
survives a CI runner; rows older than 30 days are pruned). A build only asks the API for low
prices without a stored link, biggest discounts first, within one budget per collection run:
`site.max_new_links_per_build` (300 = 30 requests; the API allows 100 requests/min, 10 links
each) for the run's site data export. The rest, and failures, wait for the next full path and
are shown meanwhile without a booking button ("Ligação de reserva disponível em breve.").

**Calendar searches** for the same observation reuse those Project links. The export can
ask for up to `site.max_new_calendar_links_per_run` further links (50 within the shared
300), after low prices and destination links. A complete matching original Aviasales
search with the expected EUR price is required. Start with route minima, then month
minima. New sub-ids use `site-calendar-<observation id>`. The partner may offer another
airport or price. A missing conversion leaves a local link to the click-only form,
when configured. `new_links=False` never requests a conversion.

**Affiliate blocks** in itineraries and tips (D37) link other Travelpayouts programmes the website
Project is connected to, configured in `config.yaml` (never in code):

```yaml
affiliate:
  programmes:
    esim: {brand: Yesim, url: https://yesim.tech}
    activities:
      brand: Tiqets
      url: https://tiqets.com
      destinations: {PAR: https://...}   # optional: a deeper page for an itinerary of that city
    insurance: null                       # not configured: the block renders nothing
```

`export site-data` creates **one link per (programme, reviewed article that lists it)** through
`PartnerLinksClient` for the website Project, with `sub_id=roteiro-<slug>` or `dica-<slug>` (one
per article: the dashboard shows what each article earns), one API request per article, and
stores it in the database (`meta` key `site.article_links`, with the brand page it was made
for: a new page in config gets a new link; entries of articles no longer published, programmes
no longer listed or configured, and other Projects are dropped on every write). Failures are kept
with their reason, left out of the site and retried by the next full path (the export only runs
there, like the website's deal links; a failed link alone doesn't trigger one). To connect insurance later: join a programme in
Travelpayouts for the website Project, then replace `insurance: null` with its `brand` and `url`
— a config change only (the next run takes the full path, since config.yaml is part of its
fingerprint).

**The hotel link** (D73, "Onde ficar") is a destination programme, not a block:

```yaml
affiliate:
  programmes:
    hotels:                               # null today: nothing is shown
      brand: <brand>
      url: https://<brand's site>
      search: https://<search page>?<parameter>={city}   # {city}: the hub's English city name
      destinations: {PAR: https://...}    # optional: a city's own page wins over the search
```

`export site-data` creates **one link per destination hub** the programme has a page for
(`pipeline.destination_links`, `sub_id=destino-<slug>`, meta `site.destination_links`), within
the run's link budget after the low prices' (the first export may need more than one run). The
site shows it on the destination hub and on live promotion pages (`affiliates.stayLink`,
`StayLink.astro`), with the affiliate disclosure and **without a price**: we have no hotel
price we can trace. Steps for Miguel: [docs/runbooks/hoteis.md](docs/runbooks/hoteis.md).

If conversion fails, the deal keeps **no** link. `affiliate_error` explains why, the CLI warns,
and the next render retries. There is deliberately no fallback to a hand-built `marker=` URL,
because Aviasales program term 1.4 only allows network tools.

## Database in Cloudflare R2 (DECISIONS D21)

With the four `R2_*` keys in `.env` (or Actions secrets), the bucket holds everything a run
needs between runs, so any machine (GitHub Actions, the PC) can run the pipeline. Without them
nothing changes: the database is `data/escapadinha.db` and objects live under `data/objects/`.

| Object | What |
|---|---|
| `db/escapadinha.db` | The database: a consistent copy made with the SQLite backup API, integrity-checked |
| `db/escapadinha.json` | Its metadata: `generation` (+1 per push), sha256, `pushed_at`, `pushed_by`, last run id |
| `archive/runs/<run>.json.gz` | Raw API responses per run (D18), written straight to the bucket |
| `backups/<YYYY-MM-DD>/escapadinha.db` | The database before the first run of that Lisbon day |
| `locks/run` | The run lock: `{owner, expires_at}` |
| `review/events/pending/`, `review/events/archive/<YYYY-MM>/` | Review decisions waiting / applied or refused (D26) |
| `review/snapshot.json`, `review/slides/<id>/` | The review queue for any UI, written by every run (D26) |
| `photos/<destination>-<number>.jpg` | The Pixabay photo cache (`assets/photos/`), uploaded when fetched (D25); the number is the photo's on Pixabay (D80; `<destination>.jpg` before it) |
| `photos-web/<destination>-<hash>.webp` | The site's 720 × 900 source portrait. The other sizes are created at build time (D79, D98) |
| `output/<date>/<deal or guide folder>/…` | Rendered slides, caption, meta (`output/`), uploaded when rendered (D25) |

A runner downloads a photo or a rendered folder the first time it needs it (rendering a slide,
building the site, the review page). The redirect history, the website's partner links and the
last deploy's content hash live in the database (`meta`). The full path of a run on the PC
uploads the photos and rendered folders it made before D25 that the bucket lacks.

`escapadinha run` then does: **lock → pull → daily backup → review events → collect … deploy → review snapshot → push → unlock.**
- The lock is created with a conditional write (`If-None-Match: *`), so only one run gets it. A
  run that finds it held prints `Another run is in progress (…): nothing done.` and exits 0
  without touching anything. A lock older than 60 minutes (a crashed run) is taken over with
  `If-Match`, and a run only deletes the lock while it still names it.
- The database is pushed even when a step fails halfway: what was collected is in it and its
  archives are already in the bucket. A copy that fails `PRAGMA quick_check` is never pushed
  or installed.
- `data/escapadinha.db.sync.json` remembers which generation the local file came from. If the
  local file changed on top of the bucket's current generation, the run uses it (and pushes it);
  if it changed on top of an older one, the run keeps it as `data/escapadinha.db.local-<time>`
  and uses the bucket's.

**On your PC** (stats): `store pull` before, `store push` after. `deal check` only reports with
R2 keys (nothing to push). Review decisions
(`review`, `deal approve/reject/published`) go to the bucket as events and need no push; pull first
so the deal you decide on is in your copy (they refuse while the bucket's database is newer).
- `store push` takes the run lock, so it refuses while a run is in progress. It also refuses
  when the bucket moved on since your pull (`The bucket has a newer database: generation N …`);
  pull first, or `--force` to overwrite.
- `store pull` refuses to drop local changes you did not push; `--force` discards them and
  keeps a `.local-<time>` copy.
- `store status` shows the bucket's generation, the lock, the backups and your local copy.

**First time** (after filling `.env`):
```bash
uv run escapadinha store check             # round trip with throwaway keys: put/get/list/delete + lock
uv run escapadinha store push              # uploads this PC's database as generation 1
uv run escapadinha store upload-archives   # raw archives from data/objects/ the bucket lacks
uv run escapadinha store status
uv run escapadinha run                     # pulls, backs up, collects, pushes
```

**Lifecycle rule (set once in the dashboard):** R2 → bucket → *Settings* → *Object lifecycle
rules* → add rule, prefix `backups/`, *Delete objects* after **30 days**. Nothing else in the
bucket expires.

**Restore from a backup:**
1. Stop the scheduled runs (`gh workflow disable pipeline.yml`: the scheduler Worker and its
   fallback leave a disabled workflow alone, D41) and check that
   `uv run escapadinha store status` shows `lock: free`.
2. `uv run escapadinha store restore 2026-10-13` (dates are listed by `store status`). The current
   local file is kept as `data/escapadinha.db.local-<time>`.
3. Check it (`uv run escapadinha stats LIS-LON`, `uv run escapadinha review`), then
   `uv run escapadinha store push`. It becomes the next generation; runs pull it from then on.
4. Turn the schedule back on (`gh workflow enable pipeline.yml`).

Without the CLI: download `backups/<date>/escapadinha.db` from the R2 dashboard to
`data/escapadinha.db`, then `uv run escapadinha store push --force`.

## GitHub Actions (DECISIONS D25)

`.github/workflows/pipeline.yml` runs `escapadinha run` every 30 minutes, dispatched by the scheduler
Worker (see *Schedule* below, D41), on `ubuntu-latest`: lock → pull the database from R2 → daily
backup → (monthly discovery) → collect → recheck → detect (+ the queue against today's typical
lows, D40) → publish due posts (D32) → **full path
only when needed** → push → unlock.

- **Fast path, full path.** After detection the run compares a fingerprint of what the public
  outputs show with the one stored at the last full path (from the export it deployed, not
  re-read afterwards): promotions (id, status, link), the
  site data exactly as the next build would read it (computed in memory, without the run id,
  timestamps and counters no page shows), routes (key, status, name), the Lisbon date, and the
  code, config and content (the Python package, `config.yaml`, `content/`, the web package's
  sources and lockfile, the logo and fonts). If anything changed it takes the full path (render new deals, and again the slides of a
  promotion whose page moved to a recheck's price, D66: `Render: 1 rendered again at their page's
  price (deals 412)` → approve by the
  rules (D46) → export the site data → `site build` (Astro) → deploy when the content changed); otherwise it ends there.
  A live promotion's "verificado a" moves on recheck. The last general collection's
  `meta.run.finished_at` drives the warning for stale data and is included even if the
  fares stay the same. When the site data is the *only* change the site is rebuilt at most
  every `site.refresh_min_gap_minutes`
  (120). The log says which and why:
  `Path: fast (nothing the site shows changed)`, `Path: fast (site data changed, rebuilt at most
  every 120 min (last full path 40 min ago))`, `Path: full (changed: promotions, site data)`,
  `Path: full (forced with --full)`. A full path that fails records nothing, so the next run
  tries again. A render that fails (no browser on the runner) is the one failure that does not
  stop the rest (D64): the report says `Render: failed (…)`, the new deal stays unrendered, the
  site is still exported, built and deployed (expiries and prices reach it), and the run ends
  failed, so the next one renders. The first run after Lisbon midnight is always full, so typical lows and
  "Atualizado a" are at most a day old.
- **Duration and status.** Every run ends with `Run ok in 1 min 52 s.` and writes the same to the
  run's summary page (status, duration, collection counts, path and reason). A failing route or
  month is listed and the run goes on (`partial`). A degraded collection (D108: every request
  failed, a refusal, skipped scopes or more than 10% missing) fails the job at the end (exit 1).
  The database is pushed in every case.
- **No overlap.** `concurrency: pipeline` queues a run behind the one in progress (never cancels
  it); the R2 lock also keeps the PC out. Job timeout 45 min, below the lock's 60 min.
- **Caches.** uv's cache (setup-uv) and the Chromium download (`~/.cache/ms-playwright`, keyed on
  `uv.lock`). Chromium and its system libraries are installed only when slides are rendered
  (`ESCAPADINHA_INSTALL_BROWSER=1`: `playwright install --with-deps chromium` the first time a
  renderer opens), so the fast path never pays for it. When apt fails, the browser is installed
  alone (D64: the runner image has Chromium's libraries; apt only adds fonts for scripts the
  slides never use). Node 22 for the full path's `npm ci`, the
  Astro build and `npx wrangler`; the fast path never runs npm. npm's download cache (`~/.npm`,
  keyed on `web/package-lock.json`) is restored on every run (a few seconds) and saved only after
  a full path that ran `npm ci` on a cache miss (`npm_ci=true` in `$GITHUB_OUTPUT`, D35).
- **Tests on pull requests (D64).** `.github/workflows/tests.yml` runs `uv run pytest` on every
  pull request, whatever it touches: the browser test (Chromium through the pipeline's own
  install), the scheduler Worker's Node tests and the crawl of the real Astro build (`npm ci`
  in `web/`). It holds no secret, so a fork's pull request can run it. `web.yml` stays the web
  package's own check. Neither is a required check until `master` is protected (*Settings* →
  *Branches*): only Miguel can set that.
- **Secrets:** repo → *Settings* → *Secrets and variables* → *Actions* → *New repository
  secret*, one per `.env` key: `TRAVELPAYOUTS_TOKEN`, `TRAVELPAYOUTS_MARKER`, `PIXABAY_API_KEY`,
  `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`, `R2_ENDPOINT`, `R2_ACCESS_KEY_ID`,
  `R2_SECRET_ACCESS_KEY`, `R2_BUCKET`, and optionally `INSTAGRAM_ACCESS_TOKEN`,
  `INSTAGRAM_ACCOUNT_ID` (unset: due Instagram posts wait, D36). They reach the run as
  environment variables (there is no `.env` on the runner); GitHub masks them in logs and the
  workflow never prints them.

**Run it by hand:**
- Web: *Actions* → *Pipeline* → *Run workflow* (tick *Full path* to render, build and deploy
  even when nothing changed).
- Terminal:
  ```bash
  gh workflow run pipeline.yml                # like the schedule: the run decides fast or full
  gh workflow run pipeline.yml -f full=true   # full path
  gh run watch                                # follow the run that just started
  ```
  `full=true` is what the review Function sends after a decision (D62); it always takes the full
  path. The workflow has no other trigger.

### Schedule (DECISIONS D41)

GitHub's own cron is best effort (the 2-hourly one fired 4.4–6.8 h apart), so `pipeline.yml` has
no `schedule`. Every routine run is a `workflow_dispatch` with `full: false`:
- **The scheduler Worker** (`workers/scheduler/`, Cloudflare Workers free plan): a Cron Trigger
  `17,47 * * * *` (UTC, every 30 minutes since D46; 2-hourly before) dispatches `pipeline.yml` on
  `master`, unless a run of it was created in the
  last 20 minutes (a review decision, a manual run, the fallback) or the workflow is disabled. One
  line per tick in its Workers Logs: dispatched, skipped (and which run served the tick), or why
  the dispatch failed. The token is the Worker secret `GITHUB_ACTIONS_TOKEN` (fine-grained,
  this repository only, Actions: Read and write); it never reaches a log.
- **The fallback** (`.github/workflows/pipeline-fallback.yml`): GitHub's cron every 6 h runs the
  same tick with Node and its own `GITHUB_TOKEN`, and dispatches only when no run started in the
  last 3 h, i.e. when the Worker missed its runs. Then the job fails on purpose, so GitHub e-mails
  you. With a working Worker it never dispatches (a skipped tick leaves at most 50 min).
- **The run log** warns when the previous collection started more than 2 h before this run:
  `Warning: the previous run (#57) started 5 h 07 min ago, more than 2 h: the half-hourly schedule
  missed runs. …` (also in the run's summary). It also warns when the last daily pass is more
  than 30 h old (D42, see *What a run collects*).
- **Pause everything:** `gh workflow disable pipeline.yml` (the Worker and the fallback skip a
  disabled workflow); `gh workflow enable pipeline.yml` to resume.
- **Deploy (by hand, rarely):** from `workers/scheduler`, `npx --yes wrangler@4.149.0 login`, then
  `npx --yes wrangler@4.149.0 deploy`, and once `npx --yes wrangler@4.149.0 secret put
  GITHUB_ACTIONS_TOKEN`. The pipeline's Cloudflare token can only deploy Pages, so there is no CI
  job for it. Step by step, with the token and the check: **[docs/runbooks/agendamento.md](docs/runbooks/agendamento.md)**.
- **Tests:** `node --test` in `workers/scheduler` (no dependencies; `uv run pytest` runs it too).

**Minutes used.** The repo is public, and GitHub does not meter standard GitHub-hosted runners
(`ubuntu-latest`, the only kind we use) in public repositories: the pipeline's minutes cost
nothing and there is no monthly quota to run out of. The figures below matter only if the repo
ever goes private (GitHub Free: 2000 Linux minutes a month, Actions stop when they end, D41 lists
the knobs). **GitHub rounds each job up to the whole minute**. Measured on 10-13..15,
before the daily pass (1,080 requests a run): a pipeline run took 1.7–3.4 min of wall time and
billed 2–4 minutes (one took 6.2 and billed 7), 3.2 on average. With D42 a day has one pass of
2,160 requests (~4 min of them, ~5 billed) and 11 regular runs of 717 (about a third shorter,
~2.2 billed), so the 2-hourly pipeline used ≈ **1000 min/month**. **With the 30-minute runs
(D46) it is 48 runs a day, about 3 200 min/month**, free while the repo is public (in a private
repo that is over Free's 2 000: a spending limit for Actions, account → *Settings* → *Billing and
licensing* → *Spending limits*, about 10 USD/month at 0.008 USD per Linux minute, or the
pipeline stops when the quota ends). The rebuild throttle keeps most runs on the fast path
(~2 min); the fallback's checks (≤ 4 a day, 1 min each) and the Web CI on pull requests
(7–10 min a run) come on top.
- One run: *Actions* → the run → *Usage* (under *Run details*) shows its billable time; the
  summary shows our own `Duration`.
- The month: your account → *Settings* → *Billing and licensing* → *Usage*, filtered on Actions.
- `gh run list --workflow pipeline.yml --limit 12` lists the last day's runs with their elapsed time.

**PC task: retired.** The Windows scheduled task was retired on 2026-10-15 (#43). The script
below stays for emergencies (it takes the same R2 lock, so it never overlaps a run on Actions);
`Get-ScheduledTask -TaskName "Escapadinha collect"` reports that no such task exists.

## Scheduling on the PC (Windows Task Scheduler, retired)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\register-task.ps1                # every 2 h, all day
powershell -ExecutionPolicy Bypass -File scripts\register-task.ps1 -EveryHours 1
powershell -ExecutionPolicy Bypass -File scripts\register-task.ps1 -Unregister
```
Each run takes about 2 minutes (8 requests at a time, D24; the day's pass about 4) and makes one
API call per asked route and month (D42, at 360 routes: 2,160 on the day's pass, ~717 on the
others; plus ~25 once a month for discovery). Runs missed while the
PC sleeps start when it wakes. Output is appended to `logs/run-<date>.log`, ending with
`---- exit N ----`.

## Guides ("guia rápido")

The website's tips and itineraries are MDX in `web/src/content/` (see "The Astro package", D33);
the YAML guides below only feed the Instagram carousel (`render guide`); the old Jinja site's
`/guias/<slug>/` URLs 301 to the tip naming them in `legacy_path`. Add `content/guides/<slug>.yaml` with a title, 3–8 tips, CTA, caption and hashtags (see the
sample). Guides are hand-written. Set `reviewed: true` after checking the facts; the CLI
warns until then. `photo_destination` picks a cached photo (for example `LIS`; add its
number under `photos.pins`, or a query under `photos.queries`, and run `photos fetch --dest LIS`).

## Fonts and branding

The look is the **design system** in [docs/design/design-system.md](docs/design/design-system.md)
("Calçada", DECISIONS D79, D22): type, colour tokens (light/dark, contrast table), spacing,
components (price block, cards, place rows, the waves, tag, notice, …), photo treatment and tone of
voice.

- **Tokens:** values live in `src/escapadinha/renderer/tokens.py`; `docs/design/tokens.json` is the
  Tailwind-ready copy for the website. After changing a token, regenerate it:
  `uv run python -c "from escapadinha.renderer import tokens; tokens.write_json()"` (a test fails
  if it is stale or a colour pair drops below WCAG AA), then `npm run tokens` in `web/` for the
  Astro site's Tailwind theme and `TOKENS` module (`test_web_tokens.py` fails until you do).
- **Fonts:** Fraunces (places, headlines) and Source Serif 4 (articles, slides), SIL OFL 1.1, self-hosted as
  WOFF2 in `assets/fonts/` with their licences. The slides inline them, so rendering works offline.
- **Logo (provisional):** `assets/logo-light.svg` (on paper) and `assets/logo-dark.svg` (on photos
  and dark slides). The designer's logo (M6) replaces both files.
- **Slides:** deal = cover (photo + white panel with price, dates, "encontrado a"), ficha (details,
  found vs checked), CTA (dark, disclosure). Guides: photo cover, paper tip pages, dark CTA.
- The `brand` block in `config.yaml` sets the name, tagline and handle.

## Tests

```bash
uv run pytest               # all tests (the 'browser' test renders real PNGs, ~3 s)
uv run pytest -m "not browser"
```
- The suite runs on a pinned clock (D54, `tests/clock.py`): `db.utcnow()` reads
  2026-10-24 12:00 UTC at the start of the session plus the real time elapsed, so the tests'
  fixed trip dates (November 2026) never age, whatever the real date. `test_clock.py` fails on
  any other read of today's date in `src/` or `tests/`.
- `tests/fixtures/prices_for_dates_LIS_LON.json` is **synthetic** and covers the edge cases.
- `recorded_prices_for_dates_LIS_LON_2026-11.json` is a real response recorded on 2026-10-12.
- The object store contract (`test_objects.py`) and the database sync (`test_sync.py`) run against
  both the local store and `S3ObjectStore` on moto's in-process S3 mock: no network, no bucket.
- `test_actions.py` drives `escapadinha run` as Actions does (fast/full path, a failing route,
  the step summary) and builds the site on a "fresh runner" that only has the bucket, checking
  it is byte-for-byte the PC's site (npm faked: `test_web_build.FakeNpm` writes a page per
  contract path); `test_workflow.py` checks the workflow file (triggers,
  concurrency, timeout below the lock TTL, secrets never printed).
- `test_scheduler.py` (D41): the scheduler Worker's `wrangler.toml` against the workflows it
  dispatches, the fallback workflow, the skip windows against the run log's 3 h warning, and
  the warning itself; it also runs the Worker's own `node --test` (skipped without Node): the
  dispatch request, the skip rules and the token never logged, on a fake GitHub.
- `fixtures/discovery/` holds real catalogue and supplement payloads recorded on 2026-10-13,
  trimmed to the rows the tests need (`RECORDED.txt` lists the URLs and what was kept).
- `fixtures/schema_v5.sql` and `schema_v7.sql` are older schemas, to test the upgrades.
- `test_graphql.py` (D43): the GraphQL client (token, trip window, a refusal or a silent API ends
  the queries (D112), the 60/min limiter under 8 workers) and the pure offer match on the probe's real row shape; `test_enrich.py`: a run
  enriches only its matched low prices and candidates, never a price, archives the answers under
  an `enrich` run, keeps unmatched offers unknown, and the v13 → v14 upgrade.
- `test_demand.py` (D45): the JSON-stat parser on the real Eurostat answer saved in
  `fixtures/eurostat_avia_par_pt.json` (missing cells skipped), partner airports summed into a
  city, the twelve-month window and the zero months, the rank, the client, the discovery that
  stores the figures and archives the answer (a failed fetch reported, the old figures kept), the
  day's pass narrowed by rank (plan and `run_collect`), the v15 → v16 upgrade and the export.
- `test_outcomes.py` (D56): the expiry kind of every recheck verdict and the time each expiry
  stores, the SQL CHECK against `EXPIRY_KINDS`, the v18 → v19 backfill per known reason, `deal
  check` on an expired deal, survival with censoring on hand-made deals, slices and bands with
  empty groups, the Markdown (dashes, the cache caveat) and JSON, breadth, the database seam, and
  the `outcomes` command, which leaves the file untouched.
- `test_backtest.py` (D44): the detector backtest on a synthetic database: the copy is
  read-only, run selection by id or by day, one flag per candidate, failed cycles and
  re-entries (D112), the 24 h recheck and the hindsight check, the new-low rule, the presets, the Markdown and JSON, `--state` and the script.
- `test_traceability.py` (normal run, no browser) builds a database with promotions (live,
  expired, new), low prices and typical lows, renders every caption, and fails
  on any price string that isn't a referenced observation's price, a referenced deal's stored
  baseline or recheck price, or a typical low computed from the referenced route's observations.
- `test_site_data.py` validates the JSON export and the committed fixtures against
  `contract/site/v1/*.schema.json`, traces every price in the export the same way (a guard fails
  when a schema gains a price field the checker doesn't know), and tests the size budget.
- `test_affiliate_blocks.py` (D37): the affiliate blocks' links through the export with the
  partner links API mocked (one per programme and reviewed article, sub_id per article, created
  once, a city page from config, failures retried, drafts and test-only entries left out, stale
  links pruned), the programme config's validation, the shared front matter cases
  (`web/test/fixtures/content-gate-cases.json`, also checked by `web/test/content.test.ts` with
  the zod schemas and Astro's YAML parser), and that the hand-added `affiliates.json` and
  `disclosure.affiliate` fixtures are what the export writes for the fixture content.
  `web/test/affiliate-blocks.test.ts` checks the rendering on the fixture build (eSIM and
  activities shown where placed, insurance absent with the build's warning) and on the
  configured build (insurance with a fake brand; activities configured without a link: absent,
  with a warning). The hotel link (D73): the same Python file (search template, one link per named hub,
  the budget, forgotten when not configured) and `web/test/stay-link.test.ts` (hub and live
  promotion pages only, never an expired one, no price).
- `test_web_tokens.py` fails when `web/src/styles/tokens.css` or `web/src/lib/tokens.ts` no longer
  matches `docs/design/tokens.json` (run `npm run tokens` in `web/`).
- `test_web_build.py`: `site build` (npm ci only when needed, the export's path, promotion
  images, `_redirects`/`_headers` for renamed, dropped and old guide pages, config rules, the
  full path's time budget with a fake clock and subprocess) and
  `site deploy` (from `web/`, refuses a fixture build, skips a rebuild that only moved
  timestamps), with npm and wrangler faked.
- The web package has its own tests: `cd web && npm test` (see "The Astro package"), including the
  review Function's (`web/test/review/`: Access token checks, events validated against
  `contract/review/v1/event.schema.json`, the dispatch, the page).
- `test_live_check_cases.py` and `web/test/review/live-check.test.ts` run the same cases
  (`contract/review/v1/fixtures/live-check-cases.json`) through the pipeline's live check and the
  Function's port: both must agree, on prices, stop counts, the pt-PT reason shown when the
  provider fails (rate limit, HTTP error, error payload, no answer, no token) and the request
  itself (`queries`: `direct=true` on nonstop-only routes, D39).
- `test_review_rules_cases.py` and `web/test/review/rules.test.ts` check `review.py`'s tables and
  `check_decision` and the Function's `rules.ts` against `contract/review/v1/fixtures/review-rules.json`.
- `web/test/colours.test.ts` fails on a raw colour (hex, `rgb()`, `hsl()`) in `web/src/` or
  `web/functions/` outside the generated `tokens.css` / `tokens.ts`.
- `test_crawl.py`: the crawl against a build and the live site (respx), and the cutover's check:
  the real Astro build (npm) from a database with the old site's redirect history, the old
  sitemap's URLs (`docs/cutover/`) plus an expired promotion and a Jinja guide, every one a page
  or a 301 to one (skipped without `web/node_modules`).
- `test_review_function_deploy.py`: `site deploy` uploads the Function with the Astro build, a
  Function change redeploys and takes the full path.
- `test_posting.py`: slot allocation and the daily cap with an injected `now` (summer/winter time,
  both clock-change Sundays, Lisbon vs UTC midnight), the upgrade from `schema_v5.sql`/`schema_v7.sql`,
  queueing on an applied approval, the publish step (dry run, expiry/rejection cancels, waiting
  for a recheck, publisher errors, one Instagram post per run), `queue list` and the run order.
  The WhatsApp text is checked in `test_captions.py` and by the traceability test.
- `test_instagram.py` (D36): the Instagram publisher through `run_publish` with the Graph API and
  the site's HEAD answers mocked by respx (a fake Graph that keeps containers and media):
  carousel then story, status polling of children and carousel (IN_PROGRESS → FINISHED with
  backoff, still in progress → wait and resume, ERROR → retried with new containers), the
  publishing limit, images not yet deployed → wait, behind an https redirect → live, an http one
  → not, still missing a day after the slot → failures until cancelled, a crash between publish
  and recording → adopted by caption (the first attempt's, even if the rendered text changed),
  never reposted, story failure and the story window, error mapping (cancel/wait/retry), invalid,
  refused (190 on any call, Facebook Login) and expired tokens, refresh (< 10 days → refreshed,
  ≥ 10 → not; unknown expiry → after a day; a stored token refreshed in turn), the stored token
  and its notice, Facebook Login's host, missing secrets → wait (not a dry run), the `published`
  decision, `instagram token`. The schema v11 upgrade and the story-status CHECK are in
  `test_posting.py`.
- `test_telegram.py` (D38): the Telegram publisher through `run_publish` with the Bot API and the
  site's HEAD answers mocked by respx: the photo message (cover JPEG, WhatsApp text, message id
  and t.me link, no `published` decision), the cover not deployed yet → wait, then failures after
  a day, 429 → wait, 401 → wait with a notice, refused channels (400/403) → wait with a notice
  until a message goes out, a photo Telegram couldn't fetch and 5xx → retried, a lost answer
  (read timeout, protocol error, a proxy's 502 page) → cancelled and never resent, no connection
  → retried, a send record adopted after a lost database or cancelled without its answer, the
  1024 UTF-16 caption limit, the token in no log, reason, database row or stored object,
  `queue retry` (local at once, with R2 by the next run, refused without a lost send, never
  requeueing a later cancellation), the link in `queue list` and `deal check`, the config
  validator, the publisher registry, a malformed or missing channel secret → wait (the run still collects). The
  error texts follow the Bot API's (refused channel → wait, permanent → cancel, transient photo
  → retry). The schema v12 upgrade is in `test_posting.py`.

## Data sources and terms

- **Travelpayouts / Aviasales Data API**: a cache of prices users found recently (not live).
  The limit is 600 req/min on v3 endpoints, 60 req/min on the GraphQL endpoint (`/graphql/v1/query`,
  used only to enrich stored offers with baggage and agency, D43; same cache, same terms). Route discovery also reads the public data files
  (`data/routes.json`, `data/airports.json`, `data/pt/cities.json`) and `v1/city-directions`.
  Each item's link carries `search_date`, the day a
  user found the price, which can be several days old. Captions state both that date and when
  we checked it, and that prices change. Times are UTC, so trip dates are taken from the link's
  local dates.
- **Ryanair fare finder** (D47): `https://www.ryanair.com/api/farfnd/v4/roundTripFares`, the
  JSON ryanair.com's own Fare Finder calls; no key, no terms page of its own (Ryanair's website
  terms forbid automated access: a contractual risk Miguel accepted on 2026-10-24, kept small by
  D47's rules: low volume, an identifying user-agent, no retries, a pause at the first wall, and
  links that send the traveller to ryanair.com). Prices are stored as returned, with Ryanair's own
  `priceUpdated` as the found time.
- **Google Flights** (D48, the PC probe only): the public search page, read in a visible Chrome
  on Miguel's own PC at a human pace, never from a server; Google's terms forbid automated
  access, a contractual risk Miguel accepted on 2026-10-24 under D47's rules (one search at a
  time, nothing hidden, a wall pauses the probe). Prices are stored as shown, per seller, as a
  comparison that never becomes a promotion or a link.
- **Kayak** (D49, the PC probe only): kayak.pt's public results page, read like Google Flights
  above (one search at a time, in a visible Chrome at home, nothing hidden, a wall pauses the
  engine); Kayak's terms forbid automated access, the same contractual risk under the same rules.
  Prices are stored as shown (the cheapest booking site's price for the itinerary, which the page
  does not name), as a comparison that never becomes a promotion or a link.
- **Eurostat `avia_par_pt`** (D45): passengers carried per month on each airport pair with a
  Portuguese airport (compiled by INE from ANA and ANAC data), through the public dissemination
  API (JSON-stat, no key, one request a month). Eurostat's copyright notice authorises reuse of
  its statistical data for commercial and non-commercial purposes provided the source is
  acknowledged: the site's "Como funciona" page says "Dados de passageiros: Eurostat,
  avia_par_pt, reutilização autorizada com indicação da fonte". Used for demand only, never for
  prices. ANAC's and ANA's own publications allow no reuse and are not read (research A13).
- **Pixabay**: free commercial use under the Pixabay Content License. The API forbids
  hotlinking, so photos are downloaded once and cached, and every caption credits the
  contributor. Standard keys get `largeImageURL` (max 1280 px, slightly upscaled to
  1080×1350). Approved full API access unlocks `fullHDURL`, which is used automatically.
- Affiliate disclosure ("Publicidade · … links de afiliado …") appears on every deal caption
  and on the CTA slide.

See [DECISIONS.md](DECISIONS.md) for why these were chosen and the v2/v3 roadmap, and
[LAUNCH_CHECKLIST.md](LAUNCH_CHECKLIST.md) for what must happen before the first public post.
