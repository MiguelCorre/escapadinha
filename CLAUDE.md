# CLAUDE.md

Travel-deals pipeline for the Portuguese market: collect → detect → render. Approved promotions are queued for posting (D32): Instagram
through the Graph API when its secrets are set (D36), Telegram through the Bot API likewise (D38).
See README.md for usage and DECISIONS.md for rationale and the roadmap. Vocabulary: GLOSSARY.md.
v2 work is tracked as GitHub Issues (spec #1, tickets #2–#24): conventions in docs/agents/.

## Commands
- `uv run pytest`: all tests, in parallel (pytest-xdist, `tests/conftest.py` picks the number;
  under four files or with `-k`: one process). `-m "not browser"` skips the Playwright render test.
  `.github/workflows/tests.yml` runs all of them on every pull request (D64: no path filter,
  no secret; Chromium through `renderer.ensure_browser`, as in a pipeline run).
- `uv run escapadinha <cmd>`: CLI (`init-db`, `collect`, `recheck`, `detect`, `enrich`, `stats`, `outcomes`, `routes list|discover`, `photos fetch`,
  `render deals|guide|social`, `run [--full]`, `review`, `deal check|approve|reject|published`, `auto-approve`,
  `special-offers`, `airlines`, `probe setup|run|status` (the PC, D48, D49), `queue list|retry`,
  `instagram token`,
  `site build|preview|setup|deploy|crawl`, `export site-data|fixtures`,
  `store status|pull|push|restore|upload-archives|check`).
- `uv run python scripts/backtest_detector.py data/escapadinha.db [--preset data-reliability|d44|stays|churn|probe]
  [--runs 19-57 | --days 14] [--candidates --state --json out.json]`: the detector backtest (D44),
  read-only on a database copy (`escapadinha.backtest`); `store pull` first. `stays` (D52)
  compares the kinds' nights ranges with the per-destination ones in config; `churn` (D53) the
  recheck tolerance and the re-flag margin with none; `probe` (D65) the probe's prices
  against the cache's deals of the same trip (`docs/research/2026-11-11-probe-expiry.md`).
- `uv run escapadinha outcomes [--days 14] [--json out.json] [--db copy.db]`: the promotion
  outcomes report (D56), read-only on an in-memory copy (`backtest.open_copy`).
- `uv run python scripts/audit_flights.py <copy.db> --days 30` and
  `uv run python scripts/backtest_drops.py <copy.db> --days 14` run offline. Scope, baseline
  and limitations are in `docs/research/2026-12-27-auditoria-ponto-nomada.md`.
- `uv run python scripts/export_reading.py --site web/dist --output output/pdf/guias.zip`
  makes the A5 copies of the guides from a non-fixture build with its photos.
- Set `PYTHONIOENCODING=utf-8` in Git Bash on Windows so pt-PT output prints correctly.
- Web package (`cd web`): `npm ci`, `npm run typecheck` (strict tsc: `tsconfig.functions.json`
  without Node types, `tsconfig.typecheck.json` for `src/lib` + tests), `npm test` (vitest: projects `unit`, no built
  site, `site` and `browser`; its builds are kept by a hash of their sources, `test/site-cache.ts`, D115), `npm run
  build:fixtures` / `dev:fixtures` (the build on a checkout), `npm run build` (reads
  `SITE_DATA_DIR`, default `web/src/data`; fails on purpose until `escapadinha export site-data`
  fills it; `escapadinha site build` does npm ci + build + images + routing), `npm run lhci`,
  `npm run tokens`. `npx vitest run test/review` runs only the review Function's tests.
- The probe's container (D50): `docker compose -f docker/probe/compose.yaml build` (after every
  change: the code is baked in) and `… run --rm probe setup|run|status`; Chrome for Linux on
  Xvfb (headed), profile in the volume `pontonomada-probe`, `.env` only at run time
  (`tests/test_probe_docker.py`).
- Scheduler Worker (`cd workers/scheduler`, no dependencies): `node --test` (`uv run pytest` runs it
  too); deployed by hand only, `npm run deploy` (D41, `docs/runbooks/agendamento.md`). Wrangler's
  version has one source, config `site.wrangler_version`: every `wrangler@<version>` written in
  the repo (the Worker's `package.json`, the docs' commands) must equal it (`tests/test_scheduler.py`).

## Rules
- **Never fabricate prices.** Observations come only from API payloads. No seed/demo data
  outside tests (tests use `tmp_path`). Every deal must trace to `price_observations.id`.
  Every element on the site that shows a price carries `data-obs`, `data-deal` or `data-route`;
  `tests/test_traceability.py` fails on any price string in a caption it can't trace (the same
  checker guards the export in `tests/test_site_data.py`; pages: `web/test/traceability.test.ts`).
  In the website JSON (`contract/site/v1`, D27) every price is an `eur` field next to its
  observation id, route key or deal id; a new price field must be taught to the checker in
  `tests/test_site_data.py` (a guard fails otherwise).
- The Astro site in `web/` (D28) reads only the contract JSON from `SITE_DATA_DIR` (default
  `web/src/data`, git-ignored; tests and Lighthouse CI use `contract/site/v1/fixtures`) and
  validates it against the schemas at build time; never import Python output any other way.
  Every price element carries `data-obs`/`data-deal`/`data-route`
  (`web/test/traceability.test.ts`), booking buttons only via `src/lib/cta.ts` (live + https link,
  with `labels.disclosure.site`), low-price rows only via `src/lib/low-prices.ts` (route pages,
  explorer, ponte pages and the island share it; no link yet → `NO_LINK_NOTE`), expired promotions `noindex` without a button (for `site.expired_promotions_days`, then a 301 to their route page, D35), pt-PT formats (every month/weekday
  word, price, date and trip text, and every "de / em / para / desde / a partir de" + place
  name, contracted with its article: `format.atPlace` / `atPlaces`, the articles from config
  `origins_article` / `destinations_article` as `origins.json` / `destinations.json` `article`,
  D66) only from `src/lib/format.ts` and day arithmetic only from
  `src/lib/dates.ts` (`web/test/format.test.ts` fails on month or weekday names elsewhere), copy passes `web/test/pt-lint.test.ts`.
  When a price was found (D59): `format.foundAt(found_at, found_date)` prints the exact Lisbon
  hour when the contract has `found_at` (offers and low-price rows, from the observation), else
  the day; the element carries `data-found-at` and `src/lib/found-ago.ts` (`upgradeFoundAt`,
  run by `Base.astro`'s script and by the explorer's island) appends "(há 2 h)" in the browser:
  the build never writes a relative time, and that script stores nothing and calls nobody
  (`seo.test.ts`). The home page (D60) leads with the live promotions and shows the expired ones
  as one card per route (the most recent, at most `meta.home_expired_max`, "+ N promoções nesta
  rota" to the route page); `/promos/` is the full record of `meta.expired_promotions_days`,
  grouped by route, indexed only while a promotion is live, with an `ItemList` of the live ones
  (`structured-data.itemListLd`, no Offer); the grouping is only `promotion.expiredByRoute` /
  `expiredOnRoute`; a route's expired promotions (its route page, its `/promos/` group) are
  only `ExpiredPromotions.astro` (D66: the newest `promotion.EXPIRED_CARDS_PER_ROUTE` as cards,
  the rest one line each in a native `<details>`, each a link to its page, price on `data-obs`), and `/promos/` has its stable key in `website/routing.STATIC`. Styles use only the generated
  tokens (`src/styles/tokens.css` for CSS, `src/lib/tokens.ts` `TOKENS` for code; `npm run tokens`;
  `tests/test_web_tokens.py` catches drift); `web/test/colours.test.ts` fails on any raw hex or
  rgb()/hsl() colour elsewhere in `web/src/` or `web/functions/`.
- **Wayfinding and what sits next to a promotion (D67):** the menu is only `src/lib/nav.ts`
  (`NAV`, `navSection`: every section, the page's own one marked) and the footer's site map
  (`[data-site-map]`, `.foot-link`) links every origin page and section on every page. The home
  page has "De → Para" under its heading (D71: `src/lib/route-finder.ts` `finderOrigins` /
  `startRouteFinder`, `RouteFinder.astro`: one destination `<select>` per origin, every option
  an active route at the contract's `path`; submitting opens the route page; **no price, no
  booking link, no third party**: it is not the partner's search widget, which stays where D34
  put it; the script reads the page only, stores nothing, calls nobody; without it the form
  stays hidden and the links to the origin pages stay). The home
  page, after the live promotions, shows one `OriginLows.astro` card per origin from
  `highlights.originHighlights` (its biggest discounts among the low prices, one row per
  destination, never a route with a live promotion; with none, its cheapest routes), said to
  be automatic and **without a booking link** (rows link to route pages), then the next pontes
  (`explorer-data.ponteItems` / `breakItems`, `TravelWindows.astro`, shared with the explorer).
  An origin page leads with the live promotions that leave from it (cards, as on the home page).
  Under a promotion: the route's other low prices only while it is live (`routeLowPrices`,
  `LowPriceList`; an expired page never has a tracked link), `TripPlanning.astro` (itinerary,
  the route's pages, `related.tipsForTrip`; no price) and `highlights.otherPromotions`.
  `/destinos/` groups by kind with `highlights.cheapestTo` on `data-obs`, the destinations
  with a price first and the others as a compact list of names (`[data-destination-rest]`,
  no price, never a "sem preços recentes" per row), and a search box
  (`src/lib/list-filter.ts`: reads the page only, stores nothing, calls nobody). An origin's
  count of destinations is only `routes.destinationsFrom` (home page, `/partidas/`).
  `/promos/feed.xml` and `/partidas/<origem>/feed.xml` use `src/lib/feed.ts` (Atom, live promotion pages; every entry carries
  `pn:obs` / `pn:deal` and its summary's price sits on `data-obs`: `web/test/feed.test.ts` is
  the feed's traceability check, since the pages' checker reads HTML only). Every
  `<head>` advertises the general feeds, origin pages also advertise theirs. D99
  uses separate `/alertas/descidas.xml` and `/partidas/<origem>/descidas.xml`
  feeds for automatic comparisons. Preserve `pn:obs`, `pn:previous-obs` and
  `dropPath` with both IDs and `#descida`. `DropAlert.astro` handles old links.
  `/alertas/`
  (D72, names in `src/lib/alerts.ts`, key in
  `website/routing.STATIC`) explains both subscriptions and lists their addresses. The pages' "follow"
  lines and every footer link it (`[data-alerts-link]`), since a feed opened in a browser
  shows XML; it has no account, form, script or price, and names no e-mail or messaging
  channel until Miguel decides one. The search widget stays where D34 put it.
- **The prices of now, by month (D68):** `/partidas/<origem>/meses/` (path only from
  `origins.json` `months_path`, `website.origin_months_path`; routing key
  `origin-months:<iata>`) lists, per departure month, every destination at its cheapest
  `routes.json` `calendar` day, the cheapest first, only through `src/lib/months.ts`
  (`pricesByMonth`) and `MonthPriceRows.astro`: price on `data-obs`, the verdict only through
  `PriceVerdict.astro` `compact` (typical low on `data-route`), **no booking link**, and the
  sentence that these are not promotions. Ponte and school-holiday pages and the default
  explorer list only low prices. The optional all-prices view uses `CalendarDay` entries
  and `calendarPath` with the exact date pair, with no discount inferred. Both modes use
  `explorer.matches` including the Friday filter (`fridayTrip` requires the two recorded
  flight times). No time of day from a different observation or a cache timestamp.
  D101 validates airport and generation on the build and on a visitor's first
  request per airport. Do not mix the files from successive releases. A refresh
  preserves all selected filters. The explorer's script imports nothing later (no `import()`: a
  release removes the hashed files) and passes today as `Filters.after`. Check `web/test/explorer-nav.test.ts` and
  `website.verify.SiteAudit.explorer` for the mobile flow and the JSON audit.
  The low-price rules were
  measured and kept (`docs/research/2026-12-04-low-price-tier.md`,
  `scripts/low_price_funnel.py <copy.db>`: read-only, the export's own computation with the
  count at every gate); rerun it before touching `low_threshold` or the maturity gate.
- **The price verdict (D58):** "Preço baixo / habitual / alto para <mês>" next to a route page's
  "Preço mais baixo encontrado" and a live promotion's price, judged against the departure month's typical
  low in `routes.json` (`months[].confidence` = `detector.confidence`, `meta.detector.high_margin`
  = config `site.price_insight.high_margin`), only through `src/lib/price-insight.ts`
  (`verdict`, `priceInsight`: mature month, confidence medium or high, else nothing) and
  `PriceVerdict.astro`; words only in `format.priceVerdict`; the typical low it names sits on
  `data-route`; never a "sem dados" badge, never a Python twin (posts keep D44's claim rules).
- Itineraries and tips (D33) are MDX in `web/src/content/{itineraries,tips}/` (file name = slug,
  pages `/roteiros/<slug>/`, `/dicas/<slug>/`), front matter per `src/lib/content.ts`. Only
  `reviewed: true` is built or listed, and only a human sets it (never mark Claude's drafts
  reviewed: the #19 articles on 2026-10-15, the fifteen of D74, the twelve of D75, the twelve of
  D76, the eleven of D77 and the twelve of D78 on 2026-12-04, and the four of D114 on
  2026-12-28, were published on Miguel's
  instruction for those articles, the latter six after an independent fact check against
  every source, with the unconfirmed statements removed first; each instruction covers its own articles and no
  other draft: ask him again, with the fact check's numbers; `dubai-em-3-dias` stays a
  draft by his decision of D77, while the Portal das Comunidades page carries security
  notices, and the tips `escala-com-bilhetes-separados` and `terminal-2-lisboa` by D114,
  until somebody reads the ANA and Metro pages by hand); a reviewed entry needs `last_checked` and an official https source. Pages, listings,
  itinerary links read entries only through `src/collections.ts` (the
  gate); drafts show in `astro dev` only. A fixture build builds the real reviewed entries too;
  there a test-only itinerary wins over a real one for its city (`itineraryFor`), and the fixture
  export links only test-only articles' affiliate blocks: approving real content must never break
  the fixture build, a web test or the committed fixtures (tests read real entries from the files). No prices in content: no "€"/"EUR"/euro amounts (the
  pt-PT lint over all MDX refuses them, plus pt-BR words, "3.5", ISO/English dates, "20 %");
  prices come from the contract with their `data-obs`. Test-only entries (`fixture: true`) live
  in `web/test/fixtures/content/` and are built from fixture data only.
- **School holidays only from the YAML (D61):** `content/school-holidays.yaml` (three networks,
  each with its official https source) is the one source of the breaks; its `reviewed: true`
  means every date was confirmed on the official text (set on 2026-11-05 on Miguel's
  instruction after the dates were read on the three primary texts and re-checked
  independently; a changed or added date needs the same check before the flag stays), and
  without it the export writes `breaks: []`, so the site builds no `/ferias-escolares/` page
  and offers no filter. A trip fits
  a break by the pontes' rule (departure and return inside the window, a day wider on each
  side), in `explorer.fitsWindow` only. No price in the file or in the copy.
- SEO on the Astro site (D34): a page decides its own `noindex`; `sitemap.xml` is generated from
  the built pages (`src/lib/sitemap.ts`), never from a list. Route pages and destination hubs are
  indexed only with data of their own, decided only by `src/lib/indexable.ts` (D55:
  `routeIndexable`, `hubIndexable`, contract fields and the reviewed itinerary); the others stay
  online, `noindex`, and origin pages and hubs list them as plain links. JSON-LD only through
  `src/lib/structured-data.ts` (schema-dts types; add the type's JSON Schema to
  `web/test/jsonld.ts`) and `JsonLd.astro`/`Breadcrumbs.astro`; a block with a price carries its
  `data-obs`/`data-deal` (the traceability test checks JSON-LD too); no Offer on an expired
  promotion. Third-party scripts only from the contract's `meta`: the Cloudflare beacon only with
  `analytics_token` (null: the zone's automatic setup measures at the edge), the Aviasales search
  form only with `search_widget` (from Travelpayouts' widget constructor, never hand-built; read it
  through `Context.search_widget()`, which checks its `trs` and `shmarker` are ours; route
  and destination pages only, loaded by `src/lib/search-widget.ts` only when the visitor presses
  its button: never on scroll or view, the privacy page promises it). Fixtures keep both
  null. The site sets no cookies (no `document.cookie`, no Set-Cookie).
- The review Function (D29, `web/functions/`, TypeScript) is a writer of pending review events
  only: it never changes a status (the applier does, D26). Every request must pass
  `access.verifyAccess` (RS256 Access JWT: signature against the team's certs, `aud` =
  `ACCESS_AUD`, `iss`, `exp`; the pages.dev host is not behind Access, so the header's presence
  proves nothing). A refused request names the queue's address from `SITE_BASE_URL` (= config
  `site.base_url`, D62), never a hard-coded host; after a decision it starts the pipeline with a
  `workflow_dispatch` of `pipeline.yml` (`full: true`), so `GITHUB_DISPATCH_TOKEN` needs
  *Actions: write* only (D62). Keep `handler.handle(request, env, deps)` pure (clock, fetch, UUIDs, key cache
  injected) and tested in `web/test/review/` on the in-memory bucket. Its live check is a port of
  `pipeline.price_now` + `recheck.recheck`: change both sides together and keep
  `contract/review/v1/fixtures/live-check-cases.json` passing on both (`tests/test_live_check_cases.py`,
  `web/test/review/live-check.test.ts`). Its decision rules port `review.py` (`TRANSITIONS`,
  `STATUS_PT`, `DECISIONS`, `DECISION_PT`, `check_decision`) and `db.OPEN_STATUSES`: change them
  with `contract/review/v1/fixtures/review-rules.json`, which `tests/test_review_rules_cases.py`
  and `web/test/review/rules.test.ts` check on both sides. Function sources import only relative modules under
  `web/functions/` or `web/src/lib/` (no npm packages: wrangler bundles them without
  `node_modules`; `deploy.function_files` refuses a package import); wrangler runs in `web/`
  (D35), and both the deploy hash and `run_path._code_files` include them.
- The website data contract is versioned: change `contract/site/v1/*.schema.json` together with
  `site_data.py`, keep changes additive within v1 (a breaking change is `v2/`), and regenerate the
  committed fixtures with `escapadinha export fixtures` (read-only DB copy, anonymous links and
  credits). Fixtures are test data (`meta.fixture: true`), never deployed. Hand-edit a committed
  fixture only to add an additive field, with the value a regeneration would write, when
  regenerating would drop states the web tests build from (as D34 and D37 did); say so in the
  DECISIONS entry. Today's fixtures are an untouched export of run 1711 (#52, D40), real
  promotion groups (D53) and "Também visto" prices (D47) included; `tests/test_site_data.py`
  refuses a typical low on fewer than `min_baseline_days` days. The web tests read their
  expected values off the fixture JSON by hand: a regeneration repins them.
- Two tiers (D24): **low prices** (`low_threshold`, automatic on route pages, mature baseline
  only) and **promotion candidates** (`threshold` AND `min_saving_eur`, become deals for review).
  Only candidates create deals. Keep promotion cards separate from same-flight drops, other
  route highlights and Friday-to-Sunday dates. The home page also lists low prices by departure
  as plain rows that link to route pages (D67, D85, D86).
- Mature typical lows (D40): a daily low counts only if that day saw `min_dates_per_day`
  departure dates; low prices and every typical low the site shows need `min_baseline_days`
  (`detector.is_mature`), promotion candidates `min_baseline_days_promo` spanning
  `min_baseline_span_days` (`detector.is_mature_for_promotions`; else only a route's
  `price_cap_eur`). All from config `detector`, passed in. A deal stores its baseline's span and
  the observation ids of its cheapest/dearest daily low (`pipeline.baseline_range`); the review
  snapshot and both review pages show them, each price on its `data-obs`. Every run, after
  detection, `pipeline.run_reevaluate` judges each deal awaiting review (`db.AWAITING_REVIEW`)
  again against its month's current typical low and rules (`recheck.promotion_expiry` =
  `detector.evaluate`, data passed in) and expires the ones that would not be detected now:
  pipeline-owned like the recheck's expiry, never an approve/reject; approved deals only get the
  price recheck.
- Confidence, new low and lead time (D44, all in `detector.py`, thresholds from config
  `detector`): `confidence(base, cfg)` is `low` below `is_mature`, `high` at
  `confidence.high_days` daily lows with CV ≤ `confidence.high_max_cv`, else `medium`; low prices
  need `low_confidence`. With `require_new_low` a candidate must be `new_low_margin` below
  `Baseline.min_low` (the cheapest eligible offer of the window, every day). The baseline takes
  only offers with `lead_days` ≥ `baseline_min_lead_days`. A deal stores `confidence` and `new_low`
  at detection (schema v15); the snapshot, both review pages and `deal check` show them. Posts
  claim "−x %" only through `DealView.claimed_discount` (medium or high), else
  `new_low_line` when it is a new low: never a percentage on a low-confidence typical low.
  Rule changes are measured first with `scripts/backtest_detector.py` (`backtest.py`: replay
  on a read-only copy, never the live file) and written up in `docs/research/`.
- Every deal caption and CTA slide carries `presentation.DISCLOSURE`. Tests assert this.
- Tests run on a pinned clock (D54): `tests/conftest.py` pins `db.utcnow()` through
  `tests/clock.py` to `clock.ANCHOR` (2026-10-24 12:00 UTC) plus the time elapsed since the
  session started, before collection, so the fixed trip dates in tests and fixtures (LIS-LON in
  November 2026) never age. Code and tests read the wall clock only through `db.utcnow` (or a
  `now` passed in), never `datetime.now()` or `date.today()` (`tests/test_clock.py`); write a
  test's dates for the anchor.
- `detector.py` stays pure (no I/O, no clock). Pass `now` in. Route rules (`RouteRules`) are
  passed in too; never read a global `direct_only` or nights range. The same for the collector
  (`PriceSource.fetch(…, rules=)`): the provider query comes only from
  `travelpayouts.request_params(…, rules)` (`direct=true` on nonstop-only routes, D43), shared
  by the collection, `pipeline.price_now` and the snapshot's `live_check.query` (cases
  `queries` in `contract/review/v1/fixtures/live-check-cases.json`, checked on both sides).
- Route demand (D45) comes only from Eurostat `avia_par_pt` through `demand.py` (pure: JSON-stat →
  cells, `ICAO_IATA`, partner airports summed into city codes via the provider's `airports.json`,
  the dataset's last twelve months and their mean, `rank_routes`) and `collector/eurostat.py` (one
  GET with the monthly discovery, archived under `archive/eurostat/`, a failure reported and
  skipped: never stops a discovery or a collection). Stored on `routes.demand_pax_month` /
  `demand_period` and `route_demand` (schema v16) by `db.set_route_demand`, exported as
  `routes.json` `demand` (nullable) and `meta.demand.thin_pax_month`. **A passenger count is
  never a price**: no `eur` field, no "€", no `data-obs`; the site formats it with
  `format.integer` only. The day's pass reserves the far months for the
  `collector.deep_routes` busiest routes. Up to `extra_deep_routes` others can qualify on
  distinct cache days in the regular search window (`db.route_found_days`, D84). Without
  demand figures every route gets them (D42). The "Como funciona" page carries
  Eurostat's attribution line (`web/test/seo.test.ts`).
- Routes come from the `routes` table via `routes.py` (`active_routes`, `get_route`), never from
  config. config.yaml only holds per-kind defaults, overrides, exclusions, long-haul list, seed,
  discovery origins and `city_names`. Discovery (`discovery.py`) is pure; its downloads live in
  `collector/catalogue.py`. Routes are never deleted: they go `dormant` (D23). A route's kind
  is a rule, never a region: its visitor-facing label (`i18n_pt.ROUTE_KIND`, `labels.json`
  `kinds`) must be true for every member (D66: `europe` holds North Africa and Turkey, so it
  reads "Curto e médio curso").
- **Stay length per destination (D52):** `routes.overrides` is keyed by route (`LIS-PAR`) or by
  destination (`PAR`, every route there; `routes.override_for`: the route key wins), and every
  destination with active routes has an entry with the min/max nights researched in
  `docs/research/2026-10-28-stay-length.md` (high-trust sources, the source named on the config
  line; `tests/test_stay_lengths.py` keeps the note and the config in step). It is one mechanism,
  the route's `RouteRules`: the range shapes collection, the typical low, low prices and
  promotions alike. Never add a second nights rule for promotions only. A deal outside its
  route's range expires on the next recheck (`recheck.recheck` checks `rules.allows` first,
  reason "fora do intervalo de x–y noites da rota"), approved ones too. Changing a range is a
  detector rule change: measure it with the backtest's `stays` preset first and update the note.
- **Expiry time and kind (D56):** every expiry writes `deals.expired_at` and `expired_kind`
  (schema v19), one of `outcomes.EXPIRY_KINDS` (`gone` / `superseded` / `rules` /
  `contradicted`, D65: both probe engines saw the trip clearly dearer; the SQL CHECK in
  `schema.sql` and `db.DEALS_V20`, the v20 rebuild of `deals`, is tested against it; a new kind
  is a new rebuild), set by the code path that expires the deal (`recheck.Recheck.kind`
  through `db.record_recheck`; the re-evaluation's `db.expire_deal`, always `superseded`, at its
  own run's time; the probe rule's, always `contradicted`, with `statuses=db.OPEN_STATUSES`,
  which reaches approved deals), never parsed from the pt-PT reason at run time (only the v19 backfill reads
  the old reasons' prefixes). Backfilled times are approximate (`outcomes.approximate` against
  meta `outcomes.backfilled_before`). The survival report (`outcomes.py`, pure: `survival`,
  `report`, `markdown`, `to_json`; rows from `pipeline.deal_outcomes`) counts only
  `outcomes.GONE_KINDS` (`gone`, `contradicted`) as gone (the backtest's truth stays the cache's
  own `gone`): open deals and `superseded`/`rules` expiries are censored at their last check. Bands,
  horizons and the breadth rule are constants there; never a second copy. The review pages'
  line (#79) comes only from `pipeline.review_survival` (config `review.outcomes_days`,
  `outcomes_min_n`) through `review_snapshot.survival_json` (snapshot `survival`, queue items
  only) and `i18n_pt.survival_line` / `format.survivalText` (one rule, both sides): a rate and a
  count, never a price. The visitors' line (#79, Miguel 2026-11-05) comes only from
  `pipeline.site_survival` (`outcomes.published`: the approval clock's `PUBLISHED_HOURS` mark,
  the same config) as `promotions.json` `outcomes` `{approved_n, still_valid_pct, hours}` (null
  below the minimum; not per run) and `format.publishedText` on live promotion pages: a count,
  a rate and hours, never a price, no countdown.
- Plain SQL in `storage/db.py`. Schema changes bump `SCHEMA_VERSION`, update `schema.sql` (fresh
  installs) and add the ALTER steps to `MIGRATIONS` (existing DBs; a step may be a Python
  callable). Test the upgrade from real old schemas (`tests/fixtures/schema_v5.sql`, `schema_v7.sql`).
  Pipeline bookkeeping (e.g. last discovery time) goes in the `meta` key/value table.
- Observations are deduplicated (`dedup_key`); never assume one row per run. Use
  `observations_seen_since(run_id)` together with the source response log for a run's prices and
  `pipeline.latest_offers` for the newest prices of every route-month (the site export: months
  4–6 come from the latest daily pass, D42; an airline source's from the newest answer of each
  (origin, arrival airport, month) within `airlines.<source>.answer_hours`, `db.newest_answers`,
  D69: the airline step asks part of its pairs a run, in rotation, so the latest run alone holds
  part of its prices; `scripts/airline_answers.py <copy.db>` measures it, read-only). Raw payloads live only in the run archive
  (`archive.py` via `ObjectStore`), never in the hot table.
- What a collection run asks for (D42) is decided only by `collector/plan.py` (pure:
  `daily_pass_due` with `now` passed in and Lisbon days, `plan` → `Plan`, `first_far_month`: where
  the far months start, for the plan and `pipeline.latest_offers`); `runner.collect` runs
  a `Plan`. The day's pass (first run at or after `collector.daily_pass_hour` each Lisbon day,
  meta `collector.daily_pass`, recorded by `pipeline.run_collect` after at least 90% success)
  asks every active route for the near months and the selected routes for the far months.
  Other runs ask only routes with a
  `last_observed_at` for `months_ahead` months, plus the far month of every open promotion (the
  recheck judges every open deal on every run). Dormancy never judges a route the run didn't ask
  for (`mark_dormant(spare=)`).
- **Response scope and expiry (D84).** Store successful empty answers in
  `collector.answers.<source>` too. A failed request never counts as a successful answer.
  Only a finished successful or partial run can supply a price (D100).
  Keep the raw record for diagnosis. Check endpoint sightings independently in
  `storage.db`. Resolve per-route responses in `collector.coverage.Receipts`
  and recheck timing in `recheck.scheduled_recheck`.
  Scope by origin, arrival city (airline sources use airport) and departure month.
  A fallback for discovery after a failed cache call cannot approve, recheck or create a
  promotion. Use `db.recheckable_deals` to cover published deals, and keep the editorial
  queue on `db.open_deals`. The time limit is `detector.max_unchecked_hours`. Do not
  advance `last_checked_at` on timeout or use a price from a different source.
  The Review Function's cache checks and the Python collector share the cases in
  `contract/review/v1/fixtures/live-check-cases.json`.
  D91 records a timeout as `confirmation_missing` in the same v23 migration.
  Only fresh evidence can revive eligibility. Preserve D53 after a real price change.
  A change in live terms or the removal of a live offer bypasses the website throttle.
  Of the baggage terms, only a lost bag withdraws a fare (D88): `recheck.recheck` and
  `db.trip_observation_at` hold the same rule.
- **Observed drops (D85).** Only `price_drops.find` compares a fare with a previous price.
  Display both observation ids, the observation time and the reference window. A typical
  low is a route statistic. Never cross those two concepts or count a probe as evidence.
  The airline history gate in `auto_review.airline_history` is separate from discovery.
  A repeated confirmation lowers a reference minimum when appropriate but cannot
  mature the history (D91). Preserve gaps in `week`. Only a successful full path
  records `site.drop_checks`, used after open promotions within the same request
  budget (D94). Count actual requests, including pagination, when moving the cursor.
- **Coverage (D96).** Dated airline checks supply a route and an airport only.
  `pipeline.airline_pairs` uses existing groups, requires a catalogue match and
  honours exclusions. A dormant route needs a fresh eligible answer to reactivate.
  `collector.empty_cache_hours` applies to complete empty checks when only the
  airline has prices. It never suppresses a failed month, a promotion or a daily pass.
  For domestic routes (D103), add near months only after the active daily plan.
  Keep the pool in `routes.included_routes`. Use `collector.plan.domestic_checks`
  and `collector.coverage.recovery_offers` before storing each option, including
  when the source returns a mixture of usable and invalid quotes.
- **Choosing a trip (D92–D95).** Preserve both dates in links via `calendarPath`.
  A stale date pair clears booking controls. Match transport information to the
  selected arrival code and destination. Keep the personal-item calculator separate
  from a fare's baggage terms. `scripts/audit_site.py` compares the built controls
  against the export and the database copy without opening outbound links.
  Run `npm run audit:prices -- <site-dir> <data-dir>` in `web/` for the text,
  metadata and JSON-LD (D104). Do not attribute a deal's typical low to its
  recheck. Keep `recheck.rise_reason`, `site_data._public_reason` and
  `promotion.expiryParts` aligned.
- **Outages (D108, D111).** Keep the collection and release gates together
  in `RunSummary.degraded`. A skipped request is missing evidence. Read
  `collector.pauses` in scheduled and live Python checks. Never extend the
  lifetime of a quote on the strength of a failure. Only fresh evidence can
  replace a missing fare (D109). After a silence only the same flights return
  (D112). Every request to Travelpayouts' prices or GraphQL API goes through
  `travelpayouts.request_json` with a `RequestBudget`: no retry on a 403/429 or a
  timeout. A live check is one request (`price_source(ctx, max_attempts=1)`).
  Ryanair's pass ends after `ryanair.MAX_TIMEOUTS` in a row, without a pause.
  `pauses.cache_refusal(source=)` pauses one API, never both, from the moment of
  the refusal. `pauses.retry_at` ignores a wait over a week. The wait a
  reviewer reads comes only from `pipeline._come_back` and its port `comeBack`
  (`failures` cases). Use `highlightedFare` for homepage and
  Instagram links and retire past departure actions on open pages (D110).
- **Local comparisons (D105, D107).** Build one `alternativeWeeks` map per
  route. `calendar-choice.ts` uses each observation's actual dates and terms.
  Keep the independent `website.verify._week_choice` check in step. An earlier
  or later trip cannot qualify as a drop on the original dates. Send only real
  quotes from the page to `budget-form.ts`. Manual amounts stay in the tab.
  `trip-budget.ts` uses integer cents and checks for one-sided expenses.
- Objects go through `ctx.object_store` (R2 when the `R2_*` keys are set, else `data/objects/`);
  never write the bucket or `data/objects/` directly. Every `ObjectStore` implementation passes
  `tests/test_objects.py` (S3 runs on moto, no network). The database file is only uploaded via
  `storage/sync.py` (backup-API snapshot under the run lock), never the live file (D21).
- CI keeps no files between runs (D21, D25). Anything a run needs from an earlier run lives in the
  database (`meta`: `site.paths` (+ `site.paths.pending` between build and deploy), `site.links`,
  `site.deployed`, `site.link_budget`, `site.article_links`, the run-path fingerprint,
  `collector.daily_pass`) or goes
  through a `storage.mirror.Mirror` (`pipeline.photo_files` / `output_files`): upload when made,
  `made_once` for what is slow to make (D115: the key names everything it is made from),
  `file`/`folder` to read (downloads when missing). Never read `output/` or `assets/photos/`
  directly; use `pipeline.deal_folder` (pass `files=` the glob you read, e.g.
  `pipeline.SLIDES`, so a runner downloads only those, once), `deal_slide_names` (names only, no
  download), `deal_view` (its photo).
- The schedule (D41, D46): `pipeline.yml` has no `schedule`, so every run of it is a real run.
  The Worker `workers/scheduler/` (Cron Trigger every 30 min at :17 and :47, window 20 min) and
  `pipeline-fallback.yml` (GitHub's cron every 6 h, window 3 h; its job fails on purpose when it
  dispatches, so GitHub e-mails) both run `src/schedule.js` `tick`: skip a disabled workflow or
  a run created within the window, else dispatch `full: false`. Keep `10 ≤ Worker window < 30`
  and `Worker window + 30 min < pipeline.RUN_GAP_WARNING (2 h) ≤ fallback window` and the vars
  equal to the fallback's env (`tests/test_scheduler.py`). The GitHub token (`GITHUB_ACTIONS_TOKEN`, fine-grained, Actions:
  read/write) is only a Worker secret, never a var; every log line and error goes through
  `redact`. The Worker stays plain JS without npm packages or a URL, deployed by hand with the
  pinned wrangler (the pipeline's Cloudflare token is Pages-only).
- `run` order (`cli._run_steps`): `apply_review_events` (D26) → late-run warning (D41, previous
  collection > 3 h ago) → upkeep → collect (the day's pass when due, D42) → missed-pass warning
  (`pipeline.missed_daily_pass_warning`, last recorded pass > 30 h ago) → `run_airlines`
  (D47: the airlines' own fares for the hot list, its own run row, never fails the run) →
  `run_probe_import` (D48: the PC probe's results as a comparison source, never fails the run) → recheck →
  detect (+ `run_reevaluate`, D40, + `run_probe_expiry`, D65) → `run_probe_wanted` (D48: the probe's next list, never fails
  the run) → `run_enrich` (D43: never fails the run) →
  `run_special_offers` (D46: never fails the run) → `publish_due`
  (D32, every run: posting never waits for a full path) →
  `run_path.decide` (D46: site data the only change and the last full path under
  `site.refresh_min_gap_minutes` old → fast) → full path only, its Node commands inside one
  deadline (`node.deadline()`, D35) (render: the new deals, then
  `pipeline.run_rerender_stale` over `site_data.exported_deals`, the slides of a deal whose
  `rendered_observation_id` is not the observation its page shows, `pipeline.shown_observation`,
  D66, D88. The price and its evidence move together in `build_deal_view(…, priced=)` and
  `promotions[].latest`, including the found day and baggage. Preserve
  `checked_observation_id` and `rendered_observation_id` when thinning history.
  Then `run_auto_approve` (D46) → `export site-data`
  (D27, → `web/src/data`; keep the
  returned `Export`) → `site build` (Astro, D35: npm ci if needed, astro build, promotion images and photos copied from
  their stored conversions, D115,
  `_redirects`/`_headers` → `web/dist`; the paths it implies go to `site.paths.pending`) →
  `site deploy` (`web/dist` + Functions; refuses a fixture build; on success, or skipped as
  unchanged, commits the pending paths) → `record_full_path(ctx, conn, export)`: the export that
  went live, never a re-read) → `export_review_snapshot` on every run, even a failed one. The
  full path runs only when `run_path.decide` says so. A render that raises never stops the site
  (D64, `cli._render`): the new deals stay unrendered (not approved, not public), the export,
  the build and the deploy go on, then the run exits 1 without `record_full_path`, so the
  next run takes the full path and renders. On a runner `renderer.ensure_browser` installs
  Chromium with apt's packages and, when apt fails, the browser alone. Anything new the site shows must be part of
  `run_path.fingerprint`, or a routine run won't publish it: the exported contract is (component
  `site_data`, minus the per-run fields `site_data.PER_RUN` lists and `site_data.shown_digest`
  drops: never render one of those on a page; a new field that changes every run must be
  classified there, `test_every_field_a_new_run_changes_is_classified_per_run` fails otherwise), and
  so are the web package's sources (`run_path.web_source_files`). The collection time
  `meta.run.finished_at` is in the digest for the stale-price warning (D86), unlike
  the run id or the time the export was written. It follows D46's rebuild throttle.
- Public deals, page slugs and image paths come from one place (`website.is_public`,
  `public_deal_rows`, `promo_slug`, `route_slug`, `origin_slug`, `destination_slugs`,
  `promo_image_dir`, `deal_image_paths`): the site, the site data export and the review snapshot
  all use them. The web package never builds a page path: it uses the contract's `path` fields.
- Captions must distinguish `found_date` (when a traveller saw the price) from `fetched_at`,
  and always name the arrival airport (remote ones in the headline).
  An airport's name comes from `i18n_pt.AIRPORTS`, else (D66) its city's when it is its
  route's only airport (`airport_label(…, sole_of=sole_city(…))`; the site's twin
  `promotion.arrivalAirport`), else the bare code; airlines from `i18n_pt.AIRLINES`. A new
  airline or an airport of a multi-airport destination gets its name there, checked against
  the provider's catalogue (`tests/test_place_names.py`, `web/test/place-names.test.ts`).
- **Baggage only from the GraphQL answer, never guessed** (D43): `with_baggage`, `baggage_code`,
  `gate` and `found_at` on an observation come only from `collector/graphql.py`'s `match` or,
  for an airline source, from the airline's own payload at insertion (D47: `gate` = the
  airline, `found_at` = its `priceUpdated`, `with_baggage` = false, because the fare finder prices
  the basic fare: D81, `ryanair.BAG_POLICY`; the enrichment matches Aviasales offers only) (the
  Aviasales GraphQL row with the same link `t=` token, else the same airline, local dates and
  price), stored by `pipeline.enrich_offers` for the run's candidates, low prices and each route's
  cheapest offer (D81: `detector.cheapest_fresh`, asked once a day; in that order, at most `collector.enrich_per_run` queries, one per trip, 60/min API limit), and never
  change a price. Unknown stays null and nothing prints: the baggage line ("sem mala de porão" /
  "com mala de porão incluída", only `i18n_pt.baggage_line` and `format.baggageText`, which for an airline's own fare add the small
  bag it includes; never "só bagagem de mão": a cabin trolley is not known) appears in
  captions, slides, promotion pages and low-price rows only when known; the agency (`gate`) only
  on the review snapshot and queue pages, never in a post or on the site. GraphQL answers are
  archived under their own `enrich` run (scope `enrich`, source `travelpayouts-graphql`). HTTP in
  tests: respx only.
- pt-PT formatting lives in `i18n_pt.py` (no OS locale). Times are shown in Europe/Lisbon.
- **The look is "Calçada" (D79, contract `docs/design/design-system.md`):** Fraunces only for places
  and headlines, `font-ui` (the device's own sans, no file) for prices, dates, labels and forms,
  Source Serif 4 only in article bodies (`Base.astro` `longRead`: it alone loads that font) and on
  the slides. `accent` is what can be pressed, `hero` is the cobalt band (home page top and
  footer, joined to the page by `Calcada.astro`), `spot` marks a live promotion only and is never
  text. Component classes live in `src/styles/global.css`; a list of live promotions is only
  `PromotionGrid.astro`; a trip's dates print only through `src/lib/trip-dates.ts`
  (`TripDates.astro`), so no line breaks inside a date.
- **Destination photos on the site (D79):** the contract's `destinations.json` `photo.images`
  (paths only from `website.destination_image_paths`), read on the site only through
  `src/lib/photos.ts` and drawn by `DestinationPhoto.astro` (large: with `credit`, D5, and its
  size) or `low-prices.ts` (thumbnail). The files are written by `astro._destination_photos` from
  `pipeline.photo_sizes` (cut once from `pipeline.web_photo`, `photos-web/` in the object store, the
  names carry the source and the crop); a missing or unreadable photo gets `images.write_photo_placeholder` and a
  line in `BuildSummary.missing`, never a stopped build. A fixture build has stand-ins
  (`src/lib/fixture-images.ts` `fixturePhotos`). Changing a size: `images.PHOTO_*`,
  `photos.PHOTO_SIZE` and the schema's description together.
  D98 adds the optional `photo.images.wide` (720 × 360 below 48 rem),
  `photo.images.card` (360 × 450) and `photo.focus_y`. A credit mismatch must
  use the placeholder. Keep chosen focal points in `images.focus_y` by photo ID.
- **A photo chosen by hand is a pin (D80):** config `photos.pins`, destination code → Pixabay
  number, or `null` (no true photo of the place exists: it shows none, never another place's).
  A pin wins over the search and `photos.queries`; `pipeline.missing_photos` lists the
  destinations whose stored photo is not their pin (`photo_current`, dormant routes too), so the
  next run's upkeep swaps them, at most `max_per_run`, and the changed credit publishes the site.
  A pin that can't be fetched keeps the old photo and is retried, never replaced by a search.
  The file is `<destination>-<number>.jpg`: another photo is another file, so a file never sits
  under another photo's credit. Swap a photo only in config, never with `photos fetch --force`
  on a PC (that database is not the published one). Tests: `tests/test_photo_pins.py`.
- **No step around a technical barrier, ever** (D13 as amended by D47): no stealth plugins,
  proxies, captcha solving or user-agent spoofing, no retries on a 403/429, no booking-site or
  metasearch scraping. An airline's own fare-finder JSON is a source (`collector/ryanair.py`)
  only under D47's rules: one plain request at a time, `ryanair.user_agent` naming the site, a
  bounded rotating hot list, one request per `hotlist.Group` of airport pairs (D81: same origin and
  nights range, at most `pairs_per_request`; every page of a cut answer is read or the task
  fails) (`collector/hotlist.py`, `pipeline.run_airlines`, after the
  collection, never failing the run), and the first 403/429/challenge pauses the source for
  `airlines.<source>.blocked_hours` (meta `airlines.<source>.blocked`). Wizz Air sits behind a
  WAF challenge: not a source. Deals from an airline source link to the airline
  (`affiliate_url` = the observation's `deep_link`, no partner API; the site shows
  `link_kind: airline` with `labels.disclosure.direct`, never the affiliate disclosure). An
  airline's own offer is a low-price row too (D70): the rule keeps one offer per trip, the
  cheapest of any priced source; `low-prices/<ORIGIN>.json` rows end with `link_kind`
  (`site_data._low_row`: `airline` = the observation's own https link, never a partner link,
  `pipeline.low_price_links` gets the partner rows only), and the row itself
  (`low-prices.ts`, `cta.airlineLink`: "Ver voo na <companhia>") prints the direct disclosure
  (`[data-direct]`, from `Places.direct`; without the label no airline button) and "Preço
  publicado pela <companhia> a …" instead of "Encontrado por um viajante" (the words only
  from `format.foundBy`, on rows and on promotions: `PromotionView.foundBy`; a route page's
  "Mais barato agora" names no finder, its offer names no source, and no page says every
  price came from a traveller); a route page's
  list shows the partner's disclosure only with a partner row (`LowPriceList.astro`). The
  recheck and `price_now` judge a deal at **its own source only** (`_fetch_trip_month`,
  `run_recheck`); another source's price of the same trip is `pipeline.also_seen`, a comparison
  shown on the review pages and the promotion page (`also_seen`, each price on its `data-obs`),
  never a confirmation. The review Function refuses to check or approve an airline-source deal
  (`handler.pipelineOnly`): the automatic approval or `deal approve` on the PC decide those.
- **The browser probe runs only on Miguel's PC** (D48, D49, `escapadinha probe`, `docs/runbooks/sonda.md`):
  Google Flights, then Kayak (`probe.engines`, in that order on every trip, one browser, never
  two), read like a person for the trips the pipeline lists (`run_probe_wanted` →
  `probe/wanted.json`), results imported by `run_probe_import` (run row source `probe`) as sources
  `google_flights` / `kayak` (`probe.SOURCES`), **comparison sources**
  (`pipeline.COMPARISON_SOURCES`, `comparable`): never a candidate, a low price, a typical low, a
  route page or a link; only `also_seen` (one entry per source and seller; Kayak names no seller:
  "Kayak · 44 €"). The probe never picks trips, logs in, spoofs anything or works around a wall:
  a `Wall` ends the run **for that engine** and pauses it (`probe/state.json` `engines.<name>`;
  the others go on). Its only browser code is `probe/browser.ChromeSession` and the adapters
  `google_flights.ChromeFlights` / `kayak.ChromeKayak` over it; the shared shapes live in
  `probe/engine.py`; parsers are pure over the page's texts and never guess. A new engine is a
  module with `ENGINE`/`SOURCE`/`LABEL`, pure parsers, `search(browser, …)` and an adapter,
  registered in `probe.ENGINES`, `results.SOURCES`, `presentation.SOURCE_LABELS` and
  `config.ProbeEngine`.
- **The probe may take a cache promotion down, never put one up (D65):** one pure rule,
  `recheck.probe_contradiction(deal_obs, readings, cfg, now) -> Contradiction | None` (config
  `detector.probe_expiry`: `enabled`, `min_rise_pct`, `min_rise_eur`, `max_age_hours`,
  `engines`), wired only by `pipeline.run_probe_expiry` (every open deal, approved too; readings
  = every probe row of the trip, `db.trip_observations`, never `also_seen`'s newest per seller;
  `db.expire_deal(kind="contradicted", statuses=db.OPEN_STATUSES)`, `close_empty_promotions`;
  no run row) inside the CLI `detect` right after `run_reevaluate`, so before `run_auto_approve`,
  under `pipeline.probe_expiry_step` (the run steps' `guard`: it never fails the run).
  Only `recheck.CACHE_SOURCES` deals (never an airline or a comparison source); every engine of
  `engines` must have searched the trip at the deal's arrival airport (known) at or after its
  price was found (`recheck.found_moment`: `found_at`, else the first fetch, never the found
  day's start: `found_at` arrives only with the enrichment, after `detect`) within
  `max_age_hours`, and its newest such search's cheapest option at that airport (airport
  filtered first, then `cheapest_per_search`; a row is a search at `fetched_at` and at a later
  `last_seen_at`) be `min_rise_pct` AND `min_rise_eur` above. **Nonstop deals only**
  (`is_nonstop`: the probe reads only nonstop; unknown stops: never):
  a missing, old or other-airport reading never expires anything. The reason comes only from
  `i18n_pt.probe_contradiction` (engines + Lisbon search time, **no euro amount**: it is
  exported on the expired page). The backtest's `probe` preset decides the shipped shape with
  the same `recheck.contradicting` (`ProbeRule.shipped`, `from_config`;
  `tests/test_backtest_probe.py` checks both agree): change a threshold only after rerunning
  it. Not in `recheck.recheck`: the review Function's live check has no probe rows (no port,
  `live-check-cases.json` unchanged).
- Never publish a deal whose status is `expired` (recheck runs every collection). The website
  only shows deals a human or the rules approved (D46: `review.auto_approve`, pure rules in
  `auto_review.disqualified`, `pipeline.run_auto_approve` in the full path right after
  `render_deals`, through `pipeline.approve` so the live price check is the gate; actor
  `auto_review.ACTOR`, an ordinary D26 event, applied in the same run; Miguel can reject it
  afterwards); expired promotions stay `noindex` without a booking link for
  `site.expired_promotions_days`, then 301 to their route page (D35).
- **Instagram and Telegram are paused** (Miguel, 2026-10-24, D46): `posting.publishers` is
  `paused` for both (`pipeline.PUBLISHERS["paused"]`: due posts wait with `PAUSED_REASON`, never a
  dry run). Only Miguel switches them back; never change it for him. Their tickets (#21, #24,
  #27, #50) were closed on 2026-11-05 (D57). Keep partner and airline disclosures separate
  on the deal templates (D87).
- Aviasales' special offers (D46): `pipeline.run_special_offers` every run after enrichment, one
  GraphQL `special_offers_round_trip` per origin with an open deal, their `discount` stored on
  `deals.partner_discount_pct` / `partner_offer_at` (v17) and shown on the review pages only as
  "oferta especial do Aviasales: −x% face à média deles": **a percentage, never a price**, never an
  observation, never on the site. The snapshot's `found_at` and `partner_offer` are optional v1
  additions; both pages print "encontrado a … (há 1 h 20)" (`format.timeAgo` / `i18n_pt.time_ago`).
- Review decisions (approve, reject, published) are events (D26): writers (`pipeline.approve` /
  `reject` / `mark_published`, the review page, the review Function) only write
  `review/events/pending/`; `review_events.apply_pending` is the only code that changes those
  statuses (`tests/test_review_events.py` checks it). Approve needs a passing live check in the
  event (`pipeline.price_now`, stores nothing); the applier re-checks every transition, refuses
  approvals whose check is older than `review.approve_max_age_hours` (passed in as
  `approve_max_age`), and archives refused ones with a reason, never raising. Shapes: `contract/review/v1/*.schema.json`; change
  them only with a new version. One exception: an optional **snapshot** field the Function can do
  without (D29's `transfers`, D40's `baseline`, D56's `survival`) joins v1, though the schema before it refuses a
  snapshot that has it (`additionalProperties: false`). That is allowed only because the review
  Function never validates the snapshot at run time (it reads the JSON as is; keep it so:
  `web/test/review/page.test.ts` serves a snapshot with unknown keys) and handles the field's
  absence; a reader that validates the snapshot, or any change to the events (the applier
  validates them), needs a v2. A new `*_eur` field is taught to
  `test_review_events.SNAPSHOT_PRICES`. Render (new → rendered), rechecks and the
  queue's re-evaluation (D40) stay pipeline-owned.
- **One promotion per route (D53):** a deal stays one trip on one observation; `promotions`
  (schema v18) groups a route's deals (dates): `pipeline.promotion_for` at detection (the
  route's open promotion, else a new one), `promotion_dates` / `promotion_lead` (the cheapest
  live date heads the page, the card and the post), `close_empty_promotions` (no date left open,
  pipeline-owned, after applied events, the recheck and the re-evaluation; reason
  `REJECTED_ALL` or the last date's). Review events stay per deal (no event version); the
  snapshot and `promotions.json` carry an optional `promotion` (v1). The site builds one page
  per promotion (`src/lib/promotion.ts` `pagePromotions` / `promotionDates`): the lead item is
  the page at the slug of the deal that opened the promotion (`website.promotion_path`), member
  items share that `path` (their old URLs 301 from the path history) and every date's price sits
  on its own `data-obs`. Captions and posts list the other live dates (`DealView.other_dates`,
  prices of other deals: `tests/test_traceability.py` references them by deal). Posts are per
  promotion: `_post_planner` queues nothing when the promotion already has posts,
  `post_subject` sends for the lead, `promotion_closed` cancels. **Tolerance** (D53, config
  `detector`): `recheck.recheck` holds a rise within `recheck_tolerance_pct` while
  `still_promotion` against the deal's typical low (ported in `live-check.ts`; cases shared), and
  `detector._already_flagged` re-flags a trip only `reflag_margin_pct` and `reflag_margin_eur`
  below its last deal (`db.recently_flagged_offers` includes expired deals). Measure changes with
  the backtest's `churn` preset.
- Posting queue (D32, `posting_queue`): only an applied approve event queues posts, in the
  applier's transaction (`plan_posts` passed into `apply_pending`). Slot rules stay pure in
  `posting.py` (`next_slot`, `verdict`; `now` passed in, Lisbon days). Channels are named only in
  `posting.CHANNELS` (the SQL CHECK is tested against it). A post goes out only from
  `pipeline.run_publish`, after re-verification; expired/rejected promotions cancel their posts.
  Publishers implement `posting.Publisher` (a story too: `posting.StoryPublisher`) and never
  change a review status (a real one returns `Published(marks_published=True)` and `run_publish`
  calls `pipeline.mark_published`); they signal `PublishWait` (no attempt counted) /
  `PublishCancel` / any other error (retried), read through `posting.attempt`. A real publisher
  that can't post (no secrets, no token) waits, never falls back to a dry run that would settle
  the post. Story states only from `posting.StoryStatus` (SQL CHECK tested against it). Post
  texts: the caption (Instagram) and `captions.whatsapp_text` (stored link and disclosure
  appropriate to the fare source, Telegram), never a hand-built link. A real publisher without its secrets is
  `posting.Paused` (Instagram's own `instagram.Paused`), never the dry run.
- Publishers are registered only in `pipeline.PUBLISHERS` (name → `PublisherKind`: `build`
  from a `PublisherSetup`, `notices` for `queue list`; tested against config's `PublisherName`).
  Both real publishers check the site's JPEGs through `website.image_problem` +
  `posting.live_images` (wait, bounded), redact tokens with `posting.redact`, and signal a
  counted retry with `posting.RetryableSendError`.
- D90: the date that queued a post can differ from its cheapest live date. Use the actual
  subject's verification. After the first send attempt, keep `posting_queue.quoted_fares`
  with the caption and reconcile that subject on retries and stories. A stale render blocks
  a send. Repriced slides have their own `obs-<id>` directory until the original offer
  becomes the one shown again. An expired page ranks offers by their original price.
  Preserve the observation ids in the queue when thinning history. A new id for the
  same terms and amount can confirm an earlier caption (D91).
- Telegram publisher (D38, `telegram.py`): Bot API `sendPhoto` only through `BotApi` (host
  `config.TELEGRAM_API`; the token is in the URL path: errors by type only, any text redacted,
  never a log, the database or CI output; httpx logs URLs at INFO, so never turn that on);
  `chat_id` is `TELEGRAM_CHANNEL`, checked by the factory (`telegram.channel_problem`: @handle
  or numeric id; malformed → Telegram paused with a notice, never a stopped run). Photo
  = the cover of `website.public_jpeg_urls`, caption = the post's text, never cut (over 1024
  UTF-16 units: cancel). Before the request a record goes to the object store
  (`telegram.record_key`), after it the message id: a send whose answer was lost
  (`NoAnswer(sent=True)`, or a record without an id) is cancelled, never resent by itself; only
  Miguel's `queue retry` (a request in the record, applied by `telegram.apply_retries` in
  `run_publish`, D26-style) requeues it. A refused channel or token waits with a notice (never
  cancels: no post lost to setup); errors are classified only in `TelegramPublisher._signal`
  (`CHANNEL_SETUP`, `PERMANENT`, `TRANSIENT_PHOTO`, from the Bot API's texts). Message id on the
  row (`message_id`, v12), its link in `result_url` (shown by `queue list` and `deal check`). It
  never marks a promotion published (that would cancel its Instagram post).
- Instagram publisher (D36, `instagram.py`): the Graph host only from `config.GRAPH_HOSTS` via
  `InstagramConfig.host`, the version from `api_version` (`Graph(http, api, token)`); images only
  `website.public_jpeg_urls` (HEAD 200, https redirects followed, else wait, bounded by
  `images_wait_hours`); poll every child and the carousel container to FINISHED; store every
  container/media id and the first attempt's caption with `db.save_post_progress` as soon as
  known, and check the account's latest posts by that stored caption before creating a
  carousel: a retry must never post twice; a story never reposts its carousel. Code 190 on any
  call waits and leaves a notice (`token_state`). The token never reaches a log, an error
  message (`Graph` redacts it), the database or CI output: a refreshed one lives only at
  `instagram.TOKEN_KEY` in the object store, meta `instagram.token` holds its fingerprint and
  expiry. HTTP in tests: respx only, no real call.
- Affiliate links only from `affiliate.PartnerLinksClient` (Travelpayouts API). Never build
  `marker=` URLs by hand, because Aviasales term 1.4 forbids it. Pick the Project with
  `affiliate.project_for("instagram"|"website")`; never read `project_id` directly (D19).
  Low prices' links go through `pipeline.low_price_links` (created once, stored in
  `partner_links`, capped per collection run, export + build together, by
  `site.max_new_links_per_build`).
  Calendar searches are last in the same budget, capped again by
  `site.max_new_calendar_links_per_run`. Use `pipeline.calendar_partner_links`
  only for a complete match to the supplied search and fare (D95). Show either
  `partner_link` with the site disclosure or `airline_link` with the direct one.
- Affiliate blocks (D37: `<EsimBlock />`, `<InsuranceBlock />`, `<ActivitiesBlock />` in MDX): the
  programme → brand/page map lives only in config `affiliate.programmes` (`ProgrammeConfig`; a new
  programme is a config change, never code). Which (article, programme) pairs get a link is
  `pipeline.block_targets` only; links only via `pipeline.article_links` (website Project, sub_id
  `roteiro-<slug>`/`dica-<slug>`, meta `site.article_links`, pruned to the current pairs and
  Project on every write), exported in `affiliates.json`. `articles.py` reads the front matter
  exactly as the site does (zod + Astro's YAML): change either side together with
  `web/test/fixtures/content-gate-cases.json` (`tests/test_affiliate_blocks.py`,
  `web/test/content.test.ts`); the article key is `content.articleKey` / `Article.key`. On the
  site only through `src/lib/affiliates.ts` (`affiliateBlock`, link via `cta.partnerLink`) and
  `AffiliateBlock.astro`, always with `labels.disclosure.affiliate`; a programme not configured
  or a missing link renders nothing and warns, a block not listed in front matter fails the
  build. **Destination programmes (D73):** `config.DESTINATION_PROGRAMMES` (`hotels`) are
  never MDX blocks (front matter refuses them): one link per destination hub, the page from
  `ProgrammeConfig.city_target` (`destinations`, else `search` with `{city}` = the hub's
  `city_en`), only through `pipeline.destination_targets` / `destination_links` (sub_id
  `destino-<slug>`, meta `site.destination_links`, the run's link budget after the low
  prices'), exported as `affiliates.json` `destinations`; on the site only
  `affiliates.stayLink` + `StayLink.astro` ("Onde ficar", `[data-stay]`): the hub and
  **live** promotion pages, with `labels.disclosure.affiliate`, **never a price**, never a
  script. `hotels: null` until Miguel connects a programme (`docs/runbooks/hoteis.md`).
  Every Astro build is `astro build --force` (`npm run build`,
  `build:fixtures`, `test/build-site.ts`): Astro's content cache ignores schema changes in
  `src/lib/content.ts`.
- Domain moves go through `site.base_url` + `site.legacy_hosts` and the Bulk Redirect in
  `docs/runbooks/brand-switch.md`; Pages `_redirects` can't match hosts. Page paths need a stable
  key in `website/routing.current_pages` (`deal:`, `route:`, `origin:`, `destination:`) so renamed
  slugs get a 301 (`website/redirects.py`); old URLs of pages that left the site get a rule there
  too (expired promotions → route, `/guias/` → `legacy_path`); a rule only targets a built page
  (never another rule), and over Cloudflare's 2000 rules the build fails. Never let an old URL 404:
  `tests/test_crawl.py` crawls the old site's URLs on the real Astro build; `site crawl` the live one.
  Destination hubs (D30) keep their published slug: the site data export records
  `destination:<code>` paths in `site.paths` and `website.destination_slugs` reuses them; never
  derive a hub slug without that history.
- Secrets only via `.env` (`Secrets` in `config.py`). Never commit `.env`, `data/`, `output/`.
- Update README.md, CLAUDE.md and DECISIONS.md in the same commit as a feature.

## Layout
- `src/escapadinha/collector/ryanair.py` (D47): `parse_fares` (pure), `request_params`, `booking_url`,
  `user_agent`, `RyanairSource.fetch_group` (a `hotlist.Group` + month, D81; `parse_group`) and
  `fetch_fares` (one airport pair + month: the live check), `RyanairError` (`blocked` pauses
  the source), `AIRLINE_SOURCES`; `hotlist.py` (pure): `pairs`, `groups`, `plan` → `HotPlan`
  (open promotions' months first, then the rotation from the stored cursor); wired by
  `pipeline.run_airlines` (+ `airline_pause`, `also_seen`, `live_check_query`), CLI `airlines`
- `src/escapadinha/probe/` (D48, D49): `engine.py` (shared: `Result`, `Option`, `Search`, `Missed` = the page a search stopped at, evidence only, D81, `View`,
  `Wall`, `airline_code`, the `Engine`/`Session` protocols, `Bound`), `browser.py`
  (`ChromeSession`: the one Chrome window), `kayak.py` (`search_url`, `Card`, `parse_card`,
  `cheapest_nonstop`, `wall_reason`, pure `search` over a `Kayak`, `ChromeKayak`),
  `wanted.py` (pure: `Trip`, `plan`, JSON), `google_flights.py`
  (`search_url`, `parse_result`, `cheapest_nonstop`, `parse_booking`, `airline_code`, `wall_reason`,
  pure `search` over a `Flights`, `ChromeFlights` = Playwright on the PC's Chrome), `results.py`
  (pure: record/document, `to_observations`), `runner.py` (`run`: list → searches → one results file
  + `probe/state.json`); wired by `pipeline.run_probe_wanted` / `run_probe_import`, CLI `probe`
- `src/escapadinha/collector/`: `TravelpayoutsSource` (+ `RateLimiter`), `plan.py` (the day's pass,
  D42; `deep_routes_by_demand`, D45), `runner.collect` (runs a `Plan`), `catalogue.py`, `eurostat.py` (D45),
  `graphql.py` (D43: `GraphQLClient.prices_round_trip`, `parse_response`, pure `match` → `Match`;
  enrichment only, never a price source; wired by `pipeline.run_enrich` / `enrich_offers`)
- `src/escapadinha/discovery.py`: pure `Catalogue.from_payloads` + `discover` → `Found` routes with kind
- `src/escapadinha/demand.py`: pure route demand from Eurostat (D45): `parse_jsonstat`, `ICAO_IATA`,
  `route_demand` → `Demand` (`pax_month`, `period`, `months`, `zero_months`), `rank_routes`;
  `collector/eurostat.py`: `EurostatClient.passengers`, `since_month`, `archive`; wired by
  `pipeline.run_demand` inside `run_discover` (`Discovery.demand` → `DemandUpdate`)
- `src/escapadinha/routes.py`: `sync` (config → `routes` table), `apply_discovery`, `mark_dormant`,
  `all_routes`/`active_routes`/`get_route`
- `src/escapadinha/storage/objects.py`: `ObjectStore` + `LocalObjectStore` (`data/objects/`); `archive.py`: per-run raw archive
- `src/escapadinha/storage/s3.py`: `S3ObjectStore` (R2, conditional-write lock); `sync.py`: database
  pull/push, `run_session` (lock → pull → daily backup → push → unlock), restore, `store check`;
  `mirror.py`: `Mirror` (a local folder also kept under a store prefix: `photos/`, `photos-web/`, `promos-web/`, `output/`;
  `made_once`, `versions` = MD5s from the listing, `in_threads`)
- `src/escapadinha/run_path.py`: fast/full decision (`decide` → `PathDecision`, its `prices` =
  `site_data.RoutePrices` reused by the export while `still_true`, D115; `fingerprint` of an export,
  `record_full_path(ctx, conn, export)`: records the export the full path wrote, never a re-read)
- `.github/workflows/pipeline.yml`: `escapadinha run` on Actions, dispatched every 30 min (D41,
  D46); its only trigger is `workflow_dispatch`, `full` input → `--full` (D25; the review
  Function sends it after a decision, D62). `pipeline-fallback.yml`: the schedule's fallback (D41).
  `tests.yml`: pytest on every pull request (D64; `tests/test_workflow.py` pins it)
- `docker/probe/`: the probe's container (D50): `Dockerfile` (Python 3.14, `uv sync --frozen`,
  `playwright install --with-deps chrome`, `xvfb-run … escapadinha probe`), `compose.yaml`
  (volume `pontonomada-probe` at `/root/.pontonomada`, `env_file` `.env`); `.dockerignore` at the root
- `workers/scheduler/`: the scheduler Worker (D41): `wrangler.toml` (cron, vars), `src/schedule.js`
  (`tick`, `settings`, `recentRun`, `redact`), `src/index.js` (the Worker's `scheduled`),
  `src/fallback.js` (the Actions fallback's entry, exit codes), `test/` (node:test); runbook
  `docs/runbooks/agendamento.md`
- `src/escapadinha/detector.py`: daily-low `baseline` per route+month (days with 2+ departure
  dates, cheapest/dearest daily low, `cv`, `min_low`, `median_lead_days`), `is_mature` /
  `is_mature_for_promotions` (D40), `confidence` / `at_least` / `is_new_low` (D44), `evaluate`
  (candidates), `low_prices`, `detect_route`, `detect` (→ `Detection(low_prices, candidates)`)
- `src/escapadinha/outcomes.py`: promotion outcomes (D56): `EXPIRY_KINDS`, `EXPIRY_KIND_PT`,
  `approximate`, `Outcome` + `outcome` (from a deal, its observation and `db.month_observations`),
  `breadth`, `Slice`/`SLICES`, `survival` → `Group` (`Clock` per start, `Horizon` per hour mark),
  `report`, `markdown`, `to_json`; CLI `outcomes`
- `src/escapadinha/backtest.py` + `scripts/backtest_detector.py`: the detector backtest (D44):
  `open_copy` (read-only → memory), `cycles` (every finished cycle, `Run.cache` False when the
  cache failed, `Run.answered_before` with `months_ahead`: the near months it answered), `replay` (rule sets × runs → `Replay`; `_State` rechecks its open deals and holds
  the re-entry exceptions, D112; candidates judged by the recheck within 24 h and in hindsight), `rule_sets` presets, `state`, `markdown`/`to_json`;
  the probe section (`cache_deals`, `ProbeRule`, `fires`, `probe_grid`, `probe_report`, D65)
- `src/escapadinha/recheck.py`: `recheck` (D53 tolerance), `promotion_expiry` (D40) and the
  probe rule (D65): `CACHE_SOURCES`, `probe_sightings`, `cheapest_per_search`, `found_moment`,
  `is_nonstop`, `newest_search`, `rises_above`, `contradicting`, `probe_contradiction` →
  `Contradiction`
- `src/escapadinha/pipeline.py`: DB wiring per CLI step (`run_discover`, `run_dormancy`,
  `run_missing_photos`, ...), plus review actions (`live_check`, `approve`, ...). The run
  steps with their own run row that never fail the run (D63: `run_airlines`,
  `run_probe_import`, `run_enrich`/`enrich_offers`, `run_special_offers`) are each a `RunStep`
  (`plan`, `run` on a `StepRun`, `archived`, `finish`) run by `run_step`, the one owner of the
  row, its archive, status and counts; an error becomes `StepFailed` (`guard`, also around
  `run_probe_wanted`). Every summary is a `StepSummary` (`describe()`, `line()`); a new such
  step is a `RunStep`, never another loop
- `src/escapadinha/cli.py`: the Typer commands and `run` (`_run_steps`, `_pipeline_steps`);
  `_step` prints a run step's `line()` and errors (the one wrapper, D63; `_airlines`,
  `_probe_import`, `_probe_wanted`, `_enrich`, `_special_offers` are one-line names over it)
- `src/escapadinha/auto_review.py`: the automatic approval's pure rules (D46: `disqualified`, `ACTOR`,
  `NOTE`, `summary`; no daily cap, D51); wired by `pipeline.run_auto_approve`
- `src/escapadinha/review.py`: status transitions + `check_decision`; `review_events.py`: event log (write,
  `pending`, `apply_pending`); `review_snapshot.py`: `review/snapshot.json` + `review/slides/`;
  `web.py` + `templates/review.html.j2`: the local review page
- `contract/review/v1/`: JSON Schemas of review events and the snapshot (the review Function's contract);
  `fixtures/live-check-cases.json`: live-check cases shared by the pipeline and the Function
- `src/escapadinha/renderer/templates/`: `base.html.j2` (tokens, fonts, scrims, components, fitText),
  `_ui.html.j2` (masthead, price block, dots, credit) + `deal/`, `guide/`
- `docs/design/`: `design-system.md` (the visual contract) + `tokens.json`, generated from
  `renderer/tokens.py` (`tokens.write_json()`; a test fails if stale or below WCAG AA). Fonts in
  `assets/fonts/` (OFL WOFF2), logos `assets/logo-light.svg` / `logo-dark.svg`.
- `src/escapadinha/captions/templates/`: `deal.txt.j2`, `guide.txt.j2`, `whatsapp.txt.j2`
- `src/escapadinha/posting.py`: posting queue rules (`CHANNELS`, slots, `verdict` →
  `VerdictAction`, `story_verdict`, `StoryStatus`) + the publisher protocol (`Publisher`,
  `StoryPublisher`, `Published`, `PublishWait`, `PublishCancel`, `attempt`, `DryRunPublisher`,
  `Paused`);
  DB wiring in `pipeline.run_publish` (`publishers_for`, `PostResult.action`: `PostAction`,
  stories in `_run_stories`), the queue read with `db.posts`
- `src/escapadinha/telegram.py`: `BotApi` (token redacted, `NoAnswer`/`BotApiError`),
  `TelegramPublisher` (send record, `_signal`), `message_link`, `unconfirmed`/`request_retry`/
  `apply_retries` (`queue retry`), `problem_state`/`notices` (meta `telegram.problem`); runbook
  `docs/runbooks/telegram.md`
- `src/escapadinha/instagram.py`: `Graph` (calls, token redacted), `classify` (Graph error →
  wait/cancel/retry), `InstagramPublisher` (carousel, story, limit,
  polling, `_reuse`/`_finish` resume), `Paused`, `ensure_token` (refresh, stored token),
  `token_state`, `notices`; runbook `docs/runbooks/instagram.md`
- `content/guides/*.yaml`: hand-written guide content (`reviewed: true` after fact check)
- `src/escapadinha/website/`: `astro.py` (`site build`: npm ci stamp, `astro_build`, `finish`),
  `routing.py` (`plan`/`write`: `_redirects` only to built pages, chains collapsed, fails over
  2000 rules; `commit`: the build's paths join `site.paths` only after the deploy),
  `node.py` (finds npm/npx/node, `run` with the full path's one deadline, `web_dir`/`dist_dir`,
  `BuildError`; light, so the CLI imports it at the top),
  `crawl.py` (`site crawl`: a sitemap against a build or the live site),
  `images.py` (promotion WebP/thumb/OG + JPEG slides for Instagram, D36; destination photos, D79), `redirects.py` (rules), `deploy.py` (wrangler in `web/`,
  `function_files`, `deploy_hash`, fixture refusal); `__init__.py` shares with the export
  `public_deal_rows`, `route_slug`, `promo_slug`, `deal_image_paths`, ... (the Jinja site was
  deleted in #23 phase 2; its old URLs, `docs/cutover/jinja-sitemap-2026-10-14.xml`, must keep
  resolving: `tests/test_crawl.py`).
- `src/escapadinha/school_holidays.py` + `content/school-holidays.yaml`: school holidays by network
  (D61: `Network`, `Break` with `page_slug` and the ± 1 day window, `Calendar.published` = the
  breaks only once a human set `reviewed: true`; `load_calendar` refuses a non-https source, a
  slug twice, an end before its start), exported as `school-holidays.json` (`meta.files.school_holidays`,
  schema `school-holidays.schema.json`; the committed fixture is the draft: networks, no break);
  the site's filter and pages (`/ferias-escolares/<slug>/<origem>/`) share the pontes' window
  rule (`explorer.fitsWindow`), `explorer-data.upcomingSchoolHolidays`, titles in
  `format.schoolHolidayName` / `schoolHolidayTitle`; dates in `docs/research/2026-11-05-ferias-escolares.md`
- `src/escapadinha/pontes.py` + `content/holidays.yaml`: Portuguese holidays 2026–2027 and their
  long weekends (D31; pure `long_weekend`/`pontes`, exported as `pontes.json`, past ones too, raw
  values only). The explorer (D66) shows one date range per ponte and break, the days off, and
  links an origin's ponte or break page only when `explorer-data.ponteResults` /
  `breakResults` (what that page itself lists) is not empty; else the name is plain text and
  the page stays built. The ponte rule (departure and return inside the window) and the weekend rule
  live in `web/src/lib/explorer.ts` (explorer + ponte pages); titles in `format.ponteTitle` with
  the article from config `origins_article` (`origins.json` `article`), never a map in code
- `src/escapadinha/site_data.py`: website data contract v1 (`export_site_data` → `site.data_dir`,
  `generate_fixtures`); schemas + committed fixtures in `contract/site/v1/` (D27)
- `src/escapadinha/articles.py`: the MDX articles' front matter as the pipeline sees it
  (`published`: the review gate; `Article.key`, `sub_id`) for the affiliate blocks (D37)
- `web/`: the Astro site (D28): `src/pages/` (home, `promos/`, `voos/` route pages, `partidas/`
  origin pages, `destinos/` hubs, D30; `roteiros/`, `dicas/` D33; `sobre/`, `privacidade/`,
  `robots.txt` D34), view logic in `src/lib/`
  (`promotion.ts`, `routes.ts`, `low-prices.ts`, `format.ts` + `dates.ts`, `cta.ts`, `content.ts` +
  `itinerary.ts` + `related.ts`, `affiliates.ts` (blocks D37, components in
  `src/components/mdx-components.ts`); SEO D34: `structured-data.ts`, `sitemap.ts` (Astro integration),
  `indexable.ts` (D55),
  `search-widget.ts`; D67: `nav.ts`, `highlights.ts`, `list-filter.ts`, `feed.ts` + `pages/promos/feed.xml.ts`; D79: `calcada.ts`, `photos.ts`, `content-list.ts`, `trip-dates.ts`;
  D68: `months.ts` + `pages/partidas/[slug]/meses.astro`),
  `src/content.config.ts` + `src/collections.ts` (MDX collections + review gate), tests in
  `web/test/` (fixture build + a configured build with fake analytics/widget values in
  `build-site.ts`, `scale.test.ts` full-size synthetic build, traceability, internal links,
  `content-pages.test.ts`, `seo.test.ts` + `jsonld.ts`, `seo-configured.test.ts`)
- `docs/runbooks/`: pt-PT step-by-step guides for things only Miguel can do (e.g. `brand-switch.md`,
  `search-widget.md`, `instagram.md`, `telegram.md`, `agendamento.md`, `hoteis.md` (D73), `rever-conteudo.md`: reviewing MDX drafts in `npm run dev:fixtures`)
- `web/`: the Astro site (own `package.json`, Node 22): `src/lib/site-data.ts` (load + ajv
  validation) behind `virtual:site-data`, `format.ts` (pt-PT), `promotion.ts` (view of a
  promotion), `cta.ts` (booking button + disclosure); `src/layouts/Base.astro`, `src/components/`,
  `src/pages/` (`index`, `promos/[slug]`, `404`, `og-default.png`); `scripts/tokens.mjs`;
  `test/` (vitest); `lighthouserc.cjs`; CI in `.github/workflows/web.yml`
- `web/functions/review/index.ts` + `[[path]].ts`: Pages routes `/review` and `/review/*`, both
  `serve` from `web/functions/_lib/review/`: `handler.ts` (routing, decisions), `access.ts` (JWT),
  `live-check.ts` (port of the recheck), `rules.ts` (port of `review.check_decision`),
  `events.ts` (event keys, pending, dispatch), `page.ts` (the queue HTML), `serve.ts` (runtime deps)
