# Decisions

## D1: Price source: Travelpayouts / Aviasales Data API (2026-10-12)
Options were reviewed in October 2026:
- **Amadeus Self-Service** was shut down on 2026-07-17.
- **Kiwi Tequila** has been partner-only since 2024.
- **Skyscanner** is for approved high-traffic partners only and reportedly forbids caching.
- **Duffel** is open, but every search is billed at $0.005 when there are no bookings
  (about $100+/month for daily collection).

Travelpayouts is free, has open signup, is designed for content sites, and pays a
commission through the affiliate marker.
**Trade-off:** the data is a cache of recent user searches, not live. We store `fetched_at`
and the raw item, treat only the latest run as deal candidates, and every caption says when
and where the price was found.

## D2: Never fabricate prices
Observations are only built from API payloads. Items with no return date or no positive
price are dropped, not patched. There is no demo/seed command: tests use synthetic data in
temp directories only. Deals reference `observation_id` (UNIQUE), and `meta.json`
repeats the trace.

## D3: Detector: typical low per route and month (revised 2026-10-12)
- The first version used the median of all fares per route. On real data it flagged 9 of 10
  routes, because a route's cheapest dates always look 40–60% "below" that median.
- Now:
  - **Baseline:** the median of daily lows (each day's cheapest found price) per route and
    departure month.
  - **Deal:** a fresh price ≤ (1 − threshold) × baseline (and, since D24, ≥ `min_saving_eur`
    below it; lower tier "low price" at `low_threshold`).
  - **Sorting:** biggest discount first.
- Days are keyed by `found_date`, so the first fetch already holds about a week of baseline
  days. The user chose this so deals can start immediately.
- Candidates are days inside `max_offer_age_days`, and the baseline uses only older days,
  so a candidate never lowers its own baseline.
- The baseline is "insufficient" below `min_baseline_days`. During that time only an
  explicit per-route `price_cap_eur` can flag a deal. (Since D40 promotions need their own,
  stricter maturity, and only days with two departure dates count.)
- Known bias: the cache keeps fewer old prices, so early baselines are a little noisy. Our
  own runs fill this in over time.

## D4: Round-trips, 2–10 nights, 3 departure months
Matches the "ida e volta desde X €" format. One API call per route per month returns the
cheapest round-trips. We filter by nights locally.

## D5: Photos: Pixabay, downloaded and cached (revised 2026-10-12)
The plan picked Pexels, but its API page says "New API key issuance is currently paused".
Pixabay replaced it:
- Free key, 100 req/min.
- The Content License allows commercial use and modification.
- The API forbids permanent hotlinking, so images must be downloaded, which fits pre-rendered PNGs.

Unsplash was rejected because its API rules require hotlinking and download-event pings.
Contributor credit is stored and printed in every caption even though the license doesn't
require it. Trade-off: standard keys get at most 1280 px images (`fullHDURL` needs approved
full access).

## D6: Rendering: HTML/CSS + Playwright, assets as data URIs
Templates are plain HTML/CSS that a designer can edit. Photo, font and logo are inlined so
rendering works offline from `about:blank`. Long text shrinks via a small `fitText()` JS
helper. All slides are 4:5 (1080×1350) because Instagram crops carousel items to the
first item's ratio.

## D7: Fonts: system fonts by default, no bundled download (replaced by D22, 2026-10-13)
Headlines use Bahnschrift or Segoe UI Black. `assets/fonts/display.ttf` (OFL) is picked up
when present. This keeps the repo free of third-party font binaries until a brand font is chosen.
**Replaced:** the brand fonts are chosen (D20) and self-hosted as WOFF2 in `assets/fonts/` (D22);
`display.ttf` is no longer read.

## D10: Found date vs fetched date (2026-10-12)
The first real response showed that `prices_for_dates` returns prices users found up to about
7 days earlier (the link's `search_date`), not only the last 48 hours. We store `found_date`
(schema v2). Captions say "encontrado a <found> … verificado a <fetched>". The detector skips
offers older than `max_offer_age_days`. API timestamps are UTC, so local trip dates are read
from the link path (`LIS1811LON2211` → 18/11, 22/11) with UTC as the fallback.

## D11: Always name the arrival airport (2026-10-12)
The first real deals to Paris all landed at Beauvais (BVA), about 80 km away. Deals show the
arrival airport on slide 2 and in the caption. Airports listed in `i18n_pt.REMOTE_AIRPORTS`
(BVA, BGY, …) also appear in the headline and on the cover.

## D9b: Collection every 2 hours (2026-10-12)
To catch deals before competitors, the task runs every 2 h around the clock (12 runs/day,
360 API calls/day against a 600/min limit). The runner goes through cmd.exe because
PowerShell 5.1 turns uv's stderr progress into errors.

## D12: Aviasales program terms, checked 2026-10-12
- **Allowed:** "Content creation: any channels", which covers Instagram. Reward is 1.1–1.3%
  with a 30-day cookie.
- **Not allowed:** paid search and media buying. Using the brand in PPC, or PPC linking straight
  to Aviasales, gets the account blacklisted (term 1.2).
- **Marker:** 789000 is the account ID. The dashboard puts `marker=789000` in its own links.
- **Project:** ID 584711 for https://www.instagram.com/ondestaanocas/ (created 2026-10-12).
  Its channel URL is locked once connected to programs; a renamed handle needs a new project.
- **Resolved:** term 1.4 allows only the network's own promo tools. Deals now get links from the
  partner links API (`POST /links/v1/create`, trs=584711, sub_id=deal-<id>), stored in
  `deals.affiliate_url` (schema v3). Failures are recorded with no fallback to a hand-built
  `marker=` URL.

## D13: Portuguese audience, recheck, direct only, no scraping (2026-10-12)
- **aviasales.pt:** aviasales.com defaults to USD/English/lb/AM-PM even from Lisbon.
  aviasales.pt shows EUR and EU formats (the UI is English or Russian only). The collector uses
  `market=pt`, and links go to aviasales.pt; the partner links API accepts .pt URLs.
- **Alternatives checked:**
  - Kiwi.com data API needs 50k MAU.
  - Skyscanner (Impact) needs about 5k visits/month and manual approval.
  - eDreams/Opodo (Awin) and KAYAK need applications and give no price data.
  - Only Aviasales gives free price data, and the price shown must come from the same place as
    the link. Revisit Skyscanner once the website has traffic.
- **Recheck:** cached prices moved within 2 hours (OPO-PAR 60 → 70 €). Open deals are
  re-verified on every run and expire when the trip is no longer offered at or below the
  deal price, or the price is no longer fresh.
- **direct_only:** a "Lisboa → Paris 91 €" deal returned via Beauvais → Milan-MXP, then
  self-transfer to Bergamo → Lisbon, sold by an agency. Deals and baselines now use nonstop
  round trips only (configurable).
- **No scraping:** Skyscanner, Kiwi, eDreams, Google Flights and airlines forbid automated
  collection. Ryanair actively litigates (CJEU Ryanair v PR Aviation, 2015), and bypassing bot
  detection is off-limits. Legitimate routes to more data: the Aviasales Search API (approval),
  Duffel (paid, live, no Ryanair), Skyscanner affiliate, manual review before posting.

## D14: Approval queue (v2, 2026-10-12)
- A local FastAPI page on 127.0.0.1 with no login. It only runs on this PC, while
  `escapadinha review` is open.
- The rules live in `review.py` and `pipeline.py`, so the CLI and the page can't disagree.
- **Approve = live price check + approval:** the cache moved 60 → 70 € within hours on day one.
  A live check costs one API call (route and departure month), and its prices are stored as a
  `live_check` run that is excluded from "latest full run".
- **Statuses:** `published` is set by hand until Instagram publishing exists (next v2 step).
- **Schema v5:** `fetch_runs.scope`, plus deal `output_path`, `reviewed_at`, `review_note`,
  `published_at` and `post_url`.

## D15: Website (v3, 2026-10-13)
- **Choices (by the user):**
  - Brand "Onde está a Nocas?", matching the Instagram account.
  - Cloudflare Pages on the free `*.pages.dev` subdomain (.pt later).
  - The site shows approved and published deals while they're valid.
- **Static generation from SQLite with Jinja,** the same stack as the slides. There's nothing
  to host or patch, and the site is rebuilt on every collection run.
- **Deploy:** wrangler Direct Upload (pinned version). It skips the upload when the content
  hash is unchanged, ignoring the build timestamp, to avoid a deployment every 2 h with the
  same deals.
- **Trust rules carry over:** only human-approved deals. Expired pages stay but are
  `noindex` with no CTA. Every page shows when the price was found and checked, and has the
  affiliate disclosure. Route pages publish only typical lows backed by
  ≥ `min_baseline_days` days of data.
- **Project creation via REST API:** `wrangler pages project create` (4.149) delegated a missing
  project to the Workers flow, which auto-detected the repo as a Hugo site and failed.
  `site setup` now calls `POST /accounts/{id}/pages/projects`. wrangler only does `pages deploy`,
  and it runs inside `site/` so it never scans the repo. The token is user-scoped with
  "Cloudflare Pages: Edit" only.
- **No cookies of our own;** analytics are optional via Cloudflare Web Analytics (cookieless).
- **Brand hashtag** comes from the handle (`#ondestaanocas`), not the display name.

## D8: Stack
Python 3.14 via uv (latest stable), typer, httpx, pydantic-settings, stdlib sqlite3
(plain SQL, `PRAGMA user_version` for schema versioning), jinja2, playwright, pytest + respx.

## D9: Scheduling: Windows Task Scheduler
Runs `escapadinha run` 3×/day on this PC with daily log files. The SQLite DB stays local,
so nothing has to be hosted.

## Roadmap
- **v2: approval queue (done, D14) + Instagram publishing (next).**
  - Review step moves deals `rendered → approved/rejected`.
  - Optional Duffel live re-check before posting.
  - PNG → JPEG (the Graph API accepts JPEG only), uploaded to public storage (R2/S3).
  - Graph API carousel (≤10 items, caption on the parent container) and a Story from slide 1.
  - Needs: an Instagram professional account, Business Login with
    `instagram_business_content_publish`, and `/content_publishing_limit` checks
    (100 posts/24 h). Confirm the Standard vs Advanced access needs at the start of v2.
- **v3: website (live at ondestaanocas.pages.dev, D15) + hotels.**
  - Static site generated from the DB (Cloudflare Pages) with per-route SEO pages.
  - Hotels: redo the API research then.

## D16: Brand name "Ponto Nómada" (2026-10-13)
- **Decided by Miguel** from a sketch by his partner: name **Ponto Nómada**, tagline
  "A Nocas pelo mundo, o mundo ao teu alcance.", positioning "Viagens · Inspiração · Experiências"
  (aspirational concept: mountains mark, serif-ish display type, sunset/sea imagery).
- "Onde está a Nocas?" was the placeholder; the Instagram handle `@ondestaanocas` stays until Miguel
  renames the account (a renamed handle needs a new Travelpayouts Project, see D9).
- Availability checked 2026-10-13: `pontonomada.com` free (Verisign RDAP 404); `pontonomada.pt` and
  `ponto-nomada.pt` have no DNS, registry confirmation pending in the brand runbook (issue #22);
  Instagram `@pontonomada` and `@ponto.nomada` show no profile.
- **Consequences:** `brand.name`/`brand.tagline` in config drive the site and slides; `site.base_url`
  and the Cloudflare project stay on `ondestaanocas.pages.dev` until the domain is connected (#22 → #23).
- Domain, redirects and per-channel Projects: D19.

## D17: Routes as data (2026-10-13, #2)
- **Why:** "all flights from Portugal" is ~300 direct routes plus long-haul, and the list must
  maintain itself (discovery, dormancy). A static config list cannot do that.
- **What:** schema v6 adds a `routes` table (origin, provider city code, `city_pt`, `kind`
  `europe`/`long_haul`/`domestic`, nullable rule overrides, `status` `active`/`dormant`,
  `discovered_at`, `last_observed_at`). It is the source of truth; the collector, detector,
  recheck, live check, website and photos all read it.
- **Config only shapes it:** per-kind defaults, per-route overrides, exclusions, the long-haul
  list, and a `seed` inserted once into an empty table (the 10 original routes, kind `europe`,
  so behaviour is unchanged). `routes.sync` runs on every command: it seeds, adds long-haul
  routes and mirrors the overrides into the table (no override = NULL = kind default).
- **Rules:** `europe` and `domestic` are nonstop both ways, 2–10 nights (as before, D13).
  `long_haul` allows 1 stop each way and 7–21 nights (spec #1). The nights range is applied by
  the collector and again by the detector, so offers stored under an older range never enter
  a typical low. Unknown transfer counts never pass a stop limit.
- **Excluded routes** are not seeded and not collected; a route excluded later stays in the
  table (its page and history are kept).

## D18: Observations stored once, raw responses archived per run (2026-10-13, #3)
- **Why:** the source is a cache, so every 2-hour run returns mostly the same offers. On the
  real database 6644 rows held 606 distinct offers (most seen in 13–15 runs); at ~300 routes
  that would be ~170k rows/day, and `raw_json` was most of the 9.4 MB.
- **Identity:** (source, origin, destination, departure_at, return_at, airline, flight_number,
  price, found_date). The UTC timestamps come from the API item (`departure_at`/`return_at`
  columns); `found_date` is part of it, so a new search of the same price is a new observation.
- **Repeat:** `last_seen_at`, `last_run_id`, `seen_count` (+1 once per run). `run_id` and
  `fetched_at` stay the first sighting, so traceability points to the first run's payload.
- **A run's prices** = offers with `last_run_id >= run`. Detection skips offers that already
  have a deal (any status): the same row can come back after its deal expired.
- **Raw archive:** one gzip JSON per run (request params without the token + verbatim payload)
  behind `ObjectStore` (get/put/list/delete/lock), local directory now, R2 in #4 with the same
  contract tests. A failed archive write marks the run `partial` with the error.
- **Migration 7** keeps every deal's observation id, sums sightings into `seen_count`, and
  archives the old `raw_json` per run as `reconstructed` objects (items grouped per route, as
  whole responses were never stored). Result on the real DB: 9.4 MB → 0.65 MB + 0.8 MB archives.

## D19: Domain `pontonomada.pt`, host redirect, one Travelpayouts Project per channel (2026-10-13)
- **Domain:** `pontonomada.pt` is the canonical domain (registered by Miguel on 2026-10-13 at **PTisp**,
  4,91 € the first year, 22,76 €/year renewal incl. VAT; cheapest of PTisp, OVHcloud 20,90/16,47 €,
  Amen 48,59/48,59 €; Hostinger doesn't sell .pt; Cloudflare doesn't sell .pt; WHOIS kept private). `pontonomada.com` is optional and only redirects.
  Config: `site.domain` names it; the switch itself is one line, `site.base_url`. The Pages
  project keeps the name `ondestaanocas` (Pages projects can't be renamed).
- **Host redirect = an account-level Cloudflare Bulk Redirect**, set up by hand (runbook step 6):
  `ondestaanocas.pages.dev` (include subdomains, so per-deploy `<hash>.` URLs too),
  `www.pontonomada.pt` and the `.com` → `https://pontonomada.pt`, 301, preserving path and query.
  Why: Pages `_redirects` only matches paths, never the host; Bulk Redirects are what Cloudflare
  documents for `*.pages.dev` → custom domain, work for hostnames outside our zones, are free
  (Free plan: 15 rules, 10 000 URLs) and run before Pages, so they cost no Worker requests.
  Rejected: a Pages Functions `_middleware` checking `Host` (code on every request, counts
  against the Workers free quota, and `_redirects`/`_headers` stop applying to Function
  responses); zone Redirect Rules (`pages.dev` isn't our zone).
- **Generated by the build** (`website/redirects.py`), deployed with the site:
  - `_headers`: `X-Robots-Tag: noindex` for every `site.legacy_hosts` entry that isn't the
    `base_url` host, and for `<hash>.<project>.pages.dev`. Listing the current host in
    `legacy_hosts` is harmless (it's skipped), so the switch stays a one-line change and search
    engines drop the old host even before the Bulk Redirect exists.
  - `_redirects` (301): `site.redirects` from config, every path a page was published at before
    (kept in `data/site_paths.json` by stable key: deal id, route key, guide slug), so renamed
    slugs keep working, and short `/promos/<id>` aliases. Pages applies `_redirects` before
    files, so a rule whose source is a current page is never written (config ones are reported).
    Removed pages (e.g. a dropped route) aren't redirected: an honest 404. Max 2000 rules.
- **One Travelpayouts Project per channel** (`affiliate.projects: {instagram, website}`), because
  a Project's URL is fixed once it joins a program. Captions, slides and `meta.json` use
  `instagram` (falls back to the old `affiliate.project_id`); the website uses `website`, falling
  back to the Instagram one. Website links still come only from `PartnerLinksClient`
  (`sub_id=site-deal-<id>`) and are cached per Project in `data/site_links.json`, not in the DB, to
  avoid a schema change while #2 changes the schema. A failed website link falls back to the deal's
  stored tracked link (Instagram Project) and is retried on the next build; never a `marker=` URL.
- **Order matters:** website Project only after the domain is live; Instagram rename together
  with its new Project and `brand.handle`; keep Project 584711 while live deals use its links.
- **Progress 2026-10-13 (with Miguel, built-in browser):** zone `pontonomada.pt` added to Cloudflare
  (Free plan, no DNS records yet, AI crawler defaults left as recommended); `.pt` active at PTisp,
  DNSSEC off, nameservers set to `laura.ns.cloudflare.com` / `rene.ns.cloudflare.com`. Pages custom
  domain (runbook step 4) waits until Cloudflare reports the zone active.
- **Progress 2026-10-13 evening:** the `.pt` registry took the new nameservers (PTisp showed them saved
  before DNS.pt published them) and the zone went active. Pages custom domains `pontonomada.pt` and
  `www.pontonomada.pt` added (step 4; Cloudflare created the proxied CNAMEs). `site.base_url` is now
  `https://pontonomada.pt`, `www.pontonomada.pt` joined `legacy_hosts`; built and deployed with
  `--force` (step 5): canonical links and `sitemap.xml` use the new domain and `ondestaanocas.pages.dev`
  answers `X-Robots-Tag: noindex`. Bulk Redirect (step 6) live the same evening: list
  `pontonomada_hosts` (`ondestaanocas.pages.dev` incl. subdomains, `www.pontonomada.pt`; 301, query, subpath
  and path suffix kept) enabled by rule "Dominios antigos para pontonomada.pt"; checked with curl
  (`/voos/lisboa-londres/?x=1`, a per-deploy `<hash>.` host and `www` all 301 to the same path on
  `pontonomada.pt`). Website Travelpayouts Project (step 8) the same evening: "Pontonomada" **585209**
  for `https://pontonomada.pt`; Aviasales was available to it right away (no separate join). Route pages'
  low-price buttons now carry links created for 585209 (`partner_links`), checked on the live site.
  #22 closed on 2026-10-14 with steps 1–8 done. Miguel keeps `@ondestaanocas` for now; the rename with
  its own Project (step 9) moved to #27, so `brand.handle` and `affiliate.projects.instagram` (584711) stay.

## D20: Visual direction A "Caderno de Viagem" (2026-10-13, #11)
*Replaced by D79 (2026-12-21) on the site: palette, type roles, components. The slides keep this
composition in the new colours.*

- **Decided by Miguel (2026-10-13): direction A, as is** (no mix, no further notes). Three
  directions were built as real pages (`uv run escapadinha design directions`, then open
  `output/directions/index.html`); B and C below are kept for the record.
- **Starting tokens for the design system (#12)**, from `design_directions/directions.py`:
  - Type: **Fraunces** (headlines and prices) + **Source Serif 4** (body and data), both SIL OFL 1.1,
    to be self-hosted (replaces D7's font choice).
  - Light: bg `#F5F0E6`, surface `#FFFDF8`, ink `#1E1B16`, muted `#5F574B`, accent (terracotta)
    `#A23E1C` with white text, rules `#D3C8B4`.
  - Dark: bg `#16140F`, surface `#201D17`, ink `#EEE7D8`, muted `#B3A994`, accent `#F0936B` with
    `#16140F` text, rules `#3D372C`. Every body-text pair passes WCAG AA (min 5.70:1).
  - Photo treatment: large captioned photos with credit; layout: masthead, column rules, drop caps.
- **Known weakness to solve in #12:** A is the slowest of the three to scan for a price, so price,
  dates and the "found on" line need a consistent, prominent component on cards, slides and pages.
- **A · Caderno de Viagem** (editorial magazine): Fraunces + Source Serif 4; paper, ink and a
  terracotta rust; large captioned photos, column rules, drop caps; literary tone where each price
  is a verified fact. Most aspirational and best for long itineraries, slowest to scan for a price.
- **B · Pôr do Sol** (warm sunset/coastal, closest to the partner's sketch): DM Serif Display + DM Sans;
  sand, coral, dusk purple and sea teal, night-blue in dark mode; rounded "postcard" photos with a warm
  wash, sun-over-mountain-and-sea mark, wave dividers; warm "tu" voice. Best fit with Instagram; risks
  looking generic if the gradient is overused.
- **C · Quadro de Partidas** (bold utilitarian deal board): Space Grotesk + JetBrains Mono; black,
  signal yellow (only behind black text), green for "below typical", red for "expired"; dense tables,
  tabular numbers, small black-and-white photos; terse factual copy. Fastest to read, furthest from
  the sketch.
- **Common rules:** all fonts are SIL Open Font License 1.1 (loaded from Google Fonts for the preview
  only; the chosen ones get self-hosted, which replaces D7). Palettes are defined once in Python and
  emitted as CSS tokens, so the contrast table on each page is computed from the shipped colours; every
  body-text pair passes WCAG AA (4.5:1) in light and dark, text on photos is measured on its scrim over a
  white pixel. Pages use real data only (DB opened read-only), mark expired promotions without a booking
  link and carry the disclosure. The mountain marks are provisional SVGs; the designer's logo is M6.

## D21: Database, archives, backups and run lock in Cloudflare R2 (2026-10-13, #4)
- **Why:** the pipeline moves to GitHub Actions (spec #1), which keeps nothing between runs. The
  SQLite file (≈1 MB after D18) is downloaded at the start of a run and uploaded at the end,
  which is simpler and cheaper than a hosted database and keeps plain SQL (D8).
- **Dependency: boto3** (runtime) + **moto** (tests). Rejected: httpx + hand-written SigV4. It
  would be ~150 lines of signing, XML listing/pagination and error mapping we'd own, and the
  contract tests would run against a fake S3 we wrote ourselves; moto's S3 is independent and
  honours the conditional headers the lock depends on. boto3 is imported only when the R2 keys
  are set. Client settings follow Cloudflare's boto3 guidance: region `auto`, checksums only
  when required.
- **Selection:** `Context.object_store` is `S3ObjectStore` when all four `R2_*` keys are in
  `.env`, else `LocalObjectStore(data/objects)`. No keys = exactly the previous behaviour.
- **Lock (`locks/run`, `{owner, expires_at}`):** acquire with `PUT If-None-Match: *` (one
  winner); an expired lock is taken over with `PUT If-Match: <etag read>` (one winner among
  racers); release only while the object still names us, with `DELETE If-Match` (plain DELETE
  where that is not implemented). TTL 60 min, well above a run; the Actions job timeout must
  stay below it. A held lock makes `run` exit 0 with a message and touch nothing (the next
  scheduled run will do the work).
- **Database objects:** `db/escapadinha.db` (SQLite backup API copy, `quick_check` before every
  upload and install) and `db/escapadinha.json` (`generation`, sha256, `pushed_at`, `pushed_by`,
  last run id), written in that order. A local `data/escapadinha.db.sync.json` holds the
  generation and file hash of the last pull/push: that is how `store push` knows the bucket moved
  on (refuse unless `--force`) and `store pull` knows there are unpushed local changes (refuse
  unless `--force`, which keeps a `.local-<time>` copy). Rejected: object ETags (not part of the
  `ObjectStore` interface; the local store has none) and a schema change (other tickets own it).
- **Run:** lock → pull → backup → steps → push → unlock. Push also happens when a step fails
  (collected data and its archives are already real). A run never blocks on a local conflict:
  local changes on the current generation are fast-forwarded, on an older one set aside as
  `.local-<time>`. `store push` takes the same lock, so it cannot interleave with a run.
- **Backups:** `backups/<Lisbon date>/escapadinha.db` = the database before that day's first run,
  so a bad run can be undone. Expiry is a bucket lifecycle rule (prefix `backups/`, 30 days),
  set by Miguel in the dashboard; the code never deletes backups. `store restore <date>` +
  `store push` puts one live.
- **Not synced yet** (local files the website build reads): `data/site_paths.json`,
  `data/site_links.json`, `assets/photos/`, `output/`. The Actions ticket must move or rebuild
  them before CI builds the site.
- **Set up 2026-10-13 with Miguel:** R2 subscription on the Free allowance (card on file, budget
  alert at 1 USD by email), bucket **`pontonomada`** (private, automatic location = Western Europe,
  Standard class), lifecycle rule `backups-30-dias` (prefix `backups/`, delete after 30 days),
  Account API token `pontonomada-pipeline` (Object Read & Write on that bucket only, no expiry).
  `store check` passed every line on the real bucket (both conditional-write lock checks), then
  `store push` (generation 1), `store upload-archives` (runs 1–16) and a real `run` (run #17:
  30 requests, 422 offers, 8 new; daily backup written; generation 2 pushed; lock free).

## D22: Design system, self-hosted fonts, provisional logo, restyled slides (2026-10-13, #12)
- **What:** direction A written down as `docs/design/design-system.md` (type, colour, spacing, radii,
  shadows, components, photo treatment, tone of voice) with machine-readable `docs/design/tokens.json`
  for Tailwind (M3). Values live in `renderer/tokens.py` (base palette imported from `CADERNO`); the JSON
  is generated from it and a test fails if it is stale or any text pair drops below WCAG AA.
- **States added:** `success` (below the typical low), `warning` (remote airport, warming up) and
  `expired`, each with a tint, in light and dark. Lowest ratio in the system: 5.43:1. State is never
  colour alone (always a word: "abaixo do habitual", "longe do centro", "Expirada").
- **D20's weakness (slow to scan for a price)** is answered by one price block used everywhere: route,
  price (largest element, ink, lining tabular figures), discount tag, dates and "encontrado a", always
  together and in that order. On slides it sits on a paper card, never on the photo.
- **Photos:** text on photos only on a warm-ink scrim (`#16140F`) with eased stops, ≥ 0.70 under any text
  (6.69:1 over a white pixel). Checked by rendering the cover and CTA over every cached photo.
- **Fonts (replaces D7):** Fraunces and Source Serif 4 (SIL OFL 1.1, no Reserved Font Name) from the
  google/fonts repository, subset to Latin and converted to variable WOFF2 (~600 KB for 4 files, roman +
  italic), committed in `assets/fonts/` with their `OFL-*.txt`. Fraunces is pinned to `SOFT 0`/`WONK 0`
  (the Google Fonts default cut). The slides inline them as data URIs, so rendering stays offline (D6).
  `.gitignore` still ignores `assets/fonts/*.ttf` so no large source TTFs get committed.
- **Logo:** `assets/logo-light.svg` / `logo-dark.svg`, a line mountain with a terracotta sun plus the
  wordmark in Fraunces Italic outlined to paths (renders without the font). Replaces `assets/logo.svg`
  (the website copies the light variant as `/logo.svg`). Provisional until the designer's logo (M6).
- **Slides:** cover = photo + top scrim + paper card with the price block; slide 2 = paper "ficha" with
  a captioned photo band, rows, found vs checked (Lisbon time); slide 3 = dark CTA, photo fading into
  ink, disclosure notice. Guides follow the same pattern (photo cover with card, paper tip pages, dark
  CTA). All existing rules are unchanged (disclosure, found_date vs fetched_at, arrival airport).
- **Reviewed by Miguel (2026-10-13):** "Gosto do design por enquanto": slides and provisional
  logo approved for now; the designer's logo is still M6.

## D23: Route discovery from the provider's data, curated long-haul list, dormancy (2026-10-13, #5)
- **Sources (all Travelpayouts, no scraping, D13):**
  - Static catalogue `data/routes.json` (public): airline routes with `transfers`. Rows with
    `transfers: 0` from LIS, OPO, FAO, FNC, PDL, TER; arrival airports → city codes via
    `data/airports.json`; names from `data/pt/cities.json` (`name`, Portuguese; `name_translations.en`
    when it's missing). `countries.json` has no region, so Europe/North Africa is a country-code set
    in `discovery.py`.
  - **The static catalogue is years out of date**: it still has Transaero (ceased 2015), Lisbon-Moscow
    and Lisbon-Kyiv, and only 52 routes from Porto. So two supplements with the token, as the spec
    asked for the first: `v1/city-directions` (popular directions, ~30 per origin; only those whose
    cheapest fare was nonstop count) and `v3/prices_for_dates` with an origin and no destination,
    `direct=true`, one call per departure month (nonstop fares found recently: 91 destinations from
    Porto). Only destinations are taken from them; their prices are never stored (the collector stores
    prices, per route). A failing supplement is reported and skipped; a failing catalogue aborts
    before anything changes.
  - Kind: Portugal → `domestic` (this includes the few mainland routes such as LIS-OPO), Europe and
    North Africa (MA DZ TN LY EG) → `europe`; anything else only if it's on the long-haul list for
    that origin. Same-city pairs are dropped. Existing routes keep their name, kind and rules;
    discovery only fills `destination_airports` and `city_en`.
  - `routes.city_names` fixes catalogue names (it mixes airport names, Brazilian spellings and errors:
    Hamburg is "Finkenwerder", Algiers "Argélia", Malta "Luqa"). Exclusions `MOW LED IEV MSQ`: airspace
    closed since 2022, still in the old catalogue.
- **Long-haul list (20, from LIS and OPO, rules from the kind: ≤ 1 stop each way, 7–21 nights):**
  Nova Iorque, Boston, Miami, Washington, Toronto, Montreal (TAP/Air Transat/Azores Airlines nonstops
  from Lisbon; NYC and Toronto from Porto too), Rio de Janeiro, São Paulo, Salvador, Recife, Fortaleza
  (TAP's Brazil network), Ilha do Sal and Boa Vista (Cabo Verde; nonstop, holiday islands), Cancún,
  Punta Cana (one stop via Madrid/Paris), Dubai (Emirates nonstop), Maldivas, Banguecoque (one stop via
  the Gulf), Tóquio (one stop; the spec's "Japão desde 564 €" example), Cidade do Cabo (one stop).
  Checked on 2026-10-13 against cached fares: every one has fares from Lisbon with ≤ 1 stop except
  Banguecoque and Maldivas (cache only had 2-stop fares that day; one-stop service exists via DXB/DOH).
  From Porto most need a stop in Lisbon and the cache is thin (no fares yet for 10 of the 20): those
  routes will go dormant and be re-probed monthly. Left out: Natal, Belo Horizonte, Porto Alegre,
  Brasília (thin demand), Luanda/Maputo/Bissau/São Tomé (diaspora and business travel more than deals),
  Chicago/San Francisco (no fares in the cache). Ponta Delgada's nonstops to Boston and Toronto are
  not listed: add `PDL` to those entries' `origins` if wanted.
- **Dormancy:** after every collection that didn't fail outright, an active route with no price seen
  for 30 days (newest `last_seen_at`, or `discovered_at` if never observed) becomes `dormant` and is
  not collected. A discovery that finds it again reactivates it, and the next collection is its probe:
  with prices it stays, without it sleeps again (one probe per month = 3 requests, instead of 30 days
  of requests). Curated long-haul routes count as found every time. `last_observed_at` now follows
  `last_seen_at`, not the first sighting: with dedup (D18) an offer that keeps coming back would
  otherwise look unobserved. Nothing is deleted; excluded routes are left alone.
- **Schedule:** `routes discover` on demand; `run` discovers when the last discovery (kept in a new
  `meta` key/value table) is 30+ days old. A discovery failure never stops the collection.
- **Photos:** every destination of an active route gets a Pixabay photo (query: `photos.queries`,
  else the English catalogue name, stored in `routes.city_en`), at most 40 per discovery/run (2 calls
  each against Pixabay's 100/min).
- **Schema v8:** `routes.city_en`, table `meta`. Upgrades tested from v5 and v7.
- **Real run, 2026-10-13 (copy of the real DB):** found LIS 113, OPO 107, FAO 67, FNC 50, PDL 17,
  TER 8 = 362 (2 excluded) → **360 active routes**: LIS 111 (91 + 20 long-haul), OPO 107 (87 + 20),
  FAO 67, FNC 50, PDL 17, TER 8; by kind 277 europe, 43 domestic, 40 long-haul; 155 destinations.
  Sources: 284 routes had a recent nonstop fare, 57 only the static catalogue, 19 only the curated list. One collection right
  after: 1080 requests in 5 min 40 s, no 429, prices for **230 of 360** routes (most of the rest are
  summer-only UK/German routes from Faro and Madeira, Azores inter-island routes and Porto's long-haul).
  So the spec's ~250–300 is where the active count should settle once the first 30-day window has
  put the routes without prices to sleep; the count before that is 360.
- **Budget:** one request per active route and month: 1080 per run now, ~800 once dormancy settles,
  latency-bound at ~190/min (client cap 550/min, API limit 600/min). **For GitHub Actions (#4 and
  later):** ~6 min × 12 runs/day ≈ 2200 min/month, above the 2000 free minutes of a private repo
  (public repos are unmetered). Options when moving: concurrent requests under the same cap,
  fewer months for dormant-prone routes, or a public repo.

- **Label (Miguel, 2026-10-13):** the `domestic` kind is shown as **"Portugal"** (islands, inter-island
  and mainland routes such as Lisboa → Porto), replacing "Ilhas". Merged into the live pipeline the
  same day: the scheduled run discovers ~360 routes and collects ~1080 requests per run.
- **Photo search fix (2026-10-13, after the first real discovery):** the first automatic picks
  were often wrong (Brussels → sprouts, Bristol → Maine, Montreal → a brick wall, Cape Town → a
  bird). The search now tries Pixabay categories travel → places → buildings → any and keeps
  photos tagged with the city's English name, falling back to the travel results; overrides in
  `photos.queries` for the remaining bad ones; `max_per_run` 20 (up to 5 calls per destination).
  Pixabay's tags are keyword-stuffed and some cities have few photos (Algiers), so a deal's photo
  is still checked by Miguel on the slides before posting (`photos fetch --dest X --force --pick N`).

## D24: Two publication tiers, partner links per low price, traceability test (2026-10-13, #6)
- **Why:** at ~360 routes (D23) one 30 % threshold gives either an empty site or a flooded review
  queue. The spec (#1, stories 17–22) splits a run's output in two, both measured against the
  same typical low (D3, unchanged).
- **Low prices** (`detector.low_prices`): fresh offers within the route's rules at least
  `low_threshold` (0.15) below a **mature** typical low (≥ `min_baseline_days`; since D40, 7 daily
  lows from days with two departure dates, and promotion candidates need 10 spanning 9), one per trip
  dates (the cheapest), biggest discount first. No price-cap path: without a typical low there is
  nothing to be "low" against, and they go out without review. Offers that already are deals still
  count (a low price is not a post).
- **Promotion candidates** (`detector.detect_route`, unchanged rules plus one): ≥ `threshold`
  (0.30) **and** ≥ `min_saving_eur` (15 €) below the typical low; one per route per run, 7-day
  dedupe, never an offer that already is a deal. The euro floor keeps cheap routes out of the
  queue (40 € typical low: 26 € is −35 % but 14 €). The price-cap path is unchanged and has no
  euro floor (there is no typical low to save against). `low_threshold ≤ threshold` is enforced.
- **One call, two outputs:** `detector.detect` returns `Detection(low_prices, candidates)` from one
  set of month baselines; `taken` (deal observation ids) only filters candidates. `run_detect`
  creates deals from candidates only and reports the low-price count per route.
- **No low-price table:** low prices are a pure function of the latest completed run
  (`observations_seen_since`, D18) and the stored history, so the site recomputes them at build
  time (`pipeline.route_low_prices`). The JSON export for the Astro site is #10.
- **Route pages** list the latest run's low prices (at most `site.low_prices_per_route` = 5,
  biggest discounts, shown by departure date) with price, −% vs. habitual, dates, airline, arrival
  airport, "encontrado a" (`found_date`) and "visto por nós a" (first `fetched_at`, Lisbon time;
  stable across runs, unlike `last_seen_at`, so an unchanged list doesn't force a deploy), and the
  affiliate disclosure next to the buttons. A live promotion's own offer is not repeated. Home and
  promotion pages are unchanged.
- **Partner links, volume:** the price must come from the same place as the link (D13), so each low
  price links its own offer (its `deep_link`, moved to aviasales.pt), converted by
  `PartnerLinksClient` for the website Project (`sub_id=site-low-<observation id>`); never a
  hand-built `marker=` URL. Estimate: 230 routes with prices × ≤ 5 = ≤ 1150 links when the
  baselines mature, turning over within ~3 days (freshness window), so tens of new ones per
  2-hourly run. Rejected: one link per route (a dateless search URL wouldn't show the price we
  print) and a new link per low price on every build (~115 requests in one burst, above the API's
  100 requests/min, and ~1150 throwaway short links every 2 hours). Chosen: create once per (observation, Project) and **store it in the
  database** (`partner_links`, schema v9), because the database is synced to R2 and a CI runner
  (#7) keeps no files (D21: `data/site_links.json` isn't synced yet). Each build converts at most
  `site.max_new_links_per_build` (300 = 30 requests, ≤ 900 enforced so one build stays under the
  per-minute limit), biggest discounts first; the rest and failures wait for the next build and are
  shown meanwhile without a button (on the Astro site with the note "Ligação de reserva
  disponível em breve.", `cta.NO_LINK_NOTE`, next to the found-on date). Since D27 the cap is one budget per collection run, shared by
  the site data export and the site build (meta `site.link_budget`, see D27). Rows older than 30 days are pruned (their offers left the
  freshness window long before). On a copy of the real database (2026-10-13, baselines still
  warming up after discovery): 7 low prices on 360 route pages, 0 promotion candidates.
- **Traceability test (D2 enforced, story 22):** price elements carry `data-obs` / `data-deal` /
  `data-route`. `tests/test_traceability.py` (normal run, no browser) builds a database with live,
  expired and new promotions, low prices (including a decimal one and a 14 € small-fare low) and an
  even-count typical low (100,50 €), renders the site and every deal and guide caption, and fails on
  any price string that is not a referenced observation's price, a referenced deal's stored
  `baseline_median` or recheck price (only if a stored observation of that trip has it), or a typical
  low recomputed from the referenced route's observations. It also proves the checker catches a
  fabricated price and a real price the page doesn't reference. Slides (PNG) aren't checked; they
  render the same `DealView` as the caption.
- **Schema v9:** table `partner_links (observation_id, project_id, partner_url, error, created_at)`.
  Upgrades tested from v5 and v7.
- **Actions budget, Miguel's choice a) (2026-10-13):** collection runs `collector.workers` (8)
  requests at a time under the same thread-safe 550/min limiter; responses are still stored and
  archived in request order on one thread. ~1080 requests then take ~2 min (limit-bound) instead
  of ~6, so 12 runs/day fit the 2000 free Actions minutes of a private repo (#7).

## D25: GitHub Actions pipeline, fast and full path, nothing kept on the runner (2026-10-13, #7)
- **Workflow** `.github/workflows/pipeline.yml`: cron `17 */2 * * *` (UTC; :17 avoids the
  top-of-hour queue), `workflow_dispatch` (input `full`) and `repository_dispatch` (types
  `review-decision`, `full-run`; both force the full path, for the review Function later).
  `concurrency: pipeline` with `cancel-in-progress: false` (a queued run waits; the R2 lock is
  the second guard, against the PC). `timeout-minutes: 45` < the lock's 60 (D21). Secrets are
  Actions secrets exposed as environment variables, which `config.Secrets` reads without a
  `.env`; nothing echoes them (a test checks the file). uv via setup-uv with its cache; Node 22
  for `npx wrangler` (D15). Supersedes D9 once the PC task is unregistered.
- **Fast or full path, decided in Python** (`run_path.py`, testable, not YAML). After detect,
  `decide` compares a fingerprint with the one stored in `meta` (`run.full_path_fingerprint`) at
  the end of the last successful full path. Components, each hashed: promotions (every deal's
  id, status, has-link), the low prices the route pages list (same selection as the site:
  `pipeline.shown_low_prices`), routes (key, status, pt name), the Lisbon date, and the code
  (package files, config.yaml, content/; line endings normalised so the PC and the runner
  agree). Any change, a missing fingerprint or `--full` → full path (render new deals → site
  build → deploy when the content hash changed); the log prints `Path: fast|full (reason)`. A
  failed full path stores nothing, so the next run retries it. Review decisions made elsewhere
  (#8) change deal statuses and so trigger it without #7 knowing about events. Rejected:
  "new observations this run" (true almost every run), and comparing the built site's content
  hash (needs the build, i.e. the cost we are avoiding). The date component means one full path
  a day even when nothing else changed: route pages show typical lows, which move daily, and
  are otherwise left out of the fingerprint on purpose (they would make every run full).
- **Run status:** `run` prints `Run <status> in <duration>` and, when `GITHUB_STEP_SUMMARY` is
  set, writes status, duration, collection counts and the path decision to the run's summary.
  A failed request is listed and skipped (collector, unchanged, now tested through `run`); only
  a collection where every request failed exits 1. The database is pushed either way (D21).
  Route upkeep before the collection (discovery when due, else missing photos) never fails the
  run: API errors and object-store errors (`s3.STORE_ERRORS`, e.g. an R2 hiccup while mirroring
  a new photo) are printed and the collection goes on; the photo is fetched again next run.
- **Chromium only when needed:** the workflow sets `ESCAPADINHA_INSTALL_BROWSER=1`;
  `renderer.ensure_browser` runs `playwright install --with-deps chromium` the first time a
  `SlideRenderer` opens, i.e. only when there is a deal or guide to render. The download is
  cached (`~/.cache/ms-playwright`, keyed on `uv.lock`); the system libraries come from apt
  each time it runs. The fast path never touches either.
- **What a fresh runner lacks (D21's list), simplest correct home for each:**
  - `data/site_paths.json` (redirect history; losing it would drop 301s) → database, `meta`
    `site.paths`. `data/site_links.json` (website partner links; losing it would create
    duplicates) → `meta` `site.links`. `data/site_deploy.json` (last deployed content hash,
    not in D21's list; losing it would redeploy every full path) → `meta` `site.deployed`.
    They are small JSON, belong with the database's state, and are then backed up and
    restored with it. The old files are still read and merged in (paths: union; links: entries
    the database lacks; deploy: only when the database has none), so the PC's history reaches
    the database on its next build without a manual step; the files are no longer written.
  - `assets/photos/` (Pixabay cache, ~155 JPEGs) and the rendered folders under `output/` that
    the site and the review page read → the object store under `photos/` and `output/`, same
    relative paths, through `storage.mirror.Mirror` (`ctx.object_store`, so R2 or nothing:
    without R2 keys it only looks at the local folder). Uploaded when made (photo fetched, deal
    or guide rendered), downloaded on first use (`pipeline.deal_folder` resolves a stored
    `output_path` written on any OS by its last two parts; `guide_folder` takes the latest
    stored date; `_photo`). Only the files a step reads are fetched, each at most once per
    machine (`deal_folder(ctx, deal, files=pipeline.SLIDES)`: the site build gets the slide
    PNGs, never `caption.txt`/`meta.json`; a local copy is never fetched again), and the site
    data export only lists slide names (`deal_slide_names`, one LIST per public deal, no
    download); a test counts the GETs of a runner's export + build. `mirror_local_files` (run
    on every full path) uploads what the PC
    made before D25 and the bucket lacks: one LIST per prefix, nothing on a runner. Rejected:
    re-rendering slides on the runner (they must stay what Miguel reviewed and posted) and
    photos as database blobs (~50 MB in a file pulled every 2 hours).
  - A test builds the site on the PC, pushes, pulls into an empty checkout and builds again:
    the two sites have the same content hash (redirects, cached links, slides, guide images),
    no partner link is created twice and the deploy is skipped as unchanged.
- **Not synced, on purpose:** `logs/`, `site/` (rebuilt), the `EXPIRADO.txt` note (written only
  where a rendered folder exists locally; the review snapshot of #8 covers the runner case).
- **PC fallback:** the Windows task keeps running until a clean week on Actions; both take the
  R2 lock, so they never overlap. Retire it with `scripts\register-task.ps1 -Unregister`
  (= `Unregister-ScheduledTask -TaskName "Escapadinha collect" -Confirm:$false`).
- **Miguel's steps:** add the nine Actions secrets; run the workflow once by hand
  (`gh workflow run pipeline.yml -f full=true`) and check its summary and *Usage* (fast path
  target ≤ 2 min); after a clean week, unregister the PC task.
- **Note (2026-10-15, D41):** the cron above turned out best effort (9 scheduled runs came
  4.4–6.8 h apart); the 2-hourly runs had come from the PC task, retired that day. `pipeline.yml`
  no longer has a `schedule`: a Cloudflare Worker dispatches it every 2 h, and a separate
  `pipeline-fallback.yml` (GitHub's cron, every 6 h) dispatches it only when no run started for
  3 h. The minutes budget above (~720/month) assumed ~2 billed minutes a run; jobs bill whole
  minutes and a run bills ~3.2, see D41.

## D26: Review decisions as events, applied by the pipeline; review snapshot (2026-10-13, #8)
- **Why:** with the database in R2 (D21) a decision written into a local copy is lost or collides
  with the next run's push, and the review Function (#9) can't open SQLite at all. Decisions
  therefore become an append-only log in the object store, and only the pipeline, holding the
  run lock, turns them into statuses (story 25).
- **Event** (`contract/review/v1/event.schema.json`): one JSON object per decision at
  `review/events/pending/<YYYYMMDDTHHMMSSZ>-<id>.json` with `version` 1, `id` (UUID v4), `type`
  (`approve` | `reject` | `published`), `deal_id`, `created_at` (UTC, `Z`), `actor`
  (`cli:<user>@<host>`, `review-page:<user>@<host>`, or the Access e-mail from the Function),
  `note`, `post_url` (published only) and `live_check` (`{valid, price_eur, reason, checked_at}`,
  required and valid on approve, null otherwise). Every key is always present. `created_at`
  becomes `reviewed_at` / `published_at`. Events are never edited: a new decision is a new event.
- **Applier** (`pipeline.apply_review_events` → `review_events.apply_pending`), first step of
  every `run`: pending events oldest first; each is re-checked with `review.check_decision`
  against the deal's status *now* (same rules as before writing: transition table, affiliate link
  for approve, `https?://` post URL) and approve also needs `live_check.valid`. The outcome
  (`applied` | `refused` with the pt-PT reason) and the status change are written in **one
  transaction** together with meta `review_event:<id>`. Unparseable objects are `malformed`. Every
  event ends in `review/events/archive/<YYYY-MM of creation>/<same name>` as
  `{event, outcome, reason, settled_at, status_before, status_after, ...}`. Nothing in here raises
  for a bad event or a store error during archiving.
- **Idempotency:** the database is the only judge of "already applied": an id with a meta
  outcome is never applied again, whatever the store holds (a re-delivered copy, a pending object
  whose delete failed after the archive put). Archive put comes before pending delete, and the
  archive key is a function of the pending name, so retrying writes the same object. **With R2 the
  database is only durable after the run pushes it**, so an event applied by run N stays pending;
  run N+1, starting from the pushed database, finds the outcome and only archives it. If run N
  died before pushing, run N+1 starts from the older database and simply applies it again.
  Without R2 the database is durable on commit and events are archived at once.
- **Where the live check happens:** in the writer, right before an approve event is written (CLI
  and local page: `pipeline.price_now`; Function: its own request with the query the snapshot
  gives it). It is a gate only: it stores no observations and changes no status, because the
  Function has no database and both paths must behave the same. A moved price refuses the
  approval with the reason and writes nothing; the next collection's recheck (every 2 h, same
  rule) expires the deal. The applier doesn't call the provider: it re-checks the status, so a
  deal that expired between the check and the run is refused, and approved deals keep being
  rechecked by every run, so "never publish expired" holds. `deal check` (and the page's
  *Verificar preço agora*) without R2 keys keeps storing a `live_check` run and expiring on a
  moved price (a recheck, pipeline-owned, on the only database). With R2 keys it is report-only
  (`price_now`: no run stored, no status change): its write would land on a local copy that the
  next pull sets aside, so the run's recheck (same rule, every 2 h) expires the deal instead.
  This was the last status write outside the applier and the run.
- **Approvals expire after 24 h (Miguel, 2026-10-13):** the applier refuses an `approve` event
  whose `live_check.checked_at` (else `created_at`) is older than `review.approve_max_age_hours`
  (config, default 24) at apply time, reason "Aprovação com mais de 24 h: verifica o preço outra
  vez."; the reviewer approves again with a fresh check. Normally a run applies an event within
  2 h (D25); this bounds the stale-approval case (runs failing or paused, an event written from
  an old snapshot). `reject` and `published` have no age limit. The limit is passed into
  `review_events.apply_pending` (`approve_max_age`), never read from a global, and the snapshot
  carries it (`review_rules.approve_max_age_hours`) so the Function can warn before then.
- **CLI and local page:** `deal approve/reject/published` and the page's buttons pre-check the
  same rules (and refuse while the deal has a pending decision), write the event and print the
  pending list. Without R2 keys nothing else owns the database, so they apply pending events at
  once (same experience as v1). With R2 keys they leave the event for the next run (or the
  Function's dispatch) and say so; the local database copy is not touched. They pre-check on
  that local copy, so they refuse (ReviewError) while `sync` shows the bucket's generation newer
  than the one the copy came from (or the copy was never synced): "corre `escapadinha store pull`
  primeiro" (`pipeline.ensure_current_copy`, one GET of the metadata). A deal missing from the
  copy is a `review.UnknownDeal` ("O deal N não existe nesta base de dados.", 404 on the page),
  never a bare `KeyError`.
- **Contract:** only `review_events` writes approved/rejected/published (`db.settle_review_event`);
  `db.record_review` is test setup only, and a test fails if any other module calls either.
  Render (new → rendered) and rechecks (→ expired) stay with the pipeline.
- **Snapshot** (`contract/review/v1/snapshot.schema.json`), `review/snapshot.json`, last step of
  every run (fast or full): `queue` (new/rendered), `approved`, `published` and `closed` (latest 20
  each), every deal with price (number and pt-PT text), dates, nights, airline, arrival airport,
  discount, typical low, found/fetched/detected times, affiliate link, caption, `whatsapp_text`
  (null until generated; filled since D32), `page_url`, `slides` and `live_check` (last recheck, expired reason, the
  exact provider `query` and the route `rules` + freshness window, so the Function's check is the
  pipeline's rule); plus `pending_events` (not yet in this database) and `recent_outcomes`.
- **Slides:** "slide URLs on the public site" only exist for deals the site shows
  (`<base_url>/img/promos/<id>/slide_NN.webp`, approved/published/expired-after-approval). A queue
  item is not public, so every deal still open for review also gets WebP copies in the store at
  `review/slides/<id>/slide_NN.webp` (uploaded once, deleted when the deal leaves review); the
  Function serves those behind Access (WebP, lighter on a phone than the PNGs under `output/`, D25).
  On a runner, slide names come from the `output/` listing and a deal folder is only downloaded to
  make missing copies. Rejected: publishing queue slides on the public site.
- **Run order (with D25):** `apply_review_events` → collect … → fast or full path →
  `export_review_snapshot`, the snapshot on both paths and also when a later step fails (a
  collection where every request failed exits 1 after exporting it, so decisions the applier
  just settled are visible; a snapshot error then never hides the run's own error). A status the applier changes is part of
  D25's fingerprint, so an applied approval takes the full path without the applier knowing.
- **No schema change:** outcomes live in `meta` (one row per decision, a few a day).
- **Shared with the site (D27):** "public" (`website.is_public`), page slugs (`promo_slug`) and
  the image folder (`promo_image_dir`) are the site's own helpers, so the snapshot's `page_url` and
  slide URLs are the paths `site build` and the site data export write.

## D27: Website data contract v1: JSON Schema, export, committed fixtures (2026-10-13, #10)
- **What:** the Astro site (M3) is built from JSON only (spec #1, "Website"). Schemas (draft
  2020-12) in `contract/site/v1/`: `meta`, `labels`, `origins`, `routes`, `destinations`,
  `promotions`, `low-prices` (one file per origin) plus shared `defs` (`eur`, `offer`, `rules`,
  dates, ...). `site_data.export_site_data` writes them (`escapadinha export site-data`, default
  `site.data_dir` = `output/site-data/v1`, `web/src/data` once the web package exists); `run`
  calls it in the full path (D25) right before `site build`, on the local disk (not R2). The
  full-path fingerprint (`run_path`) covers what the Jinja site shows plus the day, so the
  export's extra rows (every low price, not only the 5 per route page) refresh at least daily;
  once the Astro site is the live one (#13) the fingerprint should cover the export itself
  (e.g. a hash of its files): done at the cutover, D35. Tests validate the export with
  `jsonschema` against the committed schemas. **Versioning:** the directory is the major version;
  additive changes (new optional data, new files) stay in v1, anything that breaks a consumer is v2.
- **Same rules as the Jinja site, not a second implementation:** routes from `routes.all_routes`,
  typical lows from `detector.month_baselines`, low prices from `detector.low_prices` over the
  latest run, public deals from `website.public_deal_rows` (shared with `SiteBuilder`, as are
  `is_public`, `route_slug`, `promo_slug`, `promo_image_dir` and `deal_image_paths`; the review
  snapshot of D26 uses the same ones), so page paths and image URLs are the ones the current site
  serves (a test builds both and checks the files exist). The Jinja site is unchanged. Slide
  names come from `pipeline.deal_slide_names` (the local folder, else the `output/` listing of
  D25, nothing downloaded), so a runner without `output/` exports the same image paths as the
  PC (tested).
- **Promotions: live and recently expired** (spec #10): every live promotion, and expired ones
  for `site.expired_promotions_days` (30) after they expired (their last check, the recheck that
  expired them; else detection), so the file doesn't grow forever. Route counts and
  `meta.counts` follow the same window. The Jinja site's expired pages are unchanged (they stay,
  `noindex`, so shared links never break); the Astro site decides what an old link shows (#13).
- **Raw values, few display strings:** ISO dates, UTC timestamps (`Z`), euros as numbers, codes.
  pt-PT number/date formatting moves to the site; what it cannot derive comes from `i18n_pt.py`
  in `labels.json` (airline and airport names, remote airports, kind and status labels, month and
  weekday names, both disclosures). `found_date` and `fetched_at` stay separate fields (D10); the
  arrival airport is always present (D11).
- **Plain average:** `routes[].months[].average` = mean of the same daily lows as the typical low
  (`Baseline.mean`), context only (story 19). Typical low and average are `null` while a month has
  fewer than `min_baseline_days` days (counted as D40 says), so the site says "ainda sem dados"
  instead of a number.
  Route `cheapest` = cheapest offer within the rules in the latest run, found within the freshness
  window (origin pages' "a partir de"). A route-page price calendar was left out of v1 (see open
  questions); it can be added as an optional field or file.
- **Traceability (D2) on the JSON:** every price is an `eur` field next to what it traces to:
  an offer's `obs`, a month's route key (recomputed by the test from stored observations), a
  promotion's deal (`typical_low` = `deals.baseline_median`; the expiry's recheck price comes with
  the id of the stored observation of that trip that has it, or is null). `test_site_data.py`
  checks every price that way, runs the page checker on expiry reasons, and walks the schemas:
  a new `eur`/`offer` field fails until the checker knows how to trace it. The web package will
  render `data-obs` / `data-route` / `data-deal` from these ids.
- **Links:** only from the partner links API. The export calls `pipeline.low_price_links` (for
  every exported low price, not just the 5 per route page) and `pipeline.website_links`, which
  create missing links once and store them; `site build` right after finds them stored.
  **One link budget per collection run** (D24's `site.max_new_links_per_build`): the export
  spends first (biggest discounts first), the build gets what is left (`pipeline.link_budget`;
  meta `site.link_budget` = `{run, used}`, reset when a new collection run completes), so a run
  sends at most 90 requests even at the 900 maximum, under the API's 100/min. Failed requests
  count against it and are retried next run. `--no-new-links` (and the fixtures) only read
  stored links (`create=False`).
- **Per-origin low-price files (size budget):** rows are arrays in a fixed column order
  (`obs, dest, price, dep, ret, found, fetched, airline, stops, airport, typical, link`), one row
  per line, sorted by departure, return, destination, price, id; sorted keys, no other whitespace:
  deterministic, stable diffs, gzip-friendly. ~135 bytes per row measured; the test enforces ≤ 160
  on average and the cap `site.max_low_prices_per_origin` (1500, biggest discounts kept,
  `truncated` says how many were cut), i.e. at most ~240 KB raw per origin, about 4× smaller
  gzipped. Every origin with routes gets a file (possibly empty), loaded lazily by the explorer.
  A live promotion's own offer can also be a low-price row (the explorer can dedupe by `obs`).
- **Fixtures** (`contract/site/v1/fixtures/`, committed, `escapadinha export fixtures --db
  data/escapadinha.db`): the real database is opened with `mode=ro` and copied into memory
  (migrated there, never in the file); the windows are those of the latest run (`now` = its
  finish time), so regenerating the same database gives the same files. ~10 routes: the three
  busiest origins' best routes (promotions, low prices, prices), plus a long-haul, a domestic, a
  dormant route and one without a typical low when the data has them. Anonymous: booking links
  become `https://example.com/parceiro/<sub_id>` (every live promotion and low price gets one, to
  show the tracked-link state), photographers' names and profile URLs a placeholder; no review
  notes, post URLs, deep links or secrets are exported at all. **Fixture-only statuses:** the
  real data had no approved deal yet (3 deals, all expired before review), so on the in-memory
  copy the newest deal is marked live and an expired one as approved before it expired; prices
  stay those deals' real observations. `meta.fixture: true` marks the set: never deploy it.
  Generated 2026-10-13 from run 18: 10 routes (LIS, OPO, FAO), 8 destinations, 1 live + 1 expired
  promotion, 6 low prices, ~19 KB in all.
- **Not in v1 (questions for #13–#15):** destination photos and promotion images are paths, not
  files: the web package must copy `assets/photos/` and the converted slides (today written by
  `site build` into `site/img/`) or the export must start writing them; a per-route calendar of
  cheapest prices per departure date (#14); destination "best months" are derivable from
  `routes.json`; the explorer only sees low prices (none until baselines mature, D24).

## D28: Astro site scaffold on the data contract (2026-10-13, #13)
- **What:** a separate npm package in `web/` (own `package.json` + committed lockfile, exact
  versions, Node 22 in CI) builds the M3 site from the contract JSON only (D27): home page and
  promotion pages, live and expired. The Jinja site stays the live one until the cutover (#23, D35);
  `config.yaml` `site.data_dir` is unchanged until then. `web/functions/` is reserved for the
  review Function (#9).
- **Astro 7.3.5, static output** (`trailingSlash: always`, directory format, so paths are the
  current site's `/promos/<id>-<origem>-<destino>/`; CSS inlined into each page). 7.x was the
  current major (7.3.8 latest on 2026-10-13); 7.3.5 was picked as the newest release older than
  two weeks. Astro telemetry is disabled in CI (`ASTRO_TELEMETRY_DISABLED`).
- **Tailwind 4.3.3** via `@tailwindcss/vite`, CSS-first. The design tokens are not copied by hand:
  `web/scripts/tokens.mjs` generates `src/styles/tokens.css` from `docs/design/tokens.json`: an
  `@theme` that resets Tailwind's colour, font, text-size, radius and shadow namespaces
  (`--color-*: initial`, …) so no framework default leaks through, then maps every token
  (`--color-accent: var(--pn-accent)`, `--text-price-xl` with its line height, tracking and
  weight, `--spacing-lg`, `--radius-sm`, `--shadow-focus`), plus the light/dark `--pn-*`
  palettes (`prefers-color-scheme` and `data-theme`), plus the dark palette under fixed
  `--pn-dark-*` names for surfaces that stay dark in both schemes (the `.photo-placeholder`
  gradient behind a slide or thumbnail, dark `rule` to `photo.scrim`). The same script writes
  `src/lib/tokens.ts` (`TOKENS`, the JSON as a dependency-free module) for code that can't use CSS
  variables: theme-color metas, the OG image, the logo's recolouring, the review page (D29). A
  vitest test fails while either file is stale; `tests/test_web_tokens.py` compares both value by
  value with `tokens.json`, so a change to `renderer/tokens.py` fails `uv run pytest` until
  `npm run tokens` is run. `web/test/colours.test.ts` fails on any raw hex / `rgb()` / `hsl()`
  colour in `web/src/` (templates, `global.css`, modules) outside those two generated files.
- **Fonts through Astro's Fonts API** (local provider, files from `assets/fonts/`): family and
  fallback stacks come from `tokens.json` in `astro.config.ts`; Astro adds metric-matched
  fallbacks (`size-adjust`), so swapping in the web font barely moves the page (CLS 0.13 → 0.015
  on the expired page). That match is against Georgia / Iowan, which Linux and Android don't have:
  on the PR runner the swap moved whole sections (CLS 0.19 on a destination hub, 0.26 on a ponte
  page). Since #14 the fonts use `font-display: optional`: the browser uses the web font only if it
  is there before first paint (from cache after the first page), otherwise the fallback for that
  page, so a font never moves the layout on any system (2026-10-14). No font preload (amended by D66: the two roman files are preloaded) and no italic on first paint: Lighthouse's simulated
  throttling counts fonts fetched before the first paint against it (FCP 3.0 s → 2.4 s), and the
  slides keep the italic voice. The logo is `assets/logo-light.svg` inlined with its ink and sun
  recoloured to `currentColor` / accent, so one file works on paper and in dark mode.
- **Input seam:** `SITE_DATA_DIR` (relative to `web/`, default `web/src/data`, git-ignored: the
  future export target) names the contract directory; `npm run build:fixtures` / tests / Lighthouse
  point it at `contract/site/v1/fixtures`. A Vite virtual module (`virtual:site-data`) loads
  every file named in `meta.json` and validates it with **ajv 8.20.0** (draft 2020-12, the
  committed schemas, `allErrors`) before any page renders; a mismatch or a missing directory
  stops the build with the file and field. A fixture build marks `<html data-fixture="true">` so
  the cutover's deploy step can refuse it. **Two builds, on purpose:** `npm run build:fixtures` is
  the build on a fresh checkout and in CI (and what `npm test` builds); plain `npm run build` is
  the build from real data and fails while `web/src/data` is empty (no `meta.json`), telling you
  to run `escapadinha export site-data --out web/src/data` (or to use the fixture build). The
  guard stays: a build that silently fell back to the fixtures could be deployed as the site.
  So #13's acceptance "`npm test` and `npm run build` green" reads as `npm test` and
  `npm run build:fixtures` green on a checkout, and `npm run build` green after an export.
- **Shared modules for #14+:** `src/lib/format.ts` (pt-PT: "49,50 €" with a no-break space,
  "sex, 6 nov", "6 a 9 de novembro", "12/10/2026 às 22:17" in Europe/Lisbon via `Intl` time zone
  data, month/weekday words equal to `labels.json`, tested; prices and discounts also come in
  parts, `eurParts` / `discountParts`, so a component styles the raised "€" or drops the minus
  sign without parsing a formatted string; every pt-PT string the review Function builds comes
  from here too), `src/lib/promotion.ts` (the
  promotion view, like `presentation.DealView`: remote arrival airport in the headline; it
  carries the traveller's found date and our `checked_at` ("verificado a": last recheck, else
  first fetch), the two times the page shows, and no field nobody renders),
  `src/lib/cta.ts` + `BookingCta.astro` (a button only when the price is live and the contract
  has a link, `rel="sponsored nofollow noopener"`, `labels.disclosure.site` next to it, never a
  hand-built link). The site uses the contract's **site** disclosure next to buttons (its
  documented place); `disclosure.post` stays for captions and CTA slides, which the promotion
  page shows as images.
- **Traceability (D2) in vitest:** `web/test/traceability.test.ts` walks every built page (text
  and attribute values, prices split over elements included) and requires each price to sit in or
  under the nearest `data-obs` / `data-deal` / `data-route` element whose contract amounts include
  it (observation price; deal offer, typical low, recheck price; route month typical low or
  average, cheapest). Element-level, stricter than the page-level Python checker. Pages with a
  price in `<title>`/descriptions put `data-deal` on `<head>`.
- **Expired promotions:** page kept at its URL, `<meta name="robots" content="noindex">`, no
  booking button, the recheck's reason in an expired notice that carries the recheck price's
  `data-obs`, the old price struck through. The home page lists them under "Expiradas
  recentemente" without links to the partner.
- **OG images:** a promotion page uses its rendered `images.og` (the pipeline's `og.jpg`); other
  pages a branded default `og-default.png` (1200×630) rendered at build time with sharp from the
  logo's outlined paths on paper, so no font is needed and the M6 logo swap updates it.
  Promotion slides and thumbnails are contract paths only; the cutover must bring the real files
  (D27 open question). So that Lighthouse measures pages with their images, a **fixture build
  only** (`meta.fixture`) draws stand-ins at those paths (`src/lib/fixture-images.ts`, two
  endpoints under `src/pages/img/promos/[id]/`: the `.photo-placeholder` gradient at the slide,
  thumbnail and OG sizes, generated with sharp, so no binary is committed); a build from real data
  gets no such route. The link test now checks `/img/promos/` too.
- **Lighthouse CI:** `.github/workflows/web.yml` on pull requests touching `web/`, `contract/`,
  the tokens, fonts or logo: `npm ci`, `npm run typecheck`, `npm test`, fixture build, then `@lhci/cli@0.15.1`
  (run with `npx`, not a dependency: its old transitive dependencies carry audit warnings)
  against the static build: mobile form factor, simulated throttling, 3 runs (median), on the
  home page, the live and the expired promotion; performance, accessibility and SEO must be
  ≥ 0.9. `is-crawlable` is skipped because the expired page is `noindex` on purpose (vitest
  asserts robots per page type instead). Reports go to an artifact, never to public storage.
  Local run 2026-10-13: 0.94 / 1 / 1 on all three pages (best practices 0.96: the missing images).
  Local runs 2026-10-14 with the fixture stand-in images: median 0.94 / 1 / 1, best practices 1 on
  all three. **Known flake, not fixed:** about one run in five on the live promotion page reports
  CLS 0.46 (performance 0.73–0.78), all of it on the slide strip, which sits below the fold on a
  phone. It happens with and without the images and with `snap-proximity` too, and a
  PerformanceObserver in a 412 px frame never sees it, so it looks like Lighthouse's emulation
  laying the page out at desktop width first (where the strip is the first column) rather than a
  visitor's shift. A 3-run median fails only if two runs flake (~10 %); re-run the job, and look
  again with real slides at the cutover (#23).
- **pt-PT lint:** `web/test/pt-lint.test.ts` scans `src/**/*.astro` and `src/**/*.ts` (comments
  skipped) for an explicit list of Brazilian words and spellings ("você", "celular", "equipe",
  "registro", "ônibus", …) and English UI leftovers ("Book now", "Buy", "Search", …, matched
  case-sensitively so code identifiers don't trip it), and checks `lang="pt-PT"` on every page.
- **Not yet (later tickets):** route, origin and destination pages, explorer, sitemap, JSON-LD,
  analytics beacon, `_redirects`/`_headers`, About/Privacy pages (the footer links none of them
  yet), deploy and the `run` integration (#14–#16, #23).

## D29: Review queue on Pages Functions behind Access (2026-10-14, #9)
- **What:** the review queue Miguel uses on his phone is a Cloudflare Pages Function in the web
  package (`web/functions/`, TypeScript) deployed with the site to the Pages project
  `ondestaanocas`, at **https://pontonomada.pt/review**. It reads the snapshot (D26), serves the
  queue slides, runs the live check, writes review events and fires one `repository_dispatch`
  per decision. It is a writer of pending events only: statuses still change only in the
  pipeline's applier (D26).
- **Routes**, all under `/review` so the one Access application covers them:
  `GET /review` (server-rendered page), `GET /review/slides/<id>/slide_NN.webp` (streams the WebP
  copy from `STORE`; only that key pattern), `POST /review/check` `{deal_id}` (live check, writes
  nothing), `POST /review/decision` `{type, deal_id, note?, post_url?}`. Two route files
  (`review/index.ts`, `review/[[path]].ts`) call the same `serve`; library code lives in
  `functions/_lib/review/` and exports no `onRequest*`, so it is never a route (a test checks).
  Decisions are JSON POSTs with a same-origin check (`Origin` must match; a cross-site form can't
  send `application/json`), the Access cookie being the only credential.
- **JWT verification in the Function, not just Access in front:** Access protects
  `pontonomada.pt/review`, but the production `ondestaanocas.pages.dev` host is only redirected by
  a Bulk Redirect, not protected, so a request could reach the Function without passing Access and
  with a forged `Cf-Access-Jwt-Assertion`. Every request therefore verifies the token: RS256 only
  (no `alg: none`, no HS256), signature against `https://<ACCESS_TEAM_DOMAIN>/cdn-cgi/access/certs`
  (keys cached per isolate for an hour; an unknown `kid` refetches at most once a minute, so
  forged kids can't hammer the endpoint), `aud` containing `ACCESS_AUD`, `iss` =
  `https://<ACCESS_TEAM_DOMAIN>`, `exp` in the future, `nbf` (60 s skew), and an `email` claim,
  which becomes the event's `actor`. Missing settings fail closed. Refusals are 403 in pt-PT.
  WebCrypto only; the clock, fetch, UUIDs and the key cache are injected, so vitest signs tokens
  with a generated RSA key.
- **Type check:** `npm run typecheck` (CI, before the tests) runs `tsc` strict twice, with
  `typescript` 5.9.3 and `@types/node` 22.20.4 pinned as dev dependencies:
  `tsconfig.functions.json` checks `functions/` and the `src/lib` modules it imports with web
  platform globals only (no Node types, so a `Buffer` or `node:` import fails here instead of in
  the Workers runtime); `tsconfig.typecheck.json` checks `src/lib` and the tests with Node types.
  `.astro` templates are left to the build. It caught WebCrypto's `BufferSource` wanting an
  `ArrayBuffer`-backed `Uint8Array` in `access.ts`.
- **Handler seam:** `handler.handle(request, env, deps)` is pure; the tests (`web/test/review/`)
  drive it with an in-memory R2 stub (paginated listing), a fake fetch for the certs,
  Travelpayouts and GitHub, and validate every written event against
  `contract/review/v1/event.schema.json` with ajv. They assert exactly one dispatch per decision,
  none when the event can't be stored, and the pt-PT message when GitHub fails.
- **Events** have the Python writer's shape and key (`review/events/pending/<YYYYMMDDTHHMMSSZ>-<uuid
  v4>.json`, `created_at` to the second with `Z`, note and post link stored as sent with only an
  empty one becoming null, exactly like `Event.new` (`note or None`; the pages trim before
  sending; cases in `review-rules.json`), `post_url` only on `published`, `live_check` only on
  `approve`). Before writing, the Function applies the same
  pre-checks as `pipeline._decidable` against the snapshot: the transition table and the
  affiliate-link and post-URL rules (`rules.ts`, a port of `review.check_decision` with the same
  pt-PT messages) and "one pending decision per deal". The ported tables (`TRANSITIONS`,
  `STATUS_PT`, `DECISIONS`, `DECISION_PT`, `db.OPEN_STATUSES`) and `check_decision` cases live in
  `contract/review/v1/fixtures/review-rules.json`, checked against both sides
  (`tests/test_review_rules_cases.py`, `web/test/review/rules.test.ts`), so they can't drift. Pending = the snapshot's `pending_events`
  plus objects under `pending/` whose name is not older than the snapshot's `generated_at`: an
  older object missing from the snapshot was already applied by the run that made it (D26 keeps it
  pending until the next run), so it must not block, e.g., marking a just-approved deal
  published. The applier re-checks everything anyway.
- **Dispatch:** after the event is stored, one `POST /repos/<GITHUB_REPOSITORY or
  MiguelCorre/escapadinha>/dispatches` with `event_type: review-decision` and `{event_id,
  deal_id, type}` (the workflow ignores the payload: a dispatch run applies every pending event
  and takes the full path, D25). No retry: a failure is reported ("a decisão ficou guardada;
  aplica-se no próximo run") and the event stays for the next scheduled run, so it is never lost
  or written twice. GitHub keeps at most one queued run per concurrency group, which is fine: any
  run applies all pending events.
- **Live check port:** `live-check.ts` reimplements `travelpayouts.parse_response` (local dates
  from the link, `search_date`, nights range, positive numeric price) and `recheck.recheck` (rule
  check, same trip, first cheapest, price rose, freshness by found date else fetch day, same pt-PT
  reasons and `eur` text with a plain space) on the snapshot's `live_check.query` and `.rules`;
  the token goes in `X-Access-Token`. The shared cases in
  `contract/review/v1/fixtures/live-check-cases.json` run through both (`tests/
  test_live_check_cases.py`, `web/test/review/live-check.test.ts`). When the provider can't
  answer, both sides give the same pt-PT reason without English or response text
  (`pipeline.check_failure` / `checkFailure`, from `TravelpayoutsError.kind` / `ProviderError.kind`:
  rate limited, HTTP error with its status, error in the payload, no answer, no token; the
  technical text stays in the run's error or on `CheckError.detail`); the `failures` cases in the
  same file drive a real request on each side. The Function's other messages (GitHub dispatch,
  storing the event) are pt-PT the same way. The deal's own stop limit uses its observation's
  counts, which the snapshot carries since this ticket (`transfers` / `return_transfers`, optional
  fields added within v1, exported by `review_snapshot.py`), exactly like `RouteRules.allows`
  (unknown counts never pass a limit); only a snapshot made before them falls back to `direct`
  (a non-direct deal counts as one stop each way). Shared cases cover both. One known difference:
  no retries on 429/5xx (the pipeline waits up to a minute; on the phone Miguel taps again).
- **Page:** pt-PT, one column (max 680 px, 16 px gutters, checked at 375 px with no horizontal
  scroll), slides in a swipeable strip, 44 px buttons, `noindex` (meta and `X-Robots-Tag`),
  `Cache-Control: no-store` (slides `private, max-age=600`). Same information and copy as the local
  page plus the WhatsApp text and caption with copy buttons, the snapshot time (warning past 3 h),
  pending decisions, recent outcomes and the 24 h approval rule from `review_rules`. pt-PT formats
  come from `web/src/lib/format.ts`; the pt-PT lint test now scans `web/functions/` too. Colours,
  radii and the focus ring are the design system's (`TOKENS` from the generated
  `web/src/lib/tokens.ts`, a plain module wrangler bundles; both palettes as `--pn-*` variables):
  square cards and buttons, inputs with a 4 px radius and an `ink` border (§2: anything a user must
  see is `ink` or `accent`, `rule` is decorative), notices with the state colour as a left rule
  over its tint. The web fonts aren't served to the Function, so the text stack's Georgia shows.
- **Deploy wiring** (the staging folder was replaced at the cutover, D35: wrangler now runs in
  `web/`): wrangler compiles `<cwd>/functions` during `pages deploy`, and the deploy ran
  with cwd = `site/`, so Functions were never uploaded. `website/deploy.py` now stages a temporary
  folder with `functions/` and the `web/src/lib/` modules they import (`function_files`: transitive
  relative imports, whether `import … from`, `export … from`, side-effect `import "./x"` or dynamic
  `import("./x")`; a bare package import or a missing file is a `DeployError`; listed once per
  deploy and shared by the hash and the staging), runs wrangler
  there with the site's absolute path, and deletes it. The staging folder holds nothing else, so
  wrangler still never scans the repository (D15), and no `npm ci` is needed on the runner
  (wrangler bundles TypeScript itself; Node 22 is already set up). Rejected: running wrangler from
  `web/` (its `package.json` invites framework auto-detection, the D15 failure) and building a
  `_worker.js` into `site/` (advanced mode, a second wrangler step). The deploy hash
  (`deploy_hash`) adds those files (line endings normalised) to the site's content hash, and
  `run_path._code_files` includes them, so a Function change takes the full path and redeploys.
  The first deploy after this change uploads once more, as the hash's meaning changed.
- **Bindings** (Pages project, Production, set by Miguel): `ACCESS_TEAM_DOMAIN`, `ACCESS_AUD`,
  secrets `GITHUB_DISPATCH_TOKEN` (fine-grained PAT, this repo, Contents read/write) and
  `TRAVELPAYOUTS_TOKEN`, R2 binding `STORE`. Preview deployments sit behind a separate Access app.
- **Verification on the phone** is a manual step for Miguel: `docs/runbooks/review-phone.md`.

## D30: Route pages, origin pages and destination hubs (2026-10-14, #14)
- **What:** the Astro site (D28) gets one page per route at the contract's `path`
  (`/voos/<origem>-<destino>/`, the Jinja site's URLs, so old route links keep working with no
  redirect), one per Portuguese origin at `/partidas/<origem>/` and one hub per destination at
  `/destinos/<destino>/`, plus the index pages `/partidas/` and `/destinos/` and a "Destinos" nav
  link. All generated from the contract; the web package never builds a path or a slug.
- **Contract, additive within v1:** `origins[].path` and `destinations[].path` (required in new
  exports, fixtures regenerated) and `routes[].calendar`. Slugs are computed once in Python next to
  `route_slug`: `website.origin_slug` and `website.destination_slugs`, which gives cities whose
  pt-PT names share a slug in one export their code too (`sao-jose-sjo`, `sao-jose-sjc`), so
  their URLs don't depend on which was found first (no collision in the real data on 2026-10-14:
  156 destination codes, 156 names). Route slugs are unchanged (`route_slug`).
- **Destination slugs are stable once published (review fix):** the first version re-slugged an
  existing hub when a same-name city appeared later (`/destinos/san-jose/` → `san-jose-sjo`).
  `site_data.export_site_data` now records every hub's path in the `site.paths` history (meta,
  key `destination:<code>`, the same mechanism as the Jinja pages' 301s, D19/D25,
  `record_destination_paths`), and the next export keeps each hub at the latest recorded slug
  that still fits its name (the name's slug or with its code); only the newcomer takes its code
  (`londres-xlo`). A slug changes only when the city's name does; its old path stays in the
  history, so `redirects.plan_redirects` gives the 301 (tested: collision introduced after the
  first export, then a rename). The Jinja build ignores these keys (it has no hubs); the cutover
  (#23) must add the `destination:<code>` pages to the Astro site's `_redirects` plan.
- **Calendar of cheapest found prices** (story 34, left open in D27): per departure date from the
  export day on (the Lisbon date of the export's `now`, the same `today` the pontes use: at 23:30
  UTC in summer it is already the next day in Lisbon, tested), the cheapest offer of the latest run within the route's rules and found within
  `max_offer_age_days`, i.e. the same offers as `cheapest`, broken down by day: `{dep, ret, obs,
  price}`, ascending. Only current offers, never old history, so a day's price is one a traveller
  saw in the last 3 days. `test_site_data.py` traces each day to its observation (and its
  departure date); the web traceability test adds them to the observation amounts. **Real data on
  2026-10-14 (run 30): 402 calendar days over 360 routes** (about one per route; `routes.json`
  223 KB), because few offers were found by a traveller in the last 3 days (all runs' fresh offers
  give 409, so it's the freshness window, not the latest-run rule). The calendar fills up as
  collection goes on; widening the window (e.g. every offer of the latest run whatever its found
  date) is a one-line change in `site_data._calendar`, rejected for now because a cell can't show
  how old its price is and stale prices are what the freshness window exists to keep out. The
  synthetic scale data has ~50 days per route (1.5 MB `routes.json`, build-time only, never shipped
  to visitors) as the worst case.
- **Route page:** kind, title "Voos de <origem> para <destino>", which offers count (`rules`), a
  **dormant notice** (`status: dormant`, with the last price seen, the page kept as a record),
  "mais barato agora" (`cheapest`), live promotions (cards), recent **low prices** (the biggest
  `LOW_PRICES_PER_ROUTE` = 5 discounts by departure date, a live promotion's own offer left out,
  as on the Jinja page: each with `data-obs`, the discount, the typical low it was measured against
  under `data-route`, dates, airline, stops, arrival airport with the remote tag, "Encontrado por
  um viajante a" found date and "visto por nós a" first fetch (the explorer's row, D31), and its
  own partner link from the contract with
  `rel="sponsored nofollow noopener"`; the site disclosure sits under the list inside the same
  `data-cta` block), the **calendar** (Monday-first month grids, each priced day `data-obs`, the
  month's cheapest marked), the **typical low per month** with the plain average as context and
  the days behind it; a month below `min_baseline_days` says "ainda sem dados suficientes" and
  "2 de 4 dias" instead of a number. Then recently expired promotions and links to the hub and the
  origin page. Rejected: a booking link per calendar day (one more partner link per day would blow
  the per-run link budget of D24 for little gain; the low prices above carry the links).
- **Origin page:** every route from the airport grouped by kind (Europa, Portugal, Longo curso),
  each by city name (pt collation), with the cheapest price found now (`data-obs`) and dates, or
  "sem preços recentes", or the dormant tag. Price order is the explorer's job (#15).
- **Destination hub:** every Portuguese origin with a route there, in the contract's origin order,
  with its route page, cheapest price, **best months** (`BEST_MONTHS` = 3 months with the lowest
  typical low, cheapest first, under `data-route`; "Ainda sem dados suficientes" otherwise), a link
  to the origin page; the origins we don't watch for that city are named; arrival airports with
  the remote tag; live promotions to the city. No photo yet: destination photos are files under
  `assets/photos/` the web package doesn't copy (D27 open question, the cutover #23).
- **Itinerary hook for #17:** `src/lib/itinerary.ts` (`itineraryFor(code)`, always null now) and
  `ItineraryLink.astro` on route pages and hubs; #17 swaps the body for a lookup in its reviewed
  content collection, the pages stay as they are. The live search widget is #16.
- **One place for pt-PT words and day arithmetic (review fix):** month and weekday names, "terça-feira,
  1 de dezembro de 2026" (`longDateYear`), month labels (`monthYear`) and the calendar's column
  names come from `src/lib/format.ts`; weekday, nights between two days, days in a month and the
  Lisbon day of an instant from `src/lib/dates.ts`, shared by the route pages, the explorer, the
  island and the ponte pages. A test fails on a month or weekday name spelled out anywhere else
  in `web/src/`.
- **Tests:** `web/test/routes.test.ts` (the view logic in `src/lib/routes.ts` on hand-made
  routes: month rows, best months, calendar weeks, low-price selection, groups, rules text),
  `route-pages.test.ts` (the fixture build: every contract path built, every route page linked from
  its origin page and hub, months without data, calendar traced, low prices with found date and a
  sponsored link next to the disclosure, best months), the internal-link test (`brokenLinks`: every
  `a`/`link`/`img` to an internal path resolves to a built page or file), and the traceability test
  now also on the new pages. The traceability checker and link check moved to `test/trace.ts` and
  `test/html.ts` to be shared with the scale test.
- **Scale and build budget:** the fixtures have 10 routes, so `web/test/scale.test.ts` writes a
  synthetic contract dataset the size of the real data (`test/synthetic-data.ts`: 360 routes from
  the 6 origins as on 2026-10-14, 156 destinations, dormant routes, months with and without enough
  days, ~50 calendar days per route, low prices, one live and one expired promotion;
  `meta.fixture: true`, cities "Destino de teste AB", codes `Z..`, example.com links, seeded made-up
  prices that only ever exist in a temporary build), validates it against the schemas and builds
  it: 528 pages (360 route, 6 origin, 156 destination pages) in ~5 s on Miguel's PC (~18 s on a
  cold first build); the test fails above **120 s**. It also checks the dormant notice, the months
  without data, internal links and price traceability on every page at that size. The fixture
  build takes ~2 s.
- **Lighthouse:** one URL per new page type added to `web/lighthouserc.json` (`/voos/lisboa-paris/`,
  `/partidas/lisboa/`, `/destinos/paris/`), thresholds unchanged. Local run 2026-10-14 (fixture
  build, median of 3, two runs): route 0.91 / 0.93, origin 0.95 / 0.95, destination 0.95 / 1 performance; accessibility, best
  practices and SEO 1 on all three (home and promotions 0.94 / 1 / 1 / 1). The route page's FCP is
  ~2.6 s under simulated throttling, close to the 0.9 line; the full-size synthetic build's largest
  route, origin and hub pages measured 0.92–0.98 (the same FCP, pages ~85 KB with ~24 KB inlined
  CSS). If CI starts failing on the route page, look at the inlined CSS and the logo SVG first
  (~14 KB in every page).
- **Fixtures regenerated** from the current database (run 30, 2026-10-14): promotion 8 (LIS-FNC) is
  now the live one and 3 (LIS-PAR) the expired one, `base_url` is `https://pontonomada.pt`; the
  web tests and the Lighthouse URLs follow. Still no dormant route in the real data, so dormant
  pages are tested on the synthetic build.

## D31: Explorer, weekends and Portuguese long weekends (pontes) (2026-10-14, #15)
- **Calendar in the repo, Python owns it:** `content/holidays.yaml` lists the national holidays
  of 2026 and 2027 (Código do Trabalho art. 234.º as amended by Lei n.º 8/2016; Terça-Feira de
  Carnaval as `optional`, art. 235.º; Corpo de Deus and the other movable dates from each year's
  Easter), with the source in the file. Municipal holidays (Santo António, São João) are left
  out: they are not national. `pontes.py` (pure, plus a loader that refuses a day listed twice)
  derives each holiday's long weekend: Monday → Sat–Mon, Tuesday → Sat–Tue with Monday bridged,
  Thursday → Thu–Sun with Friday bridged, Friday → Fri–Sun; Wednesday, Saturday and Sunday give
  none (a five-day "double bridge" is not a ponte most people get). Easter Sunday therefore has no
  page of its own; Good Friday's ("Fim de semana da Páscoa") covers it.
- **Travel window = the weekend rule generalised:** from the evening before the first day off to
  the morning after the last one (a plain weekend is out Friday/Saturday, back Sunday/Monday).
  A low price fits a ponte when its departure and its return both fall inside the window
  (`start ≤ departure < return ≤ end`), as the spec says. (Review fix: the first version also
  required the trip to span the holiday, `departure ≤ holiday ≤ return`; that is not in the
  spec and is dropped, so a Friday-to-Sunday trip inside a Tuesday ponte's window counts.
  Tested on a Tuesday and a Thursday holiday.)
- **Contract, additive within v1:** `pontes.json` (`pontes.schema.json`) with every ponte of the
  calendar's years, past ones included, each with holiday, days off, bridge, window and one
  `{iata, path}` per origin; `meta.files.pontes` is optional, and the site reads an export
  without it as having no pontes. Paths `/pontes/<slug>-<year>/<origin-slug>/` come from Python
  (`website.ponte_path`, `website.origin_slug`; the web package never slugifies). **Raw values
  only (D27, review fix):** the first version exported a pt-PT `title` per origin built with a
  hard-coded article map (`i18n_pt._ARTICLE`); the title is now the site's
  (`format.ponteTitle`: "Ponte de 1 de dezembro desde o Porto", `format.fromPlace`) and the
  article comes from config `origins_article` (`OPO: o`, `FNC: a`, `TER: a`; Lisboa, Faro and
  Ponta Delgada take none), exported as `origins.json` `article` (optional, additive; `null` =
  none). Dropping `title` is not a v1 break for any consumer: `pontes.json` only exists on the
  unreleased M3 branch and the web package is its only reader. No prices in the
  file: the site selects the rows of each origin's low-price file, so traceability is unchanged.
  The committed fixtures got `pontes.json` and `meta.files.pontes` computed at the fixtures'
  own `generated_at` instead of a full regeneration, which would have replaced every fixture
  with the newer database (other tickets' expectations); the next `export fixtures` writes the
  same file (the review fixes recomputed `pontes.json` and the origins' `article` the same way).
  The calendar is under `content/`, which the run-path fingerprint already hashes, and the "day"
  component turns a ponte "past" on the site the day after its window.
- **Weekend and ponte matching live in the web package** (`web/src/lib/explorer.ts`), because the
  island needs them in the browser and the pages at build time; one module, tested in vitest
  (`isWeekendTrip`; `fitsPonte`). Python tests the calendar and the windows
  (`tests/test_pontes.py`).
- **Weekend rule, 1 to 3 nights:** a weekend trip leaves on Friday or Saturday and comes back on
  the Sunday or Monday **of the same weekend**: Saturday-Sunday is 1 night, Friday-Monday 3.
  The 1–3 night cap is what "the same weekend" means in code: without it, Friday out and Sunday
  back nine days later would match the weekdays. The explorer's checkbox says it in full: "Só
  fins de semana (partida sexta ou sábado, regresso domingo ou segunda, até 3 noites)". Kept as
  is in the review (a cap of 2 would drop Friday-Monday, which most people count as a weekend
  away; pontes cover the longer ones).
- **Explorer `/explorar/`:** server-rendered default list (the first origin with low prices,
  each destination at its cheapest, sorted by price, "+N datas") that works without JavaScript;
  the filter form is in the page from the first paint (hidden by `<noscript>` without JS, so the
  island causes no layout shift). The island is vanilla TypeScript (~5.4 KB, 2.7 KB gzipped):
  it fetches `/explorar/dados/<ORIGIN>.json` (static endpoints: the contract rows as they are plus
  destination and airport names) only when that origin is needed, caches it, and redraws with the
  same `resultsHtml` the server used, so every result keeps `data-obs` on its price, `data-route`
  on its typical low, the found date, the arrival airport and the tracked link; the site
  disclosure and the CTA note sit once above the list in its `[data-cta]` block. No framework:
  one list and a form don't need one. Filters live in the form only (no URL state yet).
- **One low-price row everywhere (review fix):** the explorer, the ponte pages, the island and
  the route pages draw a low price with the same function, `src/lib/low-prices.ts`
  (`lowPriceView` + `lowPriceHtml`; the explorer adds the destination as headline and "+N
  datas"): price (`data-obs`), discount, dates and nights, airline and stops ("voos diretos",
  `format.stopsText`), arrival airport (remote tag), "Mínimo habitual em <mês>" (`data-route`),
  "Encontrado por um viajante a <found date> · visto por nós a <first fetch>" and the button by
  the `cta.ts` rule (`bookingLink`: the contract's link, https only, `CTA_TEXT`/`CTA_REL`; the
  site disclosure and `CTA_NOTE` once per list). The route pages had their own wording ("Ver
  voo", "Encontrado a", no https check); a test compares a row on `/explorar/` with the same
  offer on its route page. The per-origin files carry airline names too (`places.airlines`), and
  `originFile` runs every row's link through the https rule at build time, so the island never
  meets a link the server would refuse. Island: 6.6 KB (3.2 KB gzipped).
- **A row without a stored partner link** (D24: links are created a few hundred per collection
  run, the rest wait for the next run) shows everything else, found-on date included, and "Ligação
  de reserva disponível em breve." (`cta.NO_LINK_NOTE`) where the button would be, on route pages,
  the explorer and the ponte pages alike.
- **Results link to route pages** (after merging #14): each result's headline links to its
  route page `/voos/<origem>-<destino>/`, the contract's route `path` carried in the per-origin
  files' `places.paths` (no link when a row's route is missing). Origin page and ponte pages share
  one slug function (`website.origin_slug`): `/partidas/porto/` and `/pontes/<feriado>/porto/`.
- **Ponte pages** `/pontes/.../...` per ponte × origin (16 pontes in 2026–2027: 96 with six
  origins, past ones included): holiday, days off,
  bridge day, window, the optional-holiday warning for Carnaval, the matching low prices, the
  other origins' pages and the legal source; `noindex` while nothing matches. **Past pontes keep
  their pages** (review fix: dropping them from the export turned indexed pages into 404s): a
  ponte whose window ended before the Lisbon date of `meta.generated_at` (`isPastPonte`) is built
  `noindex`, without prices, with "Esta ponte já passou." and a link to the upcoming ones; the
  explorer's filter and list offer upcoming pontes only (`upcomingPontes`). No fixture trip
  fits a ponte (real data), so the built pages are all the empty state; the listing itself is
  `resultsHtml`, covered with test rows.
- **Lighthouse** (local, 2026-10-14, mobile, median of 3): explorer 0.92 / 1 / 1 (perf / a11y /
  SEO), ponte page 0.95 / 1 / 1; both URLs are in `web/lighthouserc.json`.

## D32: Posting queue with daily slots, dry-run publisher, WhatsApp text (2026-10-14, #20)
- **Why:** after approval a promotion should reach Instagram, Telegram and WhatsApp without Miguel
  posting by hand, but never as a burst ("the feed never looks like a bot", story 54) and never
  once it expired (story 55). The real publishers come later (Instagram #24, Telegram #21); this
  ticket ships the queue, the publish step and a dry-run publisher.
- **Table** `posting_queue` (schema v10, migration 10 + `schema.sql`): one row per promotion and
  channel (`UNIQUE (deal_id, channel)`), `channel` `instagram` | `telegram`, `due_at` (UTC),
  `status` `queued` | `published` | `cancelled`, `event_id` of the approval, `checked_at` (that
  approval's live price check, `live_check.checked_at`), `attempts` and
  `last_error` (publisher errors, or why a due post waits), `publisher` (`dry-run`, later
  `instagram`/`telegram`), `result_url`, `reason` (pt-PT, why cancelled), `settled_at`.
  Published and cancelled are final. `checked_at` was added to the v10 table itself (review fix):
  v10 never reached a released database (master and the real database are v9).
- **One list of channels:** `posting.CHANNELS` is the only place the channels are named: the
  config's `posting.publishers` validation and default, and the planner of an approval's posts,
  read it; the SQL `CHECK` (in `schema.sql` and migration 10) can't, so a test compares both
  with it. What a run does with a post is typed: `posting.VerdictAction` (`publish`, `later`,
  `wait`, `cancel`) and `posting.PostAction` (`published`, `cancelled`, `waiting`, `failed`,
  in `pipeline.PostResult`, which the CLI matches on). The queue is read with `db.posts`
  (the `pipeline.posts` pass-through is gone).
- **Enqueue = applying an approval.** `review_events.apply_pending` takes `plan_posts` (passed in
  by `pipeline.apply_review_events`); when an `approve` event is applied, its posts are written by
  `db.settle_review_event` in the same transaction as the status change and the outcome, so an
  approval is never applied without its posts (and a re-applied event, D26, queues nothing twice).
  Approvals made before v10 queue nothing: those were posted by hand.
- **Slots** (`posting.next_slot`, pure, `now` passed in): Instagram gets the first daily slot at
  or after the application time that no queued/published Instagram post holds, on a Lisbon day
  with fewer than `max_per_day` such posts (a cancelled post frees its slot). Config
  `posting.instagram_slots` (default `09:00`, `13:00`, `19:00`, Lisbon time) and
  `posting.max_per_day` (3). "Today" is the Lisbon date; slots are converted with `zoneinfo`, so
  09:00 is 08:00 UTC in summer and 09:00 UTC in winter. A slot inside the clock change hour reads
  with `fold=0`: one skipped in March is taken with the winter offset (01:30 → 02:30 summer
  time), a repeated one in October is the first. Tests cover both last Sundays and the
  Lisbon-vs-UTC midnight. Telegram is due at the application time ("immediately").
- **Publish step** (`pipeline.run_publish`, CLI `publish_due`): **every run, after `detect` and
  before `run_path.decide`**, so posting never waits for a full path (an approval takes the full
  path anyway, D26; a 13:00 slot usually comes on a fast run). It sits after the recheck so the
  promotion's status is this run's: for every queued post, `posting.verdict` cancels it when the
  promotion expired ("A promoção expirou: <reason>."), was rejected, or (Instagram only) was
  already marked published by hand, whether or not it is due; a due post goes out only if the
  price was verified (last recheck, else the approval's live check: the event's
  `live_check.checked_at`, kept on the post as `checked_at`, not the approval time, which can
  be later; tested) within
  `posting.max_check_age_hours` (6), otherwise it waits with the reason (e.g. this run's
  collection had no prices for the route). At most one Instagram post per run, so a backlog
  after failed runs goes out two hours apart. A run whose collection failed exits before this
  step: nothing is posted without a recheck.
- **A published promotion is not rechecked any more** (only `db.OPEN_STATUSES` are), so a post
  that waits for a recheck would wait forever (review fix). When Miguel marks a promotion
  published, its Instagram post is cancelled as before; a post on another channel (Telegram)
  still goes out if the last verification (a recheck made while it was approved, else the
  approval's live check) is within the 6 h, and once that window has passed it is **cancelled**
  with "A promoção foi marcada como publicada e já não é verificada: o preço confirmado tem mais
  de 6 h." instead of waiting. `posting.verdict` applies this to any status the run no longer
  rechecks; tested on both sides of the window.
- **Publishers** are pluggable (`posting.Publisher`: `name`, `publish(Message) -> Published(url)`,
  raises on failure). `Message` carries the post, deal, observation, headline, price, the text
  (Instagram: the caption from `deal_caption_text`; Telegram: the WhatsApp text) and the stored
  partner link. Config `posting.publishers` maps each channel to a name; only `dry-run` exists:
  it logs what would be posted (channel, deal, headline, price, slot in Lisbon time, full text)
  and makes no request; the post is settled `published` with `publisher = 'dry-run'` and no URL.
  A publisher error keeps the post queued (attempt +1, error in `last_error`);
  `posting.max_attempts` (5) errors cancel it. Nothing here changes a review status (D26): a real
  publisher that should mark the promotion published writes a `published` event (#24 decides).
- **WhatsApp text** (`captions.whatsapp_text`, template `captions/templates/whatsapp.txt.j2`):
  shorter than the caption, no hashtags, no discount claim; headline (a remote arrival airport in
  it), price, dates and nights, airline, arrival airport, "encontrado a <found date> e verificado
  a <fetched at> (hora de Lisboa)", the promotion's stored partner link (`deals.affiliate_url`,
  the Instagram Project, D19; WhatsApp has no Project of its own yet) and `presentation.DISCLOSURE`.
  Only for approved and published promotions with a link (`pipeline.whatsapp_for`). The review
  snapshot fills the existing `whatsapp_text` field (description updated, no shape change); the
  phone page already shows it with a copy button (D29) and the local review page now does too.
  The traceability test checks its prices like a caption's.
- **CLI:** `escapadinha queue list` (queued posts, Lisbon time, why a due one waits; `--all` adds
  published and cancelled ones with publisher or reason).
- **Rejected:** enqueueing in a separate step after the applier (an approval could be applied
  without its posts if the run died in between); posting several Instagram slots in one run;
  cancelling a post whose price was not re-verified (it waits for a run that verifies it).

## D33: Itineraries and tips as reviewed MDX content collections (2026-10-14, #17)
- **What:** two Astro content collections in the web package, `itineraries` and `tips`, MDX files
  in `web/src/content/itineraries/` and `web/src/content/tips/` (where the build and #19's drafts
  both find them). The file name is the slug and the only source of the page path:
  `/roteiros/<slug>/` and `/dicas/<slug>/` (`content.contentPath`, refuses a non-slug name), plus
  the listings `/roteiros/` and `/dicas/` (`noindex` while empty) and a "Roteiros e dicas" section
  on the home page (latest three of each, only when there are any). Hand-chosen slugs are not
  computed in Python like the contract's paths: they are not data, they are file names. No nav link
  yet: there is no reviewed content in a real build, and the nav would point at an empty page.
  `@astrojs/mdx` **8.0.2** (exact, newest release older than two weeks; peer `astro ^7.2.10`) is
  the only new dependency.
- **Front matter** (zod schemas in `src/lib/content.ts`, `astro/zod`, a plain module so vitest and
  tsc check it): `title`, `description` (≤ 200), `last_checked` (YAML date → ISO day),
  `sources` (`{title, url}`, https only), `best_months` (1–12), `reviewed` (default `false`),
  `fixture` (default `false`), `legacy_path` (an old site path); itineraries add `destination`
  (contract city code) and `days` (1–30), tips `topic` (a slug) and `destinations` (codes). A
  reviewed entry without `last_checked` or without a source fails the build: "nothing I have not
  read goes live" (story 47) and "state when facts were last checked and link official sources"
  (story 51) are schema rules, not conventions. Every file, drafts included, is validated on every
  build, because the loader reads them all; the gate decides only what is built. The spec's
  "affiliate blocks" (eSIM, insurance, activities) are #18's.
- **Review gate in one place:** `src/collections.ts` (`itineraries()`, `tips()`) filters with
  `content.isVisible`: reviewed entries; drafts too in `astro dev` (with a "Rascunho" notice and
  `noindex`, so Miguel reads them in the local preview); test-only entries (`fixture: true`) only
  when the site data is fixture data (`meta.fixture`). Every page, listing and the itinerary link
  read through it; a sitemap (not built yet) must too. The dev check is `import.meta.env.MODE ===
  "development"`, not `DEV`: Vite derives `DEV` from `NODE_ENV`, which vitest sets to `test`, and
  the first test build did ship the drafts that way (caught by `content-pages.test.ts`).
- **Articles** (`ContentArticle.astro`): kicker, title, lead, the MDX body (`.prose` spacing on the
  tokens), then "Factos verificados a 14 de outubro de 2026" (`format.dayMonthYear`) with a line
  that hours, rules and prices change, and the sources as plain links (`rel="noopener"`, not
  sponsored: they are official pages). Itineraries add duration (`count`), best months
  (`format.monthList`: "abril, maio e setembro") and a link to the destination hub when the city is
  in the data. No JSON-LD `Article` yet (the SEO work with the sitemap).
- **Itinerary hook (D30) wired:** `itineraryFor(code, entries)` is now pure over the gated entries
  (`ItineraryLink.astro` passes `await itineraries()`); one reviewed itinerary per city (two stop
  the build), and in the dev server a draft shows only where no reviewed one exists. Hubs and route
  pages of that city render the link (`[data-itinerary]`).
- **No prices in content** (CLAUDE.md, never fabricate prices): an article can't carry an
  observation id, so it carries no amount at all. If an article ever needs a price, it must be a
  contract value rendered by a component with its `data-obs`/`data-route` (the traceability test
  already walks these pages), never text in the MDX.
- **pt-PT lint over content:** `web/test/pt-lint.test.ts` lints every MDX file (real, drafts and
  test-only): front matter values (YAML comments and `last_checked` skipped) and body, URLs
  removed; the Brazilian and English word lists, plus: "€", "EUR" or a number followed by
  "euro(s)"; a dot inside a number ("3.5 km"; pt-PT writes "3,5" and "1200"); ISO dates; a
  capitalised month after a day ("6 de Novembro"); English month names; "20 %"; "9 am"; the pt-BR
  progressive gerund ("estou visitando" → "estou a visitar"). A seeded "você" fails it (in a
  string and in a seeded file).
- **Old guide converted:** `content/guides/voos-baratos-dicas.yaml` (never published: it was
  `reviewed: false`, with no sources) is now the tip `web/src/content/tips/voos-baratos.mdx` with
  its five tips as sections, **still a draft** (no `last_checked`, no sources): it renders in the
  dev server at `/dicas/voos-baratos/` and goes live when Miguel checks it, adds sources and sets
  `reviewed: true`. Its front matter keeps `legacy_path: /guias/voos-baratos-dicas/` for the
  cutover (#23) to turn into a 301 (any entry's `legacy_path` → its new path). The Instagram-only
  fields (kicker, CTA, caption, hashtags) stay in the YAML, which still feeds the carousel
  renderer (`render guide`) and the Jinja site until #23 retires them.
- **Fixture content:** `web/test/fixtures/content/` holds a reviewed test itinerary for Paris
  (`paris-em-3-dias`, PAR is in the fixtures), a reviewed test tip (`dica-de-teste`, two sources,
  about PAR)
  and a draft itinerary for Barcelona, all `fixture: true`, saying in their text that they are test
  content, with example.com sources. They make the fixture build (and Lighthouse) exercise the
  pages; a build from real data never includes them. `content-pages.test.ts` checks: pages and
  listings for reviewed entries; drafts absent from the build, from every page's links and text;
  the checked date and source links; the MDX body; days, best months and the hub link; the link
  from `/destinos/paris/` and `/voos/lisboa-paris/`, none from Barcelona's hub (draft only).
- **Run path:** the Astro site is not deployed by `run` until the cutover; #23 must add the web
  package's sources, content included, to `run_path._code_files` so a newly reviewed article
  takes the full path.
- **Lighthouse:** `/roteiros/paris-em-3-dias/` and `/dicas/dica-de-teste/` added to
  `web/lighthouserc.json`. Local run 2026-10-14 (fixture build, mobile, median of 3): itinerary,
  tip and `/roteiros/` 0.95 / 1 / 1 / 1 (performance / accessibility / best practices / SEO), home
  with the new section 0.94 / 1 / 1 / 1.
- **Related tips on destination hubs (story 36, review fix):** a hub lists the reviewed tips whose
  `destinations` front matter names its city code ("Dicas para Paris", most recently checked first,
  `src/lib/related.ts` `tipsFor` over the gated `tips()`, `RelatedTips.astro`); nothing is rendered
  when there are none. The test tip now has `destinations: [PAR]`: `/destinos/paris/` links it,
  Barcelona's and Madeira's hubs show no section.
- **Not done here:** a nav link, JSON-LD and the sitemap (done in D34), affiliate blocks (#18), the
  drafts themselves (#19).
- **First drafts (#19, 2026-10-14):** five itineraries and five tips in `web/src/content/`, all
  `reviewed: false`, each with at least three official https sources and `last_checked`. The
  issue asked for "the destinations with the most published promotions", but nothing is
  published yet, so the destinations come from the data instead (read-only on the 2026-10-14
  database, generation 30, run 42): the active routes' low prices in the latest completed run
  (`pipeline.route_low_prices`) per destination city. Exactly five cities had any: Barcelona 5,
  Madeira 3, Paris 2, Ponta Delgada 1, Roma 1 (promotion candidates: Madeira 3, Paris 3,
  Barcelona 2): city breaks in Spain, France and Italy plus Madeira and the Azores. All five are
  inside the EU, where roaming costs what it does at home, so no itinerary has an eSIM
  block; the eSIM tip does. Activities (Tiqets) go in every itinerary, insurance in the hiking
  ones (Madeira, São Miguel) and the insurance tip (it renders nothing until a programme is
  configured, D37). Facts are only what the cited pages say; what could not be read
  automatically (sites refusing bots or rendered with JavaScript) or needs Miguel's decision is a
  `# TODO Miguel` YAML comment in the front matter (the lint skips YAML comments, the page never
  shows them). `best_months` is left empty: no official source states one. Compensation amounts
  (EU 261/2004) and fees (Madeira's trails) are not written: the lint refuses euro amounts, and
  the sources are linked instead. The review checklist is `docs/runbooks/rever-conteudo.md`
  (pt-PT); the drafts render in `npm run dev:fixtures` with the "Rascunho" notice.
  `content-pages.test.ts` now reads its draft list from `src/content/` (every entry whose front
  matter is not `reviewed: true`) instead of naming the old guide only, so no real draft can reach
  the build, a listing or a link, and approving one needs no test change.
- **Real reviewed content next to the test content (#19, 2026-10-15):** Miguel published the ten
  drafts, and the fixture build (which builds real reviewed entries too, so their pages are
  build-tested at PR time) stopped on `two reviewed itineraries for PAR: paris-em-3-dias,
  paris-em-4-dias`. **A test-only itinerary now wins over a real one for its city**
  (`itineraryFor`, `ItineraryEntry.data.fixture`): the gate passes test-only entries only in a
  fixture build, so this changes nothing in a real build, and approving a real itinerary for a
  city the test content uses never stops the fixture build; two reviewed real ones, or two
  test-only ones, for a city still do. `content-pages.test.ts` derives every expectation about
  real content from the files (front matter through the zod schemas and `isVisible`): each hub
  of the fixture data links its expected itinerary (test-only first) or none, lists exactly the
  built tips naming its city, and the home page links the first entries of `/roteiros/` and
  `/dicas/`. No test assumes the real content is all drafts any more.

## D34: SEO, structured data, search widget and analytics (2026-10-14, #16)
- **What:** the Astro site (D28) gets canonical, OpenGraph and Twitter tags on every page,
  `sitemap.xml` and `robots.txt`, JSON-LD, the About (`/sobre/`, "Como funciona") and Privacy
  (`/privacidade/`) pages carried over from the Jinja site and linked from every footer, the
  Aviasales search form on route and destination pages, and the Cloudflare Web Analytics beacon
  when a token is configured. The site sets no cookies.
- **Analytics (decided with Miguel):** Cloudflare Web Analytics already runs in **automatic setup**
  on the `pontonomada.pt` zone: Cloudflare measures at the edge, with nothing in our build and no
  cookies (19 page views counted in the 24 h before this ticket; in automatic setup Cloudflare may
  add its own beacon to the HTML it serves, which is its job, not the build's). So `site.analytics_token` stays
  `null`: a beacon too would count every visit twice. The code path stays for the day the
  automatic setup is turned off: with a token every page gets the official snippet
  (`<script defer src="https://static.cloudflareinsights.com/beacon.min.js" data-cf-beacon='{"token": …}'>`),
  without one no beacon at all; both are tested. The issue's "Ações do Miguel" step 1 (add a site,
  paste the token) is therefore not needed. The token is validated (16–64 letters and digits) in
  `config.py` and in the contract, so it can't break out of the attribute.
- **Contract, additive within v1:** `meta.json` gets `analytics_token`, `search_widget` (both
  `null` when unset) and `instagram_handle` (config `brand.handle`, the contact on the About and
  Privacy pages and the Organization's `sameAs`). Optional in the schema, always written by
  `export site-data`; **a fixture export always writes `null` for the first two** (a fixture build
  is unconfigured, so Lighthouse measures the site without third parties). The committed
  `fixtures/meta.json` got the three fields by hand, the values a regeneration writes (as in D31).
- **Search widget:** the embed must come from Travelpayouts' widget constructor (we never build
  `marker=` URLs by hand, Aviasales term 1.4, D12/D19). Config `site.search_widget` holds the
  `src` of the constructor's script; `config.SEARCH_WIDGET_HOSTS` (`tp.media`, `tpwgts.com`,
  `tpembd.com`, `tpemd.com`, `tpscr.com`: the hosts the constructor's script embeds use) and the
  same list in the schema's pattern (a test compares them) accept only an https URL on one of them,
  with no quote, space or angle bracket. **The widget must be ours** (code review, 2026-10-14): the
  URL's affiliate Project, `trs=`, must equal `affiliate.project_for("website")` (585209; checked
  when config.yaml loads, `AppConfig`), and its `shmarker=` must be our partner marker, or
  `<marker>.<sub id>` (the constructor's sub id form). The marker is not in config.yaml: it is the
  `TRAVELPAYOUTS_MARKER` secret the partner links client already uses (`config.Secrets`), so that
  half is checked where the secrets are, `Context.search_widget()`, which the export calls; with no
  marker set (a checkout without `.env`) only the Project is checked. A widget made for the
  Instagram Project or copied from another account is refused with a `ConfigError` naming what
  differs (the marker's value is never printed), so it is never exported. `SearchWidget.astro` renders, on route and destination
  pages only, a "Pesquisar outras datas" section near the end of the page: a line saying these
  are the partner's live prices (ours are prices travellers found), a box with the src in
  `data-src` holding a **"Pesquisar voos no Aviasales" button** (`.btn`, the design system's one
  button) and an empty slot, a line saying the form only appears after the button is pressed and
  that the partner may then set cookies (linking to the privacy page), the site disclosure, and
  the loader. `src/lib/search-widget.ts` adds the `<script async>` inside the slot **only when the
  visitor presses the button** (once; the slot then reserves 22 rem and takes the focus, the
  button hides); nothing else (load, scroll, hover, focus) loads it, so no partner request and no
  partner cookie happens before an explicit action, which is what the privacy page says.
  Superseded (code review, 2026-10-14): loading it when the box came within 300 px of the viewport
  (IntersectionObserver, or the first scroll/tap/key press): the privacy page promised cookies only
  after a click or a search, and a scroll is neither. The component and its script render nothing when
  the src is null (Astro renders a component's script only where the template renders it; the
  fixture build has no trace of either, tested), and never on the home page, promotion pages or
  any other page. Miguel's steps (Tools → Widgets → Search form → Aviasales, Project "Pontonomada"
  585209, language pt, currency EUR, paste the `src`) are in `docs/runbooks/search-widget.md`.
  The widget's prices are drawn by the partner inside its own frame, not by us, so they are not
  ours to trace (D2 covers what our pages show).
- **No cookies:** the site writes none (no `document.cookie`/`cookieStore` in the built site, in
  `web/src/` or `web/functions/`, tested; the review Function's responses carry no `Set-Cookie`,
  and it is the only Function: public pages never go through one). The privacy page says so,
  describes the cookieless analytics (aggregate, no personal data, hence no consent banner) and
  that Travelpayouts/Aviasales may set their own cookies only after a click on a booking link or
  on the search button: the page quotes the button's text from `search-widget.ts`
  (`SEARCH_BUTTON`), so the two can't drift (tested).
- **Head tags:** canonical = contract `base_url` + the page path (as before); `og:type` `article`
  on itineraries and tips, `website` elsewhere; `og:image:alt` (the promotion's headline or the
  logo card, never a price); `twitter:title`, `twitter:description`, `twitter:image` equal to the
  OpenGraph ones. Their prices are traced like the title's (`data-deal` on `<head>`).
- **Sitemap from the built pages:** an Astro integration (`src/lib/sitemap.ts`, `astro:build:done`)
  reads every built HTML page's `<head>` and lists the canonical URL of each page without
  `<meta name="robots" content="noindex">`. Each page already decides its own noindex (expired
  promotions D28, empty or past pontes D31, empty listings and drafts D33, the 404 has no
  canonical), so the sitemap can't disagree with the pages and no rule is written twice. Rejected:
  `@astrojs/sitemap` (it lists every route and would need a filter repeating those rules) and an
  endpoint with its own list. The test compares the sitemap with the set of built pages without
  noindex. **Fixture build: 31 of 81 HTML pages** (home, 1 live promotion, 10 routes, 3 origins +
  `/partidas/`, 7 hubs + `/destinos/`, `/explorar/`, 1 itinerary + `/roteiros/`, 1 tip + `/dicas/`,
  `/sobre/`, `/privacidade/`); out: the expired promotion, the 48 ponte pages (no fixture trip fits
  a ponte, so all are noindex) and the 404. `robots.txt` is an endpoint (`Allow: /` and
  `Sitemap: <base_url>/sitemap.xml`), replacing the static `public/robots.txt`.
- **JSON-LD types** (`src/lib/structured-data.ts`, rendered by `JsonLd.astro`, `<` escaped):
  - Home: `WebSite` (name, url, `inLanguage` pt-PT, publisher) and `Organization` (name, url,
    `sameAs` the Instagram profile).
  - Live promotion: a `Trip` (name = headline, description, url, `tripOrigin` and `itinerary` as
    `Airport` with `iataCode`, two `subTrip`s "Ida"/"Regresso" with their `departureTime` dates)
    whose `offers` is an `Offer` (`price` = the offer's price as a number, `priceCurrency` EUR, `url`
    = the page). Why `Trip`: schema.org `Flight` (a `Trip` subtype) is about one scheduled flight
    and expects a flight number, departure and arrival times and the airline per leg; the API
    gives none of that per offer, and making them up would be fabricating. `Offer` is in `Trip`'s
    `offers` range, and `Trip` in `Offer.itemOffered`'s. No `availability`, `priceValidUntil` or
    `validFrom`: we don't know them. The block carries the offer's `data-obs` and `data-deal`.
    **Never on an expired promotion** (breadcrumbs only).
  - Itineraries and tips: `Article` (headline, description, `inLanguage`, `dateModified` =
    `last_checked`, author and publisher the Ponto Nómada `Organization`, `mainEntityOfPage`,
    url, image = the default OG image). No `datePublished`: we don't record one. Drafts get none.
  - `BreadcrumbList` on promotion, route, origin, destination, itinerary and tip pages, from the
    same list as the visible trail (`Breadcrumbs.astro`), so they never differ; the last crumb is
    the page itself (plain text on the page, its URL in the JSON-LD). Route pages now show the
    route as the last crumb, itineraries and tips got a trail ("Roteiros › …", "Dicas › …"), the
    promotion trail ends with the headline (remote airport included). "Promoções" is `/` in the
    JSON-LD (the visible link stays `/#promocoes`).
- **Validation, two layers:** (1) **compile time:** the builders are typed with **schema-dts
  2.0.0** (devDependency, types only, nothing shipped; the schema.org vocabulary generated as
  TypeScript; exact pin, 2.1.0 was 12 days old), so `npm run typecheck` fails on a property
  schema.org doesn't define for the type or a value of the wrong type (checked with probes: a
  misspelt `pricee`, `priceCurrrency` and a number as `tripOrigin` all fail). (2) **run time:**
  `web/test/jsonld.ts` has one JSON Schema per emitted type (ajv 2020, strict), listing exactly the
  properties we use (`additionalProperties: false`), plus our rules: https URLs on the base,
  ISO dates, `price` a number > 0, EUR, headline ≤ 110 characters, positions from 1. Every block on
  every built page must validate (an unknown `@type` fails), and seeded bad blocks must not. Not
  the online schema.org validator (no network in tests); worth one manual pass on the live site
  after the cutover (#23). Rejected: a JSON-LD processor with the full schema.org vocabulary file
  (a several-MB download committed or fetched in tests for the same check schema-dts gives).
- **Prices in JSON-LD are traced (D2):** `test/trace.ts` now reads every JSON-LD block: each
  `price`/`lowPrice`/`highPrice` must be a number and an amount of the block's own
  `data-obs`/`data-deal`/`data-route`, and each price string in its text ("69 €" in the
  description) is checked like any other; the live promotion page's count went from 6 to 10
  (Twitter title and description, the offer price and the Trip description). A test also checks
  the offer price against the fixture (obs 7226, 69 €) and the price the page shows.
- **About and Privacy:** content from the Jinja `about.html.j2`/`privacy.html.j2`, updated: every
  watched Portuguese airport (from `origins.json`) instead of "Lisboa e Porto", promotions "within
  the route's rules" instead of "direct only", the explorer and route pages' low prices, the
  analytics paragraph always present (the automatic setup measures whether or not a token is set),
  the search form. Contact: the Instagram handle from the contract. A separate contact page (in
  the spec's page list) is not made: contact is a section of both pages.
- **Tests:** `web/test/seo.test.ts` (fixture build: head tags, sitemap and robots, JSON-LD
  validity and per page type, prices, breadcrumbs against the visible trail and built pages,
  About/Privacy, no beacon, no widget, no cookie code), `seo-configured.test.ts` (a second build in
  the global setup, after the first: astro builds of one project can't run at once, they share
  `.astro/`; fixtures with `analytics_token` `fakeTestToken0000…` and `search_widget`
  `https://tp.media/content?fake=test-only&promo_id=0`: beacon on every page with the token,
  widget box on route and hub pages only, a `button.btn` with the partner's name and an empty
  slot, the partner's URL once and only in `data-src` (no script, iframe, img or link to a partner
  host), a click-only loader (no IntersectionObserver or scroll listener), the disclosure and the
  cookie note present, absent from everything else), `search-widget.test.ts` (the loader on a
  fake DOM: no element created and no script appended before the click, only a click listener,
  one script after it, none on a second click, focus moved to the slot), the JSON-LD traceability case, and Python: the export carries the three
  fields, fixtures never carry the token or the widget, the config refuses an http, foreign-host
  or quote-carrying widget URL, a missing, foreign or repeated `trs` and (with the marker set) a
  missing or foreign `shmarker`, and a non-alphanumeric token; the schema accepts the same hosts.
- **Lighthouse:** `/privacidade/` and `/sobre/` added to `web/lighthouserc.json` (12 URLs).
  Local run 2026-10-14 (fixture build, so no widget or beacon; mobile, median of 3; performance /
  accessibility / best practices / SEO): home 0.92, live promotion 0.92, expired 0.94, route 0.93,
  origin 0.95, destination 0.93, explorer 0.92, ponte 0.94, itinerary 0.95, tip 0.94, privacy 0.95,
  about 0.94 performance, and 1 / 1 / 1 on every URL; all assertions passed.
- **Not done here:** submitting the sitemap in Google Search Console (runbook brand-switch step 7,
  after the cutover), the Astro site's `_headers`/`_redirects` and deploy (#23), the widget's
  real `src` (Miguel, runbook).

## D35: Cutover to the Astro site (2026-10-14, #23)
- **What:** the Astro site (`web/`, D28–D34) replaces the Jinja site on the Pages project
  `ondestaanocas` (https://pontonomada.pt, D19). `run`'s full path is now render → `export
  site-data` into `web/src/data` (config `site.data_dir`, git-ignored) → `site build` (the Astro
  site, below) → `site deploy` (`web/dist` + the review Function) → `record_full_path`. The Jinja
  build is no longer part of `run` and nothing deploys it: it stayed as `site build-jinja`
  (`website/__init__.py` `SiteBuilder` + `website/templates/`) only until **phase 2**, which
  deleted it on 2026-10-21 after a week live with no broken link reported by `site crawl`
  (below). The shared helpers in `website/__init__.py` (slugs, `is_public`,
  `public_deal_rows`, `deal_image_paths`) and the modules below stay.
- **`site build` (`website/astro.py`):** `npm ci` only when `web/node_modules` is missing or
  was installed from something else: a stamp in node_modules, `.escapadinha-npm-ci`, holds the
  lockfile's sha256 **and the Node version, platform and architecture** (`node -e`, e.g.
  `v22.11.0 linux x64`), since native packages such as esbuild's binary are installed per
  platform; an upgraded Node on the PC or a node_modules copied from another machine installs
  again (deleting node_modules deletes the stamp too);
  then `npm run build` with `SITE_DATA_DIR` set to the export's absolute path (a stray variable
  pointing at the fixtures can't be what gets built; the old `web/dist` is removed first, so a
  failed build never leaves the previous one for the deploy). The review Function's imports are
  checked first (`deploy.function_files`, a package import is a `BuildError`), as the deploy does.
  **Node commands (`website/node.py`):** one small module, imported by both the build and the
  deploy, finds `npm`/`npx`/`node` (on the PATH, `npm.cmd`/`node.exe` through PATHEXT on Windows,
  else `C:\Program Files\nodejs\`, for the PC's scheduled task), puts the tool's folder first on
  the PATH, and runs it (`node.run`). It also holds `web/` and `web/dist` (`node.web_dir`,
  `dist_dir`) and `BuildError`, so `cli.py` imports the error without the build's imports (PIL,
  site data). **One time budget:** `run`'s full path takes one deadline (`node.deadline()`,
  `FULL_PATH_SECONDS` = 20 min) when it starts, and every Node command after it (npm ci, `npm run
  build`, wrangler) gets what is left of it as its timeout. A command that hangs (or can't start,
  or finds no time left) is a `BuildError`/`DeployError` with the end of its output, never a raw
  `TimeoutExpired`; the run fails, `export_review_snapshot` still runs and the database is
  pushed. Why 20 min: the job has 45 (D25) and the lock 60 (D21); a full path normally needs
  under 2 (~18 s npm ci, ~8 s build, a deploy of the changed files), the collection before it
  takes ~2 and the snapshot + push after it under 1, so 20 leaves more than 20 minutes for the
  rest even when the collection is slow (a test keeps `FULL_PATH_SECONDS` ≤ the job's timeout −
  20 min). Replaced: separate timeouts of 15 min per npm command and 10 min for wrangler, which
  could add up to 40 min and let the job be killed before the push. `site build` and `site
  deploy` run on their own get a budget each. Then the pipeline adds what the web package can't:
  - **promotion images** (D27/D28 open question): for every promotion in `promotions.json`,
    the slides the contract names are converted from the rendered folder
    (`pipeline.deal_folder(..., pipeline.SLIDES)`: on a runner each slide is downloaded once,
    D25) into `web/dist/img/promos/<id>/` (`slide_NN.webp`, `thumb.webp`, `og.jpg`;
    `website/images.py`, shared with the Jinja build); a path that couldn't be written is
    printed. **Destination photos** are not copied: no page shows one yet (D30), the contract
    only carries the credit.
  - **`_redirects` and `_headers`** (`website/routing.py`, the rules of `redirects.py`):
    `X-Robots-Tag: noindex` on the legacy hosts and per-deployment URLs as before (D19); there
    were no other headers to keep. Redirects (301, never on a built page, never to a path the
    build doesn't serve, both with and without the trailing slash):
    every older path of a page whose path changed, by stable key in `site.paths` (`deal:<id>`,
    `route:<key>`, `destination:<code>` from D30, and now `origin:<code>`; the build records the
    current paths, so a later rename gets its 301); `/promos/<id>` short aliases; a promotion the
    contract no longer lists (expired more than `site.expired_promotions_days` ago: the Jinja
    site kept those pages forever, D15) → its route page; `/guias/<slug>/` → the reviewed tip or
    itinerary whose front matter has that `legacy_path` (D33), else the tips index `/dicas/`
    (also for a history `guide:<slug>` no content names); `site.redirects` from config (one that
    would hide a page is printed and left out). A removed route stays an honest 404 (D19).
    **Hardened after code review (2026-10-14):** (1) a rule whose target isn't a page of the
    build is left out *before* the 2000-rule limit counts (it used to be filtered after the
    cap, so dead rules could take live ones' places); one rule per source; (2) **no chains:** a
    rule whose target is itself a source (e.g. a `site.redirects` entry to a promotion path that
    now redirects) points at the final page, a loop is left out (both reported); (3) **no silent
    drop:** within 10 % of Cloudflare's limit `site build` prints a warning, above it the build
    fails (`BuildError`) naming the way out (a Bulk Redirect, or pruning `site.paths`), where it
    used to drop the newest rules; (4) **bounded history:** a promotion the contract no longer
    lists is folded into its route's `site.paths` entry (its old paths and `/promos/<id>`
    become old paths of the route page, where they redirect anyway) and its `deal:` key dropped:
    the history stops growing a key per expired promotion, no build looks those deals up again,
    and a later route rename takes them straight to the new page (tested); (5) **paths only
    once live:** `routing.write` stores the build's history as `site.paths.pending`; `deploy`
    makes it `site.paths` after a successful upload, or when it skips an unchanged site (the live
    site is that build). A failed deploy, or a run without Cloudflare keys, records no path that
    never went out (tested). The D30 destination paths the export records are unchanged.
- **`site deploy`:** uploads `web/dist` (absolute path) with wrangler **running in `web/`**, so
  it compiles `web/functions` directly; the temporary staging folder of D29 is gone. D29 had
  rejected `web/` because its `package.json` might trigger framework auto-detection (the D15
  failure); checked in wrangler 4.149.0's source: autoconfig runs only for `wrangler deploy` and
  `wrangler setup`, and `pages deploy` delegates to Workers only for an agent run on a project
  that doesn't exist and has no Functions, neither of which applies. The Function must still
  bundle without npm packages (`function_files` refuses a package import, so it never depends on
  `node_modules` being there). **A fixture build is refused** (any page with
  `<html data-fixture="true">`, D28), and so is a missing build. The deploy hash is the content
  hash of `web/dist` plus the Function's sources (unchanged → skipped); the build's own
  timestamps don't count: the footer's `Atualizado a <span …>…</span>` and the explorer data's
  `generated_at`.
- **Full-path fingerprint (`run_path`, D25) covers what the Astro site shows:** the `low_prices`
  component (the Jinja route pages' five) is replaced by **`site_data`**: the whole contract as
  the next build would read it, computed in memory at decide time with `site_data.build_export(...,
  new_links=False)` (stored links only, nothing written; ~0.1 s on the real data), minus what
  changes on every run but no page shows: `generated_at` and the run id in `meta.json` and the
  low-price files, each route's observation count, its last-seen time beyond the day, which only
  a dormant route page shows as a date (a test fails if a page starts reading one of those).
  They are listed in `site_data.PER_RUN` and dropped by `site_data.shown_digest`, next to the
  export that writes them, so a new per-run field is classified where it is defined (code
  review: they were in `run_path._shown`, far from the fields); a test exports twice with the
  same offers, one run apart, and fails on any difference `PER_RUN` doesn't list. The **code** component adds the web package's sources (`web/src`
  without `web/src/data`, `web/public`, `web/functions`, `astro.config.ts`, `package.json`,
  `package-lock.json`) and what the build reads from outside `web/` (`assets/logo-light.svg`,
  `assets/fonts/*.woff2`), so a reviewed article, a template or a dependency change takes the
  full path; `node_modules`, `dist` and the export don't count. Promotions, routes and the day
  stay. The first run after the merge takes the full path (the stored fingerprint has no
  `site_data`). **Cost:** the export carries every route's cheapest fresh offer, calendar and
  every low price, which move more often than the five low prices per route page did. Replaying
  the last 13 runs of the real database (2026-10-13/14) the site data changed between 7 of them,
  the old `low_prices` component in 1: about half of the runs will take the full path (+ npm ci
  from cache, ~8 s astro build, a deploy of the changed files) instead of about one a day.
  That's still within the Actions budget (D25: ~720 of 2000 min/month for the fast paths); if it
  isn't, the knob is `site_data.shown` (e.g. leave the calendar to the daily refresh), not the build.
  Rejected: hashing `web/src/data` after the previous export (a runner has none, CI keeps no
  files) and comparing built sites (that is the cost the fast path avoids).
  **Recorded from the export that went live** (code review, 2026-10-14): `record_full_path(ctx,
  conn, export)` takes the `site_data.Export` the full path wrote, built and deployed, and stores
  its `shown_digest` and its day (`Export.generated_at`); it no longer rebuilds the export at
  record time. A full path can take minutes (npm ci, build, deploy): an offer that stops being
  fresh, or a new Lisbon day, in between would otherwise be recorded as published while the site
  still shows the earlier state, and the next run would wrongly take the fast path (tested with
  an offer that goes stale between the export and the record).
- **CI:** `actions/setup-node` (Node 22, no `cache:`), and npm's download cache (`~/.npm`) in
  two steps: `actions/cache/restore` before the run (key: OS, Node 22, the web lockfile's hash;
  falls back to the newest cache of an older lockfile), `actions/cache/save` after it, only when
  the run wrote `npm_ci=true` to `$GITHUB_OUTPUT` (`cli._github_output`: a full path whose npm ci
  and build succeeded) and the restore missed the exact key. Why not setup-node's `cache: npm`
  (code review, 2026-10-14): its post step saves whenever the key missed, so a fast path (no npm
  at all) after a lockfile change would save a nearly empty `~/.npm` under the new key, and every
  later full path would "hit" it and download everything. The **restore still runs on every
  run**, fast paths included: the run only knows after detection whether it takes the full path,
  inside one `escapadinha run` (lock → pull → … → push, D21), and splitting that process around
  the decision is not worth it. The cost is the download of ~/.npm for this lockfile (~363
  packages, tens of MB compressed; a few seconds), about 1 % of a ~2-minute fast path; skipping
  it would make each full path download from the registry instead. The fast path never runs
  npm. Timeout unchanged (45 < 60 min lock). The PC task needs Node 22+ installed (it already
  did for wrangler).
- **CLI:** `site build` (Astro, prints pages per type, images, redirects, size), `site
  build-jinja` (legacy, never deployed), `site preview` (serves `web/dist`; `_redirects` not
  applied), `site deploy` (refuses fixtures), `site crawl`.
- **No old URL may 404 (`website/crawl.py`, `site crawl`):** `check_build` resolves a sitemap's
  URLs against a build the way Pages does (a `_redirects` rule wins over a file; a redirect must
  land on a served page, not on another rule), `check_live` asks the live site without following
  redirects (200, or 301 whose target answers 200; 302/308/404/5xx and chains are reported).
  `escapadinha site crawl --sitemap <url|file> [--base <host>] [--dist web/dist]` prints the count
  and every broken URL and exits 1 on any. `tests/test_crawl.py` built (until phase 2) the
  legacy Jinja site and the **real** Astro site (npm, `web/`, into a temporary folder) from one database, with a
  promotion that expired 40 days ago (its Jinja page stayed; the contract dropped it) and a
  reviewed Jinja guide, and crawls every page, sitemap URL and `_redirects` source of the old
  site: all resolve (skipped when `web/node_modules` is missing). On the real data the live
  sitemap's 363 URLs resolve on the real-data build (below). During the phase-2 week a daily
  Actions workflow (`crawl.yml`, 07:30 UTC) runs `site crawl` on the live site against the Jinja
  sitemap saved before the cutover (`docs/cutover/jinja-sitemap-2026-10-14.xml`); it goes with
  the Jinja code. The tests keep building the Jinja sitemap from the same database (it follows the
  data); the committed snapshot is for the live crawl only: it is the exact list search engines had
  on the day of the switch, and the daily job needs no database.
- **Real-data check (2026-10-14, a read-only copy of the database after run 33, nothing
  deployed):** export (no new links) 360 routes, 6 origins, 156 destinations, 0 promotions (none
  approved yet), 7 low prices. `site build`: **627 HTML pages** (360 route, 157 destination hubs
  + index, 7 origin + index, 96 ponte, home, explorer, `/roteiros/`, `/dicas/`, About, Privacy,
  404), `sitemap.xml` 528 URLs, 2 redirects (`/guias/voos-baratos-dicas` ±slash → `/dicas/`, the
  tip still a draft); **17.6 s with `npm ci`, 7.8 s without**; `web/dist` 31.2 MB in 644 files
  (route pages ~50–60 KB each with inlined CSS and logo). A rebuild with a newer export gave the
  same deploy hash (would be skipped). The live sitemap (https://pontonomada.pt/sitemap.xml, 363
  URLs) and the Jinja build's: all 363 resolve on that build (`site crawl --dist`).
  **Lighthouse** (`lhci` with a temporary config on the real build, mobile, median of 3;
  performance / accessibility / best practices / SEO): home 0.95/1/1/1, route
  `/voos/lisboa-londres/` 0.93/1/1/1, origin `/partidas/lisboa/` 0.93/1/1/1, hub
  `/destinos/londres/` 0.93/1/1/1, explorer 0.92/**0.96**/1/1, ponte
  `/pontes/1-dezembro-2026/porto/` 0.95/1/1/1; CLS 0 everywhere, FCP 2.4–2.7 s. The explorer's
  0.96 was `target-size`: with six origins its ponte links wrapped onto two rows with no gap
  (the fixtures have three). **Fixed (code review, 2026-10-14):** each origin link is an
  `inline-flex` target of at least 24 × 24 px (`min-h-6 min-w-6`) and wrapped rows get
  `gap-y-xs` (WCAG 2.5.8; a test checks the classes); re-measured on a fresh real-data build
  (same copy of the database, 627 pages): home 0.95, route 0.93, origin 0.93, hub 0.93,
  explorer 0.92, ponte 0.95 performance, and **1 / 1 / 1 accessibility / best practices / SEO on
  all six** (assertion: accessibility = 1); the fixture `npm run lhci` (12 URLs) passes too. No promotion page could be measured (none in the
  real data); the fixture runs of D28/D34 cover them, and the slide-strip CLS flake noted in D28
  is to be checked on the first real promotion.
- **Phase 2 (done 2026-10-21):** the `crawl` workflow ran daily from 2026-10-14 to 2026-10-20,
  every run "363 URLs: 363 ok (0 by a 301), 0 broken", and a local `site crawl --sitemap
  docs/cutover/jinja-sitemap-2026-10-14.xml` on 2026-10-21 gave the same. Deleted:
  `SiteBuilder`/`build_site` and their page dataclasses, `website/templates/`, `site
  build-jinja`, `.github/workflows/crawl.yml`, and what only the Jinja pages used
  (`presentation.LowPriceView`/`build_low_price_view`, `pipeline.shown_low_prices`/
  `route_low_prices`, config `site.low_prices_per_route` and `site.recent_expired`,
  `Context.site_dir`); the Astro route page's cap is `LOW_PRICES_PER_ROUTE` in
  `web/src/lib/routes.ts`. The Jinja-page tests went; their checks now run on the export:
  website and low-price links, a failed link retried (`test_brand_switch.py`,
  `test_website.py`, `test_site_data.py`), the slides a runner downloads (`test_actions.py`);
  `test_traceability.py` keeps the checker, the captions and the scenario (the Astro pages are
  traced against the export by `web/test/traceability.test.ts`, the export against the
  database by `test_site_data.py`). `test_crawl.py` no longer builds the Jinja site: it seeds
  the redirect history the Jinja builds left (`site.paths`) and crawls, on the real Astro
  build, the committed sitemap's URLs of the test database's routes and static pages plus an
  expired promotion, its short alias and a Jinja guide; another test checks the committed
  sitemap itself (363 URLs, static pages and `/voos/<slug>/` only). Crawling the whole
  committed sitemap on a test build is not possible: its 360 routes are the live database's.
  The slug helpers stay in `website/__init__.py` (moving them was not worth the churn), as do
  `images.py`, `routing.py`, `redirects.py`, `deploy.py`, `crawl.py`; the committed sitemap
  stays as the list of old URLs the redirects must keep serving (`site crawl` reads it).

## D36: Instagram publisher (2026-10-14, #24)
- **Media: JPEG slides on the public site.** Meta's content publishing API fetches images by URL
  and takes JPEG only, so `site build` writes every slide twice into `web/dist/img/promos/<id>/`:
  `slide_NN.webp` (what the pages show, D35) and `slide_NN.jpg` (quality 90, progressive, the
  slide's own 1080 × 1350). The JPEG paths come from `website.deal_jpeg_paths` (next to
  `deal_image_paths`, the one place for image paths); they are not in the contract, since no page
  shows them. Approved promotions are public (`website.is_public`), so an approval's next full
  path (which the approval itself triggers, D26) builds and deploys its JPEGs; the publisher
  never posts before they answer (below). ~5 slides × ~250 KB per promotion: well inside Pages'
  limits.
- **API: Instagram API with Instagram Login** (`graph.instagram.com`): no Facebook Page needed,
  the token belongs to the professional account, permissions `instagram_business_basic` (list
  the account's posts, for the duplicate check) and `instagram_business_content_publish`. The
  host comes from one map (`config.GRAPH_HOSTS`, read through `InstagramConfig.host`, keyed by
  `instagram.login`) and the version from `instagram.api_version` (`v23.0`); `Graph(http, api,
  token)` and `ensure_token(secret, api, …)` take the config itself, not loose host/version/
  refresh parameters. Facebook Login (`graph.facebook.com`, the account linked to a Page) is
  `login: facebook`: same endpoints and ids, and **no refresh**, so it needs a Page token that
  never expires (from a long-lived user token; the runbook says how); a 190 from Meta there is
  handled like any refused token (below). Secrets `INSTAGRAM_ACCESS_TOKEN`,
  `INSTAGRAM_ACCOUNT_ID` (`Secrets`, optional; `.env.example`, the workflow's env, `test_workflow`
  checks every `Secrets` field comes from Actions secrets). `posting.publishers.instagram:
  instagram` in config. **Without both secrets the channel is `instagram.Paused`**: due posts
  wait ("À espera do token: faltam …", no attempt counted, shown by `queue list` and the run
  log), expiry and rejection still cancel them. Not the dry run: that settles the post
  `published`, and the promotion would have lost its Instagram slot for good (code review).
  Setup for Miguel: `docs/runbooks/instagram.md` (pt-PT).
- **Publisher protocol (posting.py), extended:** `publish` may raise `PublishWait` (stays queued,
  **no attempt counted**, the reason in `last_error`) or `PublishCancel` (cancelled with the
  reason); any other exception is a failure counted against D32's `max_attempts`.
  `posting.attempt` turns a call into data (result / wait / cancel / error) so the post and the
  story ladders in `run_publish` read the same. `Published` gained `marks_published` (`run_publish`
  then calls `pipeline.mark_published`, the same writer as `deal published`, with actor
  `posting.publisher_actor(name)` = `instagram-publisher`: review event v1's `actor` is free text,
  so its schema is unchanged) and `story` (a story follows, `posting.StoryPublisher`, a
  runtime-checkable Protocol with `publish_story`). Story states are `posting.StoryStatus`
  (`pending`, `published`, `skipped`; the SQL CHECK is tested against it, like `CHANNELS`). The
  factory moved to `pipeline.publishers_for` (it needs the database and the object store for the
  token); `posting.publishers` is gone.
- **Flow** (`instagram.InstagramPublisher`, called by `run_publish` after D32's verdict, so only
  a due post whose price was verified within 6 h): (0) the caption: the one stored on the row at
  the first attempt (`posting_queue.caption`), else the rendered one, stored now; (1) HEAD every
  JPEG URL (`website.public_jpeg_urls` = `site.base_url` + `deal_jpeg_paths`; redirects followed,
  but the final URL must be https and answer 200, `instagram.image_problem`): otherwise wait ("As
  imagens ainda não estão no site …: espera pelo próximo deploy"), the normal case when an
  approval's slot comes before the full path deployed (the publish step runs before the path
  decision). **Bounded:** more than `instagram.images_wait_hours` (24) after the slot, each such
  run is a failure ("As imagens continuam sem estar no site mais de 24 h depois da hora
  marcada …"), so `max_attempts` cancels a post whose images never arrive (a broken deploy);
  (2) `content_publishing_limit`: fewer than 2 left (carousel + story) → wait; (3) the account's
  25 latest posts: one whose caption matches the stored caption (line by line, blank lines and
  outer spaces ignored) is this carousel already published by a run that died before recording
  it → adopted, never posted again; (4) one container per slide (`is_carousel_item`, at most 10;
  a single slide is a plain image post), **every child polled to FINISHED** (together, same
  backoff; one in ERROR/EXPIRED is a failure and the next attempt makes new children; still in
  progress → wait), then the CAROUSEL container with the caption; (5) its status polled
  (`status_code`) right away and after 2, 3, 5, 10, 15, 25 s (~1 min, injected sleeper):
  FINISHED → on; ERROR/EXPIRED → the container is forgotten and it is a failure (a new one next
  time); still IN_PROGRESS → wait, the container kept for the next run; (6) `media_publish`;
  (7) the permalink (failing to read it leaves the URL empty, the post is out). The resume of a
  kept container (`_reuse`: PUBLISHED / broken / go on) and its finish (`_finish`: poll,
  `media_publish`, record) are one code path for the carousel and the story. Then `run_publish`
  writes the `published` decision (`post_url` = permalink; without R2 it is applied at once, with
  R2 by the next run; a failure to write it is logged, never fails a post that is out), settles
  the row `published` (publisher `instagram`, `result_url`) and marks its story pending.
- **Story**, right after in the same run (`pipeline._run_stories`, every run for pending
  stories): a STORIES container of the cover JPEG (limit: 1 left), polled and published the same
  way. Its failure never touches the carousel: `story_attempts` count up to `max_attempts`, then
  `skipped`; `posting.story_verdict` (pure) skips it once the promotion expired or was rejected
  or 6 h (`max_check_age_hours`) passed since the carousel, since the cover shows a price.
- **Idempotency, schema v11** (`SCHEMA_VERSION` 11; `schema.sql`; migration 11 = eight `ALTER
  TABLE posting_queue ADD COLUMN`; the upgrade tested from the real v5/v7 schemas and from a v10
  database with a queued row): `container_id`, `media_id`, `story_status` (`StoryStatus`,
  CHECK), `story_container_id`, `story_media_id`, `story_attempts`, `story_note`, `caption`
  (added to v11 in code review; v11 never reached a released database). Each id is committed
  the moment Meta returns it (`db.save_post_progress`); a retry resumes from it (a stored
  `media_id` skips straight to the permalink; a stored container is reused unless
  ERROR/EXPIRED; a container that says PUBLISHED but whose post is not among the latest is
  cancelled with "confirma no Instagram", never republished). The caption check covers the case
  the database can't: a job killed after `media_publish` and before the push (D21), whose ids
  never reached R2. It compares the **first attempt's caption**, kept on the row, so a caption
  that renders differently later (a new photo credit, a hashtag) can't make a retry miss the
  carousel and post a second one (tested); the carousel itself is posted with that caption too.
  Only a killed job loses that stored caption with the rest; then the freshly rendered caption
  is compared, which is the same unless the text changed in between.
- **Errors** (`instagram.classify`, Meta's error reference): code 190/102 (token) **on any call**
  (container, status, publish, story, limit, refresh; with either login) → wait, no attempt
  counted, a pt-PT line in the run log and meta `instagram.token.problem` shown by `queue list`
  until a later call gets through (`instagram.token_state`, cleared by a successful post or
  refresh, or by a new secret); 4, 17, 32, 613, 80002 and subcode 2207042 (rate and publishing
  limits) → wait; 10 and 200–299 (permissions) → wait with the runbook; subcodes
  2207004/2207005/2207009/2207023/2207028 (image too large, format, aspect ratio, media type,
  carousel size) → cancel with a pt-PT reason; anything else (5xx, transient, unknown) →
  failure, retried. The list is to be checked against the first real errors. Messages never
  carry the token: `Graph` sends it as the `access_token` parameter and replaces it in any
  error text; transport errors are reported by type only (their text can hold the URL).
- **Token refresh** (`instagram.ensure_token`, every run with the secrets, before publishing, so
  a quiet week can't let it lapse): long-lived tokens last 60 days and can be refreshed once at
  least 24 h old (`GET graph.instagram.com/refresh_access_token?grant_type=ig_refresh_token`,
  answering `access_token` + `expires_in`). Meta `instagram.token` keeps the token's fingerprint
  (sha256, 12 hex), `first_seen`, `expires_at` (from the refresh answer), `refreshed_at`,
  `secret_outdated`, `problem`, never the token. Refresh when fewer than `instagram.refresh_days`
  (10) remain; a token of unknown expiry (a new secret: Instagram Login has no debug endpoint
  without the app secret) is refreshed once a day old, which tells its expiry. An expiry in the
  past → nothing posted (`instagram.Paused`: every due post waits), "O token do Instagram expirou
  a …". **Where the new token goes:** CI can't write GitHub secrets, so a new token string is
  written to the object store at `private/instagram/token.json` (R2 with keys, else
  `data/objects/`; never the database, which has daily backups, nor a log) with the
  fingerprints it replaces; **later runs use it** while the secret is still one it replaced, so
  publishing never stops because the secret is stale, and refresh it again in turn. Miguel is
  told in the run log and by `queue list` ("Token do Instagram renovado a …: atualiza o secret
  INSTAGRAM_ACCESS_TOKEN …"); `escapadinha instagram token` prints it on the PC (refused when
  `CI` or `GITHUB_ACTIONS` is set); once the secret matches, the notice goes. Rejected: printing
  the token in the run (Actions logs are kept), a GitHub token able to write secrets (a far
  wider credential than the problem needs), the database (backed up daily, copied to the PC).
- **Site:** `promotions.json` gained `post_url` (additive in v1, optional in the schema so older
  exports validate; only an `https://(www.)instagram.com/` URL, the publisher's permalink or one
  given by hand with `deal published --url`, else null). The promotion page shows **Ver no
  Instagram** with it (`[data-post-link]`; tested on the configured fixture build, which marks
  the live promotion published with a fake URL). The committed fixtures got `"post_url": null` by
  hand instead of `export fixtures`: regenerating from today's database would replace every
  fixture value the web tests pin (the real data moved since), for a field that is null there.
- **Not done here:** the first real post, which needs Miguel's token (runbook §5); the issue
  stays open until he confirms it.

## D37: Affiliate blocks for eSIM, insurance and activities (2026-10-14, #18)
- **Programmes** (checked 2026-10-14 in Travelpayouts, website Project 585209, already
  connected, no application needed): **eSIM = Yesim** (`https://yesim.tech`, 18 %, 90-day
  cookie, web and app purchases tracked; Airalo pays 12 % and tracks mobile web only, while most
  eSIMs are bought in the app); **activities = Tiqets** (`https://tiqets.com`, 3.5–8 %, 30 days,
  strong on European museums and attractions; Klook is Asia-focused); **insurance = none**: EKTA,
  the only connected insurance programme, stopped bookings on 2026-10-08 and is disabled on
  2026-10-14, and the alternatives Travelpayouts suggests (VisitorsCoverage, Insubuy) are for the
  US market. The insurance block ships unconfigured.
- **Configuration, never code:** `affiliate.programmes` in config.yaml maps each block programme
  (`esim`, `insurance`, `activities`: `config.PROGRAMMES`, the only names in code, since each is a
  component with its own copy) to `ProgrammeConfig`: `brand` (named in the copy), `url` (the
  brand's own https page; a `marker=` URL is refused at load, D19) and optional `destinations`
  (city code → a deeper page on the brand's site, for an itinerary of that city; empty today: the
  partner links API converts any page of a connected brand, but no city page was chosen, and
  guessing Tiqets' city URLs, which carry ids, would be inventing them). `null` = not configured.
  Connecting insurance later is a config change only: brand + url, and the next run's
  fingerprint (config.yaml is in it) takes the full path.
- **Which articles get links:** the MDX front matter lists the blocks the body uses,
  `affiliates: [esim, activities]` (zod enum in `content.ts`; the spec's "affiliate blocks" field
  of the itinerary template). The pipeline reads only that front matter (`articles.py`,
  `published` = the D33 gate: `reviewed: true`, test-only entries only for fixture data) and
  never parses the body: a body block whose programme the front matter does not list **fails the
  build** (`affiliateBlock` throws), so the two can't silently disagree in the direction that
  loses a link. Listed but unused costs one stored link, nothing else. Drafts get no link (the
  site never builds them; in the dev server their blocks render nothing and warn).
- **One gate, two readers:** `articles.py` re-implements the site's gate, so both are checked on
  the same cases, `web/test/fixtures/content-gate-cases.json` (the `review-rules.json` pattern):
  each case is a front matter as YAML text with whether it is refused, built from real data,
  built from fixture data, its key and its programmes. `web/test/content.test.ts` parses it with
  Astro's own front matter parser (`@astrojs/internal-helpers/frontmatter`, js-yaml) and the zod
  schemas + `isVisible` + `articleKey`; `test_affiliate_blocks.py` with `articles.load` /
  `published`. Python matches zod: YAML 1.2 booleans (a SafeLoader without YAML 1.1's
  `yes`/`no`/`on`/`off`: PyYAML would read `reviewed: yes` as true, Astro as a string the schema
  refuses), `reviewed`/`fixture` must be booleans, `affiliates` a list of known programmes;
  anything else raises `ArticleError` (the export stops, as the site build would). The article
  key (`<collection>/<file name>`) is `content.articleKey` on the site (both pages) and
  `Article.key` in Python, pinned by the same cases.
- **Links:** which pairs get one is decided in one place, `pipeline.block_targets` (published
  article × listed programme that config configures → the programme's page for the article);
  `pipeline.article_links` creates one per pair through `PartnerLinksClient` for the **website**
  Project (falls back like D19), **sub_id per article** (`roteiro-<slug>`, `dica-<slug>`: the
  dashboard shows what each article earns; the brand already tells the programmes apart), and
  the fixture export puts its placeholders on the same pairs. Stored in meta `site.article_links`
  (Project → `<programme>:<collection>/<slug>` → target, url, error), like D25's `site.links`: CI
  keeps no files, and `partner_links` is keyed by observation (with a foreign key and a 30-day
  prune), which an article is not. Each link remembers the page it was made for, so a new page
  in config gets a new link. **Pruned on every write:** only the current website Project's
  entries for the current pairs are kept, so an article back to draft or deleted, a programme
  dropped from its front matter or from config, or a Project switch forgets the old links (one
  that comes back gets a fresh link). **One API request per article**:
  `PartnerLinksClient.create` keys results by url, so two articles' links for the same brand
  page can't share a request (their sub_ids differ); an article's own programmes are different
  brands (the real API echoes `https://yesim.tech` and `https://tiqets.com` exactly, checked
  with the website Project). No per-run budget like D24's low prices: links are created once,
  for hand-written articles (tens, not thousands). **Retry:** a failure is stored with its
  reason and left out of the export; links are only created by `export site-data`, which runs
  in the full path, so it is retried by the next full path, exactly like the website's deal
  links. A failed link alone does not trigger one: the fast path's fingerprint
  (`site_data_digest`, `create=False`) reads stored links only, and a missing link changes
  nothing there. `_partner_links` now delegates to the shared `_tracked_links(ctx, channel,
  [(url, sub_id)])`.
- **Contract:** new file `affiliates.json` (additive in v1, like D31's pontes:
  `meta.files.affiliates` optional, the loader defaults to no programmes and no links):
  `programmes` (all three, `{brand}` or null) and `links` (`{article, programme, url}`, sorted).
  The block disclosure is `labels.json` `disclosure.affiliate` (optional, next to `site` and
  `post`; `presentation.BLOCK_DISCLOSURE`, "Publicidade: esta ligação é um link de afiliado. Se
  comprares através dela, podemos receber uma comissão, sem custo extra para ti.": the site's
  disclosure speaks of booking buttons, a block is not one). No prices; nothing per-run, so
  `shown_digest` (the full path's fingerprint) covers it unchanged. Fixture data links each
  test-only and reviewed article to `https://example.com/parceiro/<sub_id>` without reading
  stored links, and **only the test-only ones** (2026-10-15, #19: publishing the real articles
  changed the fixture export): the committed `affiliates.json` depends on the test content, never
  on which real articles are approved. The gate itself is unchanged (`articles.published`, the
  shared cases); in a fixture build a real article's blocks render nothing, with the build's
  warning, and the web tests check the warnings of the test itinerary only. The committed fixtures got `affiliates.json`, `meta.files.affiliates` and
  `disclosure.affiliate` **by hand** (D36's reason: regenerating would move every pinned value);
  `test_affiliate_blocks.py` checks the committed `affiliates.json` and the whole `labels.json`
  equal what `build_export(fixture=True)` writes for the repo's config and fixture content.
- **Site:** `<EsimBlock />`, `<InsuranceBlock />`, `<ActivitiesBlock />` (thin wrappers of
  `AffiliateBlock.astro`), passed by the itinerary and tip pages to `<Content components>`
  (`src/components/mdx-components.ts`), so authors write the tag without an import. MDX gives a
  component no way to know its article, so the page sets `Astro.locals.article` (`{key,
  affiliates}`; Astro shares one `locals` object across a page's render) before rendering the
  body; a block outside an article fails the build. `src/lib/affiliates.ts` `affiliateBlock`
  decides: programme not configured or no link yet → no block and a `console.warn` in the build
  log (`[affiliates] itineraries/x: insurance block not shown: no programme configured …`);
  otherwise the pt-PT copy (`BLOCK_COPY`, brand from the contract; feminine article, "da Yesim",
  "na Tiqets", as brands are in pt-PT), the link through `cta.partnerLink` (the booking buttons'
  https check and `CTA_REL`, `rel="sponsored nofollow noopener"`), `target="_blank"`, and the
  disclosure (a block without one throws), always in the same `<aside data-affiliate>` (tokens
  only). The test itinerary uses all three blocks; the fixture build shows eSIM and activities
  and no insurance, with the warning (both builds' logs are now handed to the tests); the
  configured build gives insurance a fake brand and link and shows it, and drops the activities
  link: configured but not created yet, nothing rendered and a warning.
- **Astro content cache:** `node_modules/.astro/data-store.json` is invalidated only when the text
  of `src/content.config.ts` changes, not `src/lib/content.ts` (found here: entries cached before
  `affiliates` existed came back without it). Every build now runs `astro build --force`, which
  clears that cache: `npm run build` (the pipeline's `site build`), `build:fixtures` and the web
  tests' builds (`test/build-site.ts`); `test_web_build.py` checks all three. A full re-read of
  the few MDX files costs nothing measurable.
- **Not done here:** an insurance programme (none usable for Portuguese residents yet); city
  pages in `destinations` (Miguel can add them, after checking the brand's URL); block usages in
  real articles: there is no itinerary draft in `web/src/content/itineraries/` yet (#19 writes
  them, with the blocks where they fit).

## D38: Telegram channel publisher (2026-10-15, #21)
- **What goes out:** for each approved promotion, one **photo message** in the public channel
  (`TELEGRAM_CHANNEL`), sent by a bot that is an admin of the channel allowed to post
  (`TELEGRAM_BOT_TOKEN`). Bot API `sendPhoto` (`https://api.telegram.org/bot<token>/sendPhoto`,
  the host only in `config.TELEGRAM_API`), form fields `chat_id` (= `TELEGRAM_CHANNEL`), `photo`
  (a URL Telegram fetches) and `caption`. Config `posting.publishers.telegram: telegram`;
  `PublisherName` gained `telegram` and the validator now says a real publisher (anything but
  `dry-run`) posts only to its own channel. **The channel secret is checked by the publisher
  factory** (`telegram.channel_problem`): an @handle (a Telegram username: 5–32 letters, digits
  or `_`, starting with a letter) or a numeric id; no guessing (`pontonomada`, a t.me link are
  refused). A malformed one **pauses Telegram** like a missing secret: due posts wait (no
  attempt counted, nothing sent) with "TELEGRAM_CHANNEL tem de ser o @handle do canal público …"
  as their reason, in the run log and as a `queue list` notice. Code review: a first version
  validated it when `Secrets` load, which stopped the whole run (collection, detection, the
  site) over an optional channel's typo; tested now that a run with a bad channel still
  collects and its Telegram post waits.
- **When:** D32 queues Telegram at the approval's application ("immediately") and that stays; the
  photo, though, is the cover slide's JPEG on the public site (`website.public_jpeg_urls(…)[0]`,
  the image D36 already deploys for Meta, so one image path serves both), and the publish step
  runs before the full path that deploys it. So the run that applies an approval finds the
  image missing and **waits** (no attempt counted), and the next run (≤ 2 h) sends it. Bounded
  like Instagram's: more than `telegram.images_wait_hours` (24) after the post was due, each
  such run is a failure, so `max_attempts` ends a post whose image never arrives. Rejected for
  now: uploading the rendered slide (multipart) to post in the approval's own run (a runner
  would download it from the output mirror, and two image paths would drift); a second publish
  step after the deploy (changes `run`'s order for one channel). Either can come later if 2 h
  matters.
- **One image check for both publishers:** the HEAD check moved from `instagram.image_problem`
  to `website.image_problem` (next to `public_jpeg_urls`: 200 required, redirects followed,
  https only) and the bounded wait to `posting.live_images(urls, check, due_at, now, wait)`
  (pure, the check injected; "As imagens ainda não estão no site … / continuam sem estar no site
  mais de 24 h depois da hora marcada"). Its failure is `posting.RetryableSendError`, the
  queue's "retried, attempt counted" signal by name (Instagram's `InstagramError` is one). The
  token redaction is one helper too (`posting.redact`, used by `instagram.Graph` and
  `telegram.BotApi`), and `instagram.Paused` builds on the new generic `posting.Paused`.
- **Text:** the post's `Message.text`, i.e. `captions.whatsapp_text` (D32: headline with the
  arrival airport, price, dates, found/checked times, the stored partner link and `DISCLOSURE`),
  plain text (no `parse_mode`, so nothing needs escaping; Telegram links the URL itself).
  Telegram's photo caption limit is 1024 characters counted in UTF-16 code units (an emoji is
  2): a longer text is **cancelled** with the reason, never cut, since cutting could drop the
  link or the disclosure. Today's texts are about 450.
- **Not "published":** the message returns `Published(url, marks_published=False)`. Instagram is
  the promotion's main channel (D36); a `published` promotion cancels its queued Instagram post
  (D32), and Telegram usually goes first. Its message id is stored on the row (`message_id`,
  schema v12: `SCHEMA_VERSION` 12, `schema.sql`, migration 12 = one `ALTER TABLE posting_queue
  ADD COLUMN message_id TEXT`; the upgrade tested from the real v5/v7 schemas and from a v11
  database with a published row) and its link (`https://t.me/<chat.username>/<message_id>`,
  from the answer's chat; none for a channel without a username) in `result_url`. **Where the
  link shows:** `queue list` (every queued post of the promotion lists the links of its posts
  already out: "Instagram deal 12 … · agendada · Telegram: https://t.me/…"), `queue list --all`
  (the row itself) and `deal check` (after the price, each channel's post: when it goes out, or
  how it went, with its link). Not on the promotion page: `post_url` is the Instagram permalink
  (contract v1, D36); a Telegram link there would need a contract field and is not asked for.
- **Never twice: a send record in the object store.** Telegram lets a bot neither list a
  channel's messages nor send with an idempotency key, so there is no Instagram-style "find the
  post by its caption". Instead, before the request, `posting/telegram/deal-<id>.json` (deal,
  observation, post, chat, `started_at`) is written to the object store, which is durable at
  once (R2, or `data/objects/`), unlike the database, which reaches R2 only at the end of the
  run (D21); after Telegram's answer the record gets `message_id`, `url`, `sent_at`, and the row
  `message_id`. Then:
  - Telegram **refused** (`ok: false`, any status) or the request **never reached it**
    (`ConnectError`, `ConnectTimeout`, `PoolTimeout`): nothing went out; the record is removed
    and the error classified (below).
  - **The answer was lost** (read timeout, protocol error, an answer that isn't the API's JSON,
    e.g. a proxy's 502/504 page): the message may be in the channel. The post is **cancelled**:
    "O Telegram não respondeu ao envio (…): a mensagem pode ter saído. Confirma no canal …: não
    é reenviada sozinha, para não sair repetida; se não saiu, `escapadinha queue retry <deal>
    telegram` volta a pô-la na fila." The record stays.
  - A later run finds a **record with a message id** (the run that sent it died before its
    database reached R2): the message is adopted (row `message_id`, `result_url`, settled
    `published`), not sent again. A **record without one** (the run died between the request and
    the answer): cancelled the same way, "Uma tentativa anterior (…) enviou a mensagem … sem
    guardar a resposta". A record whose observation differs from the deal's (a deal id reused
    after a lost database) is ignored.

  **The trade-off: at most once, with a way back.** A lost answer never resends by itself; a
  duplicate in a public channel would cost more, and a bot can't see the channel to tell.
  `queue list` lists every such send ("Envio ao Telegram por confirmar: deal N (…). Confirma no
  canal …", `telegram.unconfirmed`: records without a message id or a retry request) until
  Miguel acts. Having checked the channel and not found it, **`escapadinha queue retry <deal>
  telegram`** (`pipeline.retry_post`) puts it back: refused, with the reason, for another
  channel, a promotion no longer approved, no record ("não há nenhum envio ao Telegram por
  confirmar") or a record with a message id ("a mensagem do Telegram saiu (link): não há nada a
  repor"). Like a review decision (D26) the request is written to the store (the record gains
  `retry_requested_at`) and applied by the code that owns the database
  (`telegram.apply_retries`, first thing in `run_publish`; without R2 at once, so the CLI says
  "voltou à fila e sai na próxima execução"): a cancelled Telegram row whose reason names the
  retry command is queued again (`db.requeue_post`: attempts reset, its due time kept, so due
  now), and the send no longer stops at that record; any other cancellation (an expiry after
  the request) stands, and the request is idempotent (a lost database just requeues again).
  Rejected: retrying after a timeout (duplicates); `getUpdates` to see the bot's own channel
  posts (bots get no updates for their own messages, and a webhook or another consumer would
  take them); a database-only marker (lost with the database by a killed job, the very case it
  is for); the CLI writing the queue row itself (with R2 the run's database would overwrite it).
- **Errors** (`TelegramPublisher._signal`). The texts are the Bot API's: its own (source:
  tdlib/telegram-bot-api `telegram-bot-api/Client.cpp`, `Client::fail_query_with_error`, which
  maps WEBPAGE_CURL_FAILED → "Failed to get HTTP URL content", WEBPAGE_MEDIA_EMPTY → "Wrong type
  of the web page content", WC_CONVERT_URL_INVALID/EXTERNAL_URL_INVALID → "Wrong HTTP URL
  specified", "File generation failed" → "can't upload file by URL", prefixes "Bad Request:" /
  "Forbidden:" and turns an all-caps 403 into a 400) or MTProto error names passed through
  ("Bad Request: CHAT_WRITE_FORBIDDEN"; names and meanings from
  core.telegram.org/method/messages.sendMedia). The chat texts ("chat not found", "bot is not a
  member of the channel chat", "need administrator rights in the channel chat", "not enough
  rights to send photos to the chat", "bot was kicked from the channel chat") and "wrong file
  identifier/HTTP URL specified", "message caption is too long" are the Bot API's well-known
  answers elsewhere in that file, not re-verified line by line. Matched case-insensitively:
  - 429 → wait ("Limite de mensagens do Telegram (tenta daqui a N s) …", from
    `parameters.retry_after`), no attempt counted;
  - 401 (the token) and **a refused channel** (any 403; a 400 matching `CHANNEL_SETUP`: chat not
    found, not a member, kicked, not enough rights, need administrator rights,
    CHAT_WRITE_FORBIDDEN, CHAT_ADMIN_REQUIRED, CHAT_RESTRICTED, CHAT_SEND_PHOTOS/MEDIA_FORBIDDEN,
    CHANNEL_PRIVATE, CHANNEL_INVALID, PEER_ID_INVALID, USER_BANNED_IN_CHANNEL) → **wait**, no
    attempt counted, with a notice in meta `telegram.problem` ("O Telegram recusou o canal (…):
    confirma que o canal … existe e que o bot é administrador com permissão para publicar …;
    as publicações esperam."), shown by `queue list` until a message goes out. Code review: a
    first version cancelled here, so one setup mistake lost every approved promotion's post;
    now they wait for the fix (an expiry still cancels them, D32);
  - this message refused for good (`PERMANENT`: PHOTO_INVALID_DIMENSIONS, PHOTO_EXT_INVALID,
    IMAGE_PROCESS_FAILED, "wrong HTTP URL specified", MEDIA_CAPTION_TOO_LONG, "caption is too
    long") → **cancel** with "O Telegram recusou esta mensagem: <pt-PT why> (…)", no notice;
  - a photo Telegram couldn't fetch now (`TRANSIENT_PHOTO`: "failed to get HTTP URL content",
    "wrong type of the web page content", "wrong file identifier/HTTP URL specified",
    PHOTO_SAVE_FILE_INVALID ("Internal issues, try again later"), "can't upload file by URL")
    → failure, retried (the HEAD said it was live);
  - anything else (another 400, 5xx with the API's JSON) → failure, retried up to
    `posting.max_attempts` (5). The lists are to be checked against the first real errors.
- **The token** is part of the URL path. `BotApi` reports transport errors by type only (their
  text can hold the URL) with `raise … from None`, replaces the token in any text Telegram sends
  back (`posting.redact`), and never logs; it isn't stored anywhere but `.env` and the Actions
  secret (tested: logs, reasons, the whole database and every object in the store). httpx logs
  request URLs at INFO level; the pipeline configures no logging (so only warnings print), and
  must not turn INFO on for httpx.
- **One publisher registry:** `pipeline.PUBLISHERS` maps each publisher name to a
  `PublisherKind` (`build(PublisherSetup)`: the run's context, database, HTTP client, clock, log
  and sleeper; `notices(ctx, conn)` for `queue list`); `publishers_for` and
  `publisher_notices` read only it, and a test checks config's `PublisherName` against it. A new
  channel is a module, a registry entry and the name in `posting.CHANNELS`/`PublisherName`.
- **Without the secrets** the channel is `posting.Paused("telegram", …)`: due posts wait ("À
  espera do bot: faltam TELEGRAM_BOT_TOKEN e/ou TELEGRAM_CHANNEL …"), never settled by the dry
  run, which would lose them (D36). Secrets in `Secrets` (`telegram_bot_token`,
  `telegram_channel`, `telegram_configured`), `.env.example` and the workflow's env
  (`test_workflow`). Tests: the Bot API and the site mocked with respx (`tests/test_telegram.py`);
  test_posting and test_instagram put Telegram on the dry run (their subject is the queue and
  Instagram).
- **Not done here:** the first real message, which needs Miguel's bot and channel
  (`docs/runbooks/telegram.md` §5); the issue stays open until he confirms it.

## D39: Nonstop fares from the cache on nonstop-only routes (2026-10-15, #41)
- **The change:** a route that takes only nonstop flights both ways asks
  `aviasales/v3/prices_for_dates` with `direct=true`; any other route keeps the plain call. Same
  request count per run (1080 today). Recommendation 1 of
  `docs/research/2026-10-15-data-reliability.md`.
- **Why:** the cache returns one offer per (departure, return) pair, the cheapest. When that offer
  has a stop, the pair's nonstop fare never reaches us, and a nonstop-only route throws the offer
  away. 57 % of the rows stored on these routes (2165 of 3790) were discarded for a stop. In one
  call, LIS-PAR December went from 8 to 21 nonstop trips over the same 26 pairs (the nonstop
  fare 3–45 € dearer than the one with a stop). LIS-ROM December gave 13 nonstop trips, 10 of
  them not in the database. The evidence rests on two route-months; the first run with the
  change gives the real number.
- **Which routes:** `RouteRules.nonstop_only` = `direct_only` **or** `max_transfers == 0`. Both
  discard every offer with a stop (`RouteRules.allows`), and `pt.stops_rule` already reads them
  as "só diretos". The issue says "direct_only"; a route overridden to `max_transfers: 0` is the
  same case, so it asks the same way. Today that is every `europe` and `domestic` route (320 of
  360); `long_haul` (`max_transfers: 1`) keeps `direct=false` by omission (today's call).
- **One query, from the rules:** `collector.travelpayouts.request_params(origin, destination,
  month, rules, …)` builds it, and the rules are passed in, never a global (like the detector).
  `PriceSource.fetch` takes the route's `rules=` in place of `min_nights`/`max_nights`, so the
  collection (`runner.collect`), `pipeline.price_now` / `live_check` and the review snapshot's
  `live_check.query` all ask the same. That is what stops the false expiries: the recheck reads
  the run's prices, and a deal's nonstop fare no longer drops out of them as soon as a cheaper
  fare with a stop appears for those dates ("a viagem já não aparece …"). If the live check kept
  the plain call, it would refuse approvals the recheck accepts.
- **The review Function (D26, D29)** sends the snapshot's query as is, so it gets `direct=true`
  with no code change. Contract v1 stays: `live_check.query` already allowed extra string or
  integer values, and `direct` is the string `"true"` (like `one_way: "false"`; a JSON boolean
  would break the schema). Only the schema's description changed.
  `contract/review/v1/fixtures/live-check-cases.json` gained `queries`: route rules → the exact
  query. `tests/test_live_check_cases.py` checks `request_params` against it, and
  `web/test/review/live-check.test.ts` checks that `liveCheck` sends exactly that on the wire.
  `tests/test_review_events.py` checks that the collection's request, the approval's live
  check and the snapshot query are one query.
- **Observation model unchanged:** the `direct=true` items have the same shape (link with
  `search_date`, airline, flight number, airports, stop counts), `parse_response` is untouched,
  and every row still comes from a payload. The flag is not trusted: `RouteRules.allows` still
  drops any item with a stop. The run archive keeps each request's `params`, so a run says
  which way it asked; older runs lack `direct`.
- **Expected effects:** 2–3× the usable rows on direct-only routes, and the first run backfills
  about 7 found days on busy route-months. A daily low is the minimum over more nonstop rows, so
  a typical low can only fall or stay: discounts get smaller, never inflated. Stored rows with a
  stop stay in the database (never deleted, never usable on these routes).
- **Rejected:** both calls per route-month (doubles requests for rows we discard); a separate
  `direct` field in the snapshot (the query already carries it, and the Function must not
  rebuild the query); changing only the collection (the live check would disagree with the
  recheck).

## D40: Promotions wait for a mature typical low; the reviewer sees the baseline (2026-10-15, #42)
- **Why:** the data-reliability research (`docs/research/2026-10-15-data-reliability.md`,
  recommendations 2 and 3). With 4–6-day baselines, 7 of the first 11 deals were not 30 % below
  the typical low once more days were known, and every discount fell (by 7 points in the
  median): the selection effect of small samples, where a deal fires when a thin baseline
  happens to be high. 45 % of baseline days saw a single departure date, and those days are a
  high outlier (above 1.25× the month's median) 24 % of the time, against 8 %.
- **Rules** (config `detector`, `DetectorConfig`, passed into the pure detector like the rest):
  - **A daily low counts** only if that day's usable offers for the route-month (within the
    route's rules) have at least `min_dates_per_day` (2) different departure dates.
  - **Low prices and every typical low the site shows** (route pages' months, the low-price rows'
    `typical`, the explorer) need `min_baseline_days` (7, was 4) counted days: `is_mature`.
  - **Promotion candidates** need `min_baseline_days_promo` (10) counted days whose first and last
    are at least `min_baseline_span_days` (9) days apart: `is_mature_for_promotions`. Until then
    only a route's `price_cap_eur` makes a candidate (D3, unchanged); `detect` shows "warming up"
    with days/10 and the span.
  - Unchanged: `threshold` 0.30, `min_saving_eur` 15, `low_threshold` 0.15, the median, the
    90-day lookback, the freshness window. `min_baseline_days_promo ≥ min_baseline_days` is
    enforced, so the tiers still nest (every candidate is also a low price).
  - **The span is a guard, redundant at the defaults:** 10 different days always span at least 9.
    It stays a setting of its own (the research's weekday/weekend cycle) so lowering the day count
    can't drop it. No minimum of observations (two dates a day already means two rows a day) and
    no outlier trimming (the median resists one bad day, the dates rule removes most of them).
- **Replay** (read-only copy of `data/escapadinha.db`: `mode=ro`, copied into memory, migrated
  there; runs 19–57 as in the research, offers present at run r = rows with
  `run_id ≤ r ≤ last_run_id`; the script and its output are in the PR):

  | Rule | Candidates, runs 19–57 | Low prices at run 57 | Route-months mature for promotions |
  |---|---|---|---|
  | Before (4 days, every day counts) | 8 (3 hold ≥ 30 % against today's median, 7 ≥ 20 %) | 32 on 10 routes | 30 |
  | 7 days, every day counts | 0 | 5 on 2 routes (LIS-BCN, OPO-PAR) | 4 |
  | **D40** (2 dates a day; 7 / 10 spanning 9) | **0** | **0** | **0** (7 have ≥ 5 counted days) |

  The "before" rows reproduce the research (276 route-months with usable rows, 217 with a
  baseline day, 30 / 15 / 4 at ≥ 4 / 5 / 7 days; one-date days 161 of 356). Up to run 58, the same.
- **Cost (agreed in #42):** no promotions and, today, no low prices either (the research's "5 on
  2 routes" was the 7-day rule without the dates filter). Route pages say "ainda sem dados
  suficientes" until a month has 7 counted days. Busy route-months should qualify from about
  20–25 October, sooner with the nonstop fares of #41. The 6 deals waiting for review were
  detected under the old rules; the queue's re-evaluation (below) expires them (replayed on run 58).
  **Known temporary effect (review of M1, 2026-10-16):** a ponte page (D31) is `noindex`, and so
  out of the sitemap (D34), while it lists no low price; with none anywhere, every upcoming ponte
  page leaves the index until its origin's route-months mature, then comes back on the next full
  path. Left as is: an indexed page that says "no prices" is the thin page D31 keeps out of
  search, and the sitemap is generated from the built pages, so nothing else needs undoing.
- **The queue against today's typical low (review of M1, 2026-10-16).** A deal waiting for review
  (`new`, `rendered`: `db.AWAITING_REVIEW`) stores the typical low it was detected on, and the
  site and the captions show that `baseline_median` once it is approved. The 6 deals in the queue
  were detected on 4–6-day typical lows, so approving one would publish an immature "habitual".
  So every run, right after detection, `pipeline.run_reevaluate` judges each of them again with
  the detector's own rule against its month's **current** typical low and the route's current
  rules (`recheck.promotion_expiry`, pure: `detector.evaluate` on the deal's price, the
  baselines passed in): a typical low mature for promotions, `threshold` and `min_saving_eur`
  below it; the route's `price_cap_eur` keeps only the deals it made (rule `price_cap`), and only
  while the month is not mature. A deal that would not be detected now **expires**, like a
  recheck's expiry (pipeline-owned, D26: never an approve or reject event; the recheck's time and
  price stay; `EXPIRADO.txt` in a rendered folder), with a pt-PT reason: "preço habitual ainda
  sem dados suficientes (5 de 10 dias)" or "já não é promoção face ao preço habitual atual
  (101 €): 80 € fica 21% abaixo; são precisos 30% e 15 €". **Approved deals are untouched**: a
  human approved them on the figures the review showed, and the price recheck still judges them.
  - **Replay** (read-only copy of `data/escapadinha.db`, `mode=ro`, copied into memory and
    migrated there; latest run 58): all 6 expire with "preço habitual ainda sem dados
    suficientes": deals 4 (LIS-BCN, 6 of 10 days), 5 and 7 (LIS-FNC, 5), 9 (OPO-FNC, 0: none of
    its days saw two departure dates), 10 (LIS-ROM, 2) and 11 (LIS-BER, 3). Their current typical
    lows are lower than the stored ones (LIS-BCN 64.5 € vs 76 €, LIS-FNC 69 € vs 102 €, LIS-BER
    113 € vs 134 €): against them only deal 10 (90 € vs 156.5 €, 2 days) would still be 30 % off.
  - **Known effects:** an expired deal's observation stays a deal (`deal_observation_ids`), so
    the same offer is never proposed again even once its month matures; a new price for the same
    trip still can be. A deal that survives keeps the figures it was detected with (the typical
    low it was judged against, as above); a deal detected before D40 survives only once its
    month is mature and it still passes against the new typical low, which the replay says none
    of today's 6 would do soon (only deal 10 is 30 % below, on 2 days, departing 27 October).
  - Rejected: refreshing the stored typical low of the survivors on every run (the rendered slides
    and caption would disagree with the database, and the reviewer's figures would move under
    them); judging approved deals too (that would overrule a human decision on data the human
    saw).
- **The reviewer sees the baseline:** "−39% vs. mínimo habitual 99 € (10 dias em 12, de 54 € a
  110 €)": 10 daily lows over a 12-day window (span + 1), the cheapest and the dearest of them.
  At detection a deal stores `baseline_span_days` and the observation ids of those two daily lows
  (`baseline_lowest_obs_id`, `baseline_highest_obs_id`; schema v13: `SCHEMA_VERSION` 13,
  `schema.sql`, migration 13 = three `ALTER TABLE deals ADD COLUMN`, tested through every
  migration from v1, and from the real old schemas `tests/fixtures/schema_v5.sql` and
  `schema_v7.sql` with a deal row, against a fresh install: column types, defaults and foreign
  keys of `deals`, the old deal kept with NULLs). Ids, not prices: the prices are read from those
  observations (`pipeline.baseline_range`), so they trace to `price_observations.id` (D2).
  Deals detected before keep NULLs: no range was stored, and recomputing one would mix in later
  days. Rejected: computing the range when the snapshot is made (it would drift from the typical
  low the deal was judged against).
- **Review snapshot (contract v1) and both review pages:** each deal gets `baseline: {span_days,
  lowest_eur, lowest_observation_id, highest_eur, highest_observation_id}` or null.
  **Versioning:** the contract's shapes change only with a new version; this is an optional
  field, added within v1 like D29's `transfers`, because no reader can break. Strictly, the deal
  object has `additionalProperties: false`, so a new snapshot **fails the pre-D40 schema**: v1
  can take the field only because the Function doesn't validate the snapshot at run time (an
  older Function ignores the key) and a newer Function reading an older snapshot (key absent)
  shows the days only, as for null. Review of M1 (2026-10-16): kept as the minimal honest option
  (a v2 would need a second snapshot or a lock-step deploy for no gain), with the condition made
  explicit in CLAUDE.md and held by a test (`web/test/review/page.test.ts`: a snapshot with keys
  the schema refuses still renders and still takes a decision). A reader that validates the
  snapshot would need a v2. Events are unchanged. New check:
  `tests/test_review_events.py::untraced_prices` traces every price of a snapshot (the deal's
  observation, its stored typical low, the recheck price backed by a stored observation, the
  baseline's two observations), and `SNAPSHOT_PRICES` fails on a new `*_eur` field in the schema
  until it is taught there. On both pages each extreme price sits in a `<span data-obs="<id>">`
  inside the card (`data-deal`; the local page's card gained it). Tests:
  `web/test/review/page.test.ts` (with the field, null, and absent; snapshots validated with ajv)
  and, for the local page drawn by its script, a browser test in `tests/test_review.py`.
- **Site contract v1:** `meta.detector.min_dates_per_day` (optional, added within v1). The route
  page explains "ainda sem dados suficientes" with it (`routes.typicalLowRule`: "…pelo menos 7
  dias de dados num mês, contando só os dias com preços para 2 ou mais datas de partida…"; an
  older export without it gets the old sentence). Typical lows follow the new maturity through
  `detector.is_mature`; nothing new changes per run, and `config.yaml` is already code in
  `run_path.fingerprint`, so the first run with these rules takes the full path and publishes
  the emptier pages. **Committed fixtures not regenerated:** `export fixtures` on today's
  database gives 0 low prices and almost no typical low, which would drop the low-price states
  the web tests build from. They stay as exported at run 30 under the old rules (still valid:
  the field is optional, and their meta without it is the pre-D40 case the site handles).
  Regenerate them once baselines mature. **Review of M1 (2026-10-16):** without the field the
  fixture build never drew the D40 sentence, so `fixtures/meta.json` `detector` got
  `min_dates_per_day: 2` and `min_baseline_days: 7` **by hand** (additive, the values a
  regeneration writes, as in D34 and D37); `web/test/route-pages.test.ts` checks the sentence
  and "1 de 7 dias". The months inside are still the run-30 export, so a few typical lows rest
  on 4–6 days under a meta that asks for 7 (test data, never deployed). The full regeneration
  waits for mature baselines: #52, which also adds a check that every fixture typical low has
  `min_baseline_days` days.
- **Fixtures regenerated (#52, 2026-11-02):** `contract/site/v1/fixtures/` is now exactly what
  `escapadinha export fixtures` writes from a read-only copy of the bucket's database (generation
  549, export of run 1711, 2026-11-02 16:49 UTC); no hand edit is left (`meta.detector` from
  config, `demand` the real Eurostat figures, D45). Ten routes on three origins: 11 low prices
  (Lisboa 5, all Madeira; Porto 6, Paris and Milão; Faro none), every typical low on 7 to 24
  counted days next to months "ainda sem dados" (`test_committed_fixtures_have_only_mature_typical_lows`
  refuses a younger one), 2 live promotions (412 Porto → Milão, 408 Porto → Paris heading a D53
  group whose five other dates expired) and 27 expired pages, "Também visto" prices (D47) and a
  priced ponte (Carnaval 2027 from Porto). The web tests read their values off the new JSON
  (live 412, expired 397 Lisboa → Paris (Beauvais), LIS-PAR's months, OPO-MIL's low prices,
  the Paris hub ordered OPO then LIS), counts that grew with the data are computed from it, and
  each test keeps what it covered; a priced ponte page, D47's comparison prices and a real D53
  group on a route page are new. Lisboa now has one explorer destination, so the order by price
  is left to `web/test/explorer.test.ts`. The real data showed two gaps: the web traceability
  checker did not know `also_seen` prices (`web/test/trace.ts` now does, as the export guard
  already did) and route pages and destination hubs still drew one card per date (D53 addendum).
  Lighthouse measures `/promos/412-porto-milao/` and `/promos/397-lisboa-paris/`.
- **Tests:** detector (the dates rule, 10 days, the span, 7 days for low prices and the price-cap
  path, the extreme daily lows, the config's nesting); `run_detect` stores the range; the schema
  upgrade; the snapshot, the local page's JSON and card, the Function's card; the export (6
  counted days plus a one-date day: no typical low; 7: shown). Test histories now see two
  departure dates a day (`seed_history`, `test_traceability.history`, …), like real data.

## D41: A real 2-hourly schedule: a Cloudflare Worker dispatches the pipeline (2026-10-15, #43)
- **Why:** GitHub's `schedule` is best effort. The cron `17 */2 * * *` fired 9 times on
  10-14/15, 4.4–6.8 h apart (median 5.5 h; `docs/research/2026-10-15-data-reliability.md`,
  recommendation 5). The 2-hourly runs in the database came from the PC's Windows task, retired
  on 2026-10-15. The cadence stays 2 h: hourly would double the requests and the minutes for
  about 1.2× the usable offers per hour.
- **Trigger:** a Cloudflare Worker, `workers/scheduler/` (free plan). Its Cron Trigger
  `17 */2 * * *` (UTC, the old cron's minute) calls `POST https://api.github.com/repos/
  MiguelCorre/escapadinha/actions/workflows/pipeline.yml/dispatches` with `{"ref": "master",
  "inputs": {"full": "false"}}`: the workflow's only input, a routine run (`run_path` still
  decides fast or full, D25). Headers: `Authorization: Bearer <GITHUB_ACTIONS_TOKEN>`, `Accept:
  application/vnd.github+json`, `X-GitHub-Api-Version: 2022-11-28`, `User-Agent:
  pontonomada-scheduler`. Plain JavaScript (ES modules, `// @ts-check`), no npm dependency, no
  build step. `wrangler.toml` holds the cron, the vars (`GITHUB_REPOSITORY`, `WORKFLOW`, `REF`,
  `SKIP_IF_RUN_WITHIN_MINUTES`), `workers_dev = false` and `preview_urls = false` (no URL; there
  is no fetch handler), and Workers Logs (`observability`) for each tick's one line. Rejected:
  `repository_dispatch` (both of its types force the full path, D25); an external cron service
  (another account, another place for the token).
- **Token:** a fine-grained PAT for `MiguelCorre/escapadinha` only, with **Actions: Read and
  write** (dispatch, and read the workflow and its runs). It is stored only as the Worker secret
  `GITHUB_ACTIONS_TOKEN`: never a var, never in the repository, `.env` or the Actions secrets. It
  goes only into the Authorization header, and every log line and error message passes through
  `redact` (tested with the token echoed in GitHub's message, a network error's text and a run's
  fields). It is separate from the review Function's `GITHUB_DISPATCH_TOKEN` (Contents: write,
  for `repository_dispatch`, D29), so each token has only its own permission.
- **One tick, two windows** (`src/schedule.js` `tick`; pure, with fetch, clock and log injected):
  1. a workflow that isn't `active` (`gh workflow disable pipeline.yml`, the README's restore
     procedure) → skip;
  2. a `pipeline.yml` run **created** within the window, whatever its event, status or
     conclusion → skip, naming that run;
  3. otherwise → dispatch.

  The two reads are advice: if GitHub can't answer them, the tick dispatches anyway. A double run
  costs about 3 minutes, and the R2 lock and the `concurrency` group serialise it (D21, D25); a
  missed run costs 2 h of data. A refused or unanswered dispatch is logged with GitHub's status
  and message and throws, so Cloudflare records the invocation as failed.
- **No close double runs, and no gap.** `pipeline.yml` loses its `schedule`. GitHub's cron moves
  to a separate workflow, `pipeline-fallback.yml`, which only dispatches (with its own run's
  `GITHUB_TOKEN`, `permissions: actions: write`; `workflow_dispatch` is one of the events that
  token may start). So every run of `pipeline.yml` is a real run, which is what both windows
  count. Rejected: a skip gate inside `pipeline.yml`. A gated scheduled run still shows up as a
  successful run, so the Worker would count it and skip its own tick, which allows gaps of about
  4 h.
  - **Worker window: 45 min.** A run created in the last 45 min (a review decision's
    `repository_dispatch`, a manual run, the fallback) serves the tick. The longest gap a skip can
    leave is 45 + 120 = 165 min, below the 3 h warning, so a healthy schedule never warns. With
    60 min (the issue's example) a skip could leave exactly 3 h, and a minute of jitter would
    raise false warnings.
  - **Fallback: cron `47 */6 * * *`, window 180 min.** It dispatches only when no run started
    in the last 3 h, i.e. once the Worker has missed at least one tick; with a working Worker it
    never does. When it does dispatch, **the job fails on purpose** ("The fallback had to dispatch
    the pipeline, so the Cloudflare Worker missed its runs …"): GitHub e-mails a failed scheduled
    run, and that is the only alert that reaches Miguel without anyone reading logs. Every 6 h,
    not every 2 h: each check bills a minute, and a dead Worker is something to fix, not a mode
    to run in (GitHub's 2-hourly cron gave ~5.5 h anyway). Same code as the Worker
    (`src/fallback.js` → `tick`), Node 22, a sparse checkout of `workers/scheduler`. It also has
    `workflow_dispatch`, to check it by hand (it then only dispatches after 3 h without a run).
  - `tests/test_scheduler.py` keeps `Worker window + 120 min < RUN_GAP_WARNING ≤ fallback window`
    and the fallback's `WORKFLOW`/`REF` equal to the Worker's vars.
- **Visibility:** the Worker logs one line per tick: dispatched; skipped, with the run that served
  the tick; or why it failed. The run log warns when the previous collection started more than
  3 h before this run (`pipeline.late_run_warning`, `RUN_GAP_WARNING`; `fetch_runs`, scope
  `full`, any status; a live check is not a run), before the collection, and the run's summary
  repeats it: "Warning: the previous run (#57) started 5 h 07 min ago, more than 3 h: the
  2-hourly schedule missed a run. Check the scheduler Worker (docs/runbooks/agendamento.md)." The
  same 3 h as the review page's "A fila tem mais de 3 h" (D29).
- **Deploy:** by hand from the PC, in `workers/scheduler`: `npx --yes wrangler@4.149.0 login`,
  `deploy`, then `secret put GITHUB_ACTIONS_TOKEN` (runbook `docs/runbooks/agendamento.md`). The
  version is the one pinned for the site (`site.wrangler_version`). Review of M1 (2026-10-16): that
  config value is the only source; the version was written in five places (the Worker's
  `package.json`, its `wrangler.toml` comments, CLAUDE.md, the README and the runbook), so
  `tests/test_scheduler.py` now checks every `wrangler@<version>` in the tracked files, and
  `SiteConfig`'s default, against it; `wrangler.toml` and CLAUDE.md say `npm run deploy`, and the
  README and the runbook keep the full commands Miguel copies. No CI job: the pipeline's `CLOUDFLARE_API_TOKEN` is "Cloudflare Pages: Edit"
  only (D15), and a Worker deploy needs "Workers Scripts: Edit". Widening the token that every
  run carries, for a Worker that almost never changes, is the wrong trade. `wrangler deploy
  --dry-run` bundles it: 6 KiB, no `node:` import (checked 2026-10-15, nothing deployed).
- **Tests:** `node --test` in `workers/scheduler`, 26 tests: the request (URL, body, headers),
  the reads before it, the skip rules, a disabled workflow, failed reads, a refused or unanswered
  dispatch, the token never in a log line or error, the Worker entry (the scheduled time as
  `now`, a failure rejects), the fallback's exit codes. `uv run pytest` runs them too
  (`test_scheduler.py`, skipped without Node), next to the config checks above and the warning's
  tests (`test_scheduler.py`, `test_actions.py` through `run`).
- **Actions minutes** (private repo, GitHub Free: 2000 Linux min/month; **each job is rounded up
  to the whole minute**). Measured with `gh run list` and the jobs API over 10-13..15:
  - **Pipeline:** 19 runs, 1.7–6.2 min of wall time (median 2.3), billed 2–7 min, **3.2 on
    average**, each asking 1,080 route-months. 12 such runs a day would be 12 × 3.2 × 30 ≈ 1150.
    With D42 (review of M1, 2026-10-16) a day has **one pass** of 2,160 requests (+2 min at the
    550/min cap: ~4.3 min of wall time, **~5 billed**) and **11 regular runs** of 717 (−0.7 min,
    about a third shorter: **~2.2 billed**, most under 2 min of wall time): 5 + 11 × 2.2 ≈ 29 a
    day ≈ **880**, plus about one review-triggered run a day (a full path, ≈ 100): **~1,000**.
  - **Fallback:** ≤ 4 checks a day × 1 min ≈ **≤ 120**. GitHub ran about 5 of the 12 daily
    2-hourly crons, so probably ~60.
  - **Crawl** (`crawl.yml`, daily during the cutover week, deleted in #23 phase 2): 3 min a day,
    ~90 while it lasts.
  - **Web CI** (pull requests touching `web/`, Lighthouse included): **7–10 min a run**. There were
    11 runs in the last two days (76 min), which is ~1100 a month at this development pace and
    ~270 at one a day.
  - **Total ≈ 1,200 + Web CI: within 2000 only while Web CI stays under ~800 a month** (about
    three web PRs a day). The 5.5-hourly cron used ~400 a month for the pipeline; a real 2 h with
    the daily pass is about 2.5 times that. Past the allowance, GitHub Free without a payment
    method (or with the default $0 budget) **stops Actions in private repositories until the
    month ends, and the pipeline with it**. Knobs, cheapest first:
    1. keep the regular runs under 2 min of wall time (each one over bills 3 instead of 2; D42's
       717 requests bring most of them there);
    2. drop the ticks at 02:17 and 04:17 UTC (`17 0,6-22/2 * * *`; nights are quiet, research §4),
       −130;
    3. Lighthouse in Web CI only when pages change;
    4. a spending budget or GitHub Pro (3000).

    None is applied here. Watch *Settings → Billing and licensing → Usage*.
- **Miguel's steps** (`docs/runbooks/agendamento.md`): create the fine-grained token
  (`escapadinha` only, Actions: Read and write), deploy the Worker, store the token as its
  secret, then check two consecutive dispatched runs about 2 h apart
  (`gh run list --workflow pipeline.yml --event workflow_dispatch`). #43 closes after that.

## D42: Far months and never-seen routes once a day (2026-10-16, #44)
- **The change:** a collection run is either **the day's pass** or a **regular run**. The day's
  pass is the first run at or after `collector.daily_pass_hour` (6, Lisbon) of each Lisbon day,
  or any run when no pass was ever recorded. It asks every active route for
  `collector.daily_months_ahead` (6) departure months. A regular run asks only the routes that
  have returned a price (`last_observed_at` set), for `months_ahead` (3) months. Recommendations
  4 and 7 of `docs/research/2026-10-15-data-reliability.md`.
- **Why the far months:** a typical low is per departure month and looks back 90 days. Without
  months 4–6, Christmas/New Year, Carnaval (2027-02-09) and Easter (2027-03-28) start with about
  7 days of history when they enter the 3-month window; with them, 30–45 days. Far months are
  thin (LIS-BCN: 10 / 2 / 2 offers for Jan / Feb / Mar against 24 for November), and the cache
  keeps a found day for about 7 days, so one pass a day misses only the offers replaced within
  the same day.
- **Why never-seen routes once a day:** 121 of the 360 active routes had never returned a price in
  57 runs, 34 % of every run's requests, and dormancy waits 30 days (D23). Such a route is now
  probed once a day until its first price, then asked on every run like any other.
- **Requests per day** (12 runs, 360 active routes, 121 never seen): before, 360 × 3 × 12 =
  **12,960**. After, the pass 360 × 6 = 2,160 plus 11 regular runs × 239 × 3 = 7,887: **10,047**
  (−2,913, −22 %), plus one request per run for each open promotion in a far month. The schedule
  is the Worker's 2 h (D41; GitHub's cron, which gave ~5 runs a day, only backs it up now).
  Break-even is 4 runs a day (4,320 → 4,311), the fallback's cadence if the Worker is down;
  below that the pass costs more than it saves. Once those 121 routes are dormant (30 days
  after the 2026-10-13 discovery) the saving is gone and the far months cost their own 717
  requests a day: 239 × 3 × 12 = 8,604 → 9,321 (+8 %), still under today's 12,960. The pass
  makes twice today's requests per run (2,160, about 4 min under the 550/min cap); a regular run
  a third fewer (717 instead of 1,080). In Actions minutes (D41): one pass of ~5 billed and 11
  regular runs of ~2.2, ~1,000 a month with the review-triggered runs.
- **One place decides:** `collector/plan.py` (pure): `daily_pass_due(last, now, hour)` (Lisbon
  days through `i18n_pt.LISBON`, the clock passed in) and `plan(routes, today=, daily=, …)` →
  `Plan` (tasks in request order, `waiting` never-seen routes, `n_far_deal_months`), and where
  the far months start, `first_far_month` (month `months_ahead` + 1, also what
  `pipeline.latest_offers` reads from the pass; one function since the review of M1).
  `runner.collect` runs a `Plan`; `pipeline.run_collect(ctx, conn, now=)` builds it and records
  the pass in meta `collector.daily_pass` = `{"day", "run"}` (CI keeps no files, D25), unless
  every request failed, so the next run is the pass again. It works at any cadence (the Worker's
  2 h, D41, or the fallback's 6 h while the Worker is down): "the first run after 06:00" happens
  every day.
- **Open promotions in a far month** are asked on every run (only their route-month), so the
  recheck still judges every open promotion on every run against prices asked for its month
  (D13). Without it a regular run would expire a far-month promotion for "a viagem já não
  aparece" (the run has other prices for the route, not that month), and a due post needs a check
  under `posting.max_check_age_hours` (D32).
- **The site shows the newest prices of each route-month:** the latest run's, and for the months
  after the regular window, the latest pass's or newer (`pipeline.latest_offers` →
  `db.newest_observations`), for the calendar, the cheapest offer and the low prices in the export. The
  rules (freshness, typical lows, tiers) are unchanged. Reading only the latest run would show
  far months for one run a day and drop them at the next: two changes of the site data a day,
  each a full path (D25) for nothing. Detection stays on the run's own offers (D18): far-month
  candidates come from the pass, and the low-price link budget stays per run.
- **Dormancy unchanged (D23):** 30 days without a price. A run only judges routes it asked for
  (`routes.mark_dormant(spare=)`): a never-seen route that a discovery reactivates is probed by
  the next daily pass, not put back to sleep by a run that skipped it.
- **Run log:** `collect` and the Actions summary say which pass ran and its request count, e.g.
  `daily pass: months 1–6 of 360 routes · 2160 requests` and `regular pass: months 1–3 of 239
  routes + 1 far month of open promotions; 121 never-seen routes wait for the daily pass · 718
  requests`.
- **A missed pass warns (review of M1, 2026-10-16):** after the collection, the run log and the
  Actions summary warn when the last recorded pass (meta `collector.daily_pass`, its run's
  `started_at`) started more than 30 h before (`pipeline.missed_daily_pass_warning`,
  `DAILY_PASS_WARNING`): "Warning: the last daily pass (#57, 2026-10-15) started 30 h 05 min ago,
  more than 30 h: months 4–6 and the never-seen routes were not asked since. A pass where every
  request failed is not recorded: check the runs after 06:00 Lisbon (D42)." Passes are about
  24 h apart (26 h when the 06:00 run is late, 25 h across the autumn clock change), so 30 h
  means a Lisbon day went by without one; checked after the collection, a run that is the pass
  never warns. No recorded pass, no warning (the next run is the pass). Like D41's late-run
  warning, it only shows in the log and the summary.
- **Rejected:** months 4–6 on every run (+1,080 requests on each of 12 runs; Actions minutes near
  the 2,000 free ones); a separate cron for the pass (GitHub's cron drifts by hours; the first
  run after a Lisbon hour needs nothing new); rechecking far-month promotions only on the pass (a
  due post would wait up to a day); a `fetch_runs` column for the pass (meta is the bookkeeping
  place, and only the latest pass matters).

## D43: Baggage and agency from the Aviasales GraphQL API (2026-10-16, #46)
- **What:** after detection, every run asks the Aviasales GraphQL Flights Data API
  (`POST https://api.travelpayouts.com/graphql/v1/query`, header `X-Access-Token`, the same
  token, the same 7-day cache of searches as the REST prices, the Data API's terms, 60 requests
  a minute: `X-Rate-Limit: 60`) about its promotion candidates and low prices, one
  `prices_round_trip` query per (route, departure, return), and stores on the matched
  observation (`price_observations`, schema v14: `SCHEMA_VERSION` 14, `schema.sql`, migration
  14 = four nullable ALTERs, upgrade tested from the real v5/v7 schemas and from a v13 database
  with an offer) `with_baggage`, `baggage_code` (`0PC` = no checked bag, `1PC20` = one 20 kg
  bag), `gate` (the selling agency) and `found_at` (the exact UTC time a traveller found the
  price; the REST link only gives the day). Captions, the WhatsApp text, the slides (price block
  and the details row), promotion pages and low-price rows print the baggage line, "só bagagem
  de mão" / "com mala de porão incluída" (`i18n_pt.BAGGAGE`, `format.baggageText`), **only when
  it is known**; the review snapshot and both queue pages show it and the agency (`gate` never
  reaches a post or the site: the reviewer's context, not a traveller's). Research:
  `docs/research/2026-10-15-more-data-and-site-ideas.md` §A1 and ticket T1.
- **Never guessed (the rule):** the four fields come only from `collector/graphql.py`'s pure
  `match`; no row → all null → nothing printed (no "sem bagagem" by default); rows that disagree
  on a field → that field null. Prices are never touched (`db.set_enrichment` updates the four
  columns and nothing else; `test_enrich` compares every price before and after). The GraphQL
  API is **not a price source**: nothing it returns is stored as an observation (no new price
  string anywhere, `tests/test_traceability.py` and `web/test/traceability.test.ts` unchanged).
- **How an offer is matched (from the probe of 2026-10-15, LIS-PAR Nov 2026, 400 rows):** the
  ticket's draft said "same airline, dates and price (± 0.01 €)". The probe showed that would
  match nothing: the REST API **rounds prices to the euro** (GraphQL `value` 92.5 → REST `price`
  93, the link's `expected_price=93`), and the REST `airline` can differ from the GraphQL
  `main_airline` (MW vs FR for the same ticket). What both carry identically is the `t=` token of
  the link (`/search/LIS1011PAR12111?t=FR1794324300…_3c1739…_8657`; GraphQL `ticket_link` is the
  same path without `/search`): the ticket, the search and the agency price. So the match is **by
  that token** when the observation has a link (the exact cached offer), and only without one
  by airline, local trip dates (from the link, like the collector) and a value that matches to
  the cent or rounds (half up) to a whole-euro price. The query asks a window of a day around
  the stored local dates (`depart_date_min/max`, `return_date_min/max`: the API's timestamps can
  sit on the UTC day; GraphQL's `return_at` is not the REST one), `direct: true` only for routes
  with `direct_only`, `grouping: NONE`, `sorting: VALUE_ASC`, one page of `paging.limit` 400 (the
  API's maximum: "limit must be equal or less than 400"), `currency: eur`, `market: pt`. No
  `trip_duration` filter: the dates already pin the trip and the API counts durations its own way.
- **Budget (D23's Actions minutes):** not the bulk collector (360 routes × 1 query at 60/min is
  6 min a run, 12 runs a day: over the free minutes). `pipeline.enrich_targets` orders the run's
  open deals' observations first, then each route's low prices by discount, drops offers already
  matched (`found_at` set), and `enrich_offers` makes at most `collector.enrich_per_run` (60)
  queries, one per trip, under `collector.graphql_requests_per_minute` (55) with the same
  thread-safe `RateLimiter` and `collector.workers`: at most about a minute a run. Unmatched
  offers are asked again next run while they stay among the run's candidates and biggest
  discounts; low prices beyond the budget stay unknown (no line) until a run reaches them.
- **Archive and run rows (D18):** the answers (variables without the token + verbatim payload)
  go to `archive/runs/<id>.json.gz` under their own `fetch_runs` row (source
  `travelpayouts-graphql`, scope `enrich`, `n_requests` queries, `n_observations` rows returned,
  `n_new` offers matched), so `latest_completed_run_id` (scope `full`) and "the run's prices"
  are untouched. A failed query (a 429 after the retries, a GraphQL error, a transport error)
  is listed in the run's error and the collection run goes on: enrichment never fails `run`
  (`EnrichSummary.errors`, the step summary line "Enrichment: N GraphQL requests, M of K offers
  matched"). A 429 or 5xx waits `X-Rate-Limit-Reset`, else `Retry-After`, else a minute, up to
  `max_attempts` (3). Without the token the step is skipped with the reason.
- **Contracts, additive within v1:** `contract/site/v1` offers gain `baggage` (boolean or null,
  optional; `defs.schema.json#/$defs/baggage`) and `low-prices/<ORIGIN>.json` a 13th column
  `baggage` (`cols` const, `minItems` 13; rows are read by position, so a trailing column is
  additive); the committed fixtures were edited by hand with `null` everywhere (no run of the
  enrichment on the fixture database). The review snapshot gains optional `gate`, `with_baggage`
  and `baggage` (the pt-PT line). `site_data.PER_RUN` is unchanged: a baggage value that
  appears is a change the site should show (full path), not bookkeeping.
- **Where:** `collector/graphql.py` (`GraphQLClient`, `parse_response`, `Offer`, `match` →
  `Match`), `pipeline.graphql_client` / `enrich_targets` / `run_enrich` / `enrich_offers`,
  `escapadinha enrich [--run-id]`, `run` after `detect` and before `publish_due`, `Observation`'s
  four fields, `db.set_enrichment`, `presentation.DealView.baggage_line` / `gate` and
  `LowPriceView.baggage_line`, `captions._detail_lines` ("🧳 …"), `_ui.price_block` (`.pb-bag`)
  and slide 2's "Bagagem" row, `site_data._offer` / `_low_row`, `web/src/lib/format.ts`
  `baggageText`, `promotion.ts` / `low-prices.ts` views, `promos/[slug].astro` "Bagagem" row,
  `review_snapshot`, `web.py` + `review.html.j2`, the Function's `page.ts` ("Bagagem", "Agência").
  Tests: `tests/test_graphql.py` (the probe's real row shape, the limiter under 8 workers, 429),
  `tests/test_enrich.py`, captions, site data, `web/test` (format, explorer rows, queue page).
- **Not done here:** Miguel's check on a real promotion that the line matches what Aviasales
  shows (the issue's "Ações do Miguel"); `direct=true` on the REST collector (#41) would make the
  REST row the nonstop fare the page shows, which helps the match on routes with stops.

## D44: Confidence, new low and lead time on top of the maturity gate; a committed backtest (2026-10-18, #47)
- **Why (D3 and D24 revised):** the more-data research (`docs/research/2026-10-15-more-data-and-site-ideas.md`
  §1 and §3) showed that once a month is mature the −30 % and 15 € rule still flags "good days":
  the daily lows of a mature route-month spread with a CV of about 0,20 and the cheapest day of a
  month sits about 22 % below its median, so a −30 % day is roughly a one-in-ten day. D40 removed
  the small-sample bias; it did not change that. The research asked for three pure rules on top
  and for a committed replay so thresholds stay measured. Report:
  `docs/research/2026-10-18-detector-backtest.md`.
- **The backtest** (`src/escapadinha/backtest.py`, `scripts/backtest_detector.py`): replays the
  detector run by run on a copy of the database (opened `mode=ro`, copied into memory and migrated
  there: the file is never written) with one `DetectorConfig` per rule set, judging each
  candidate by the pipeline's own `recheck` at the runs of the next 24 h and in hindsight against
  the route-month's typical low from everything stored (its own found day left out). Reports
  candidates per day, low prices, expiries, new lows, confidence, per route kind; `--state` the
  typical low of every route-month with and without the lead-time filter. Same presence
  approximation as D40's replay (`run_id ≤ r ≤ last_run_id`). The `data-reliability` preset
  reproduces the research's table exactly (8 / 0 / 5 / 3 / 3 candidates over runs 19–57).
- **Rules** (config `detector`, `DetectorConfig`, all pure in `detector.py`, `now` and the
  route's rules passed in as before):
  - **Confidence** (`confidence(base, cfg)` → `low | medium | high`, `CONFIDENCE_LEVELS`):
    `low` below `is_mature` (D40's 7 counted days), `high` with at least
    `confidence.high_days` (14) daily lows whose coefficient of variation (`Baseline.cv`, sample
    standard deviation over the mean) is at most `confidence.high_max_cv` (0,25), `medium` in
    between. Low prices need `low_confidence` (`medium`, the D40 behaviour; `high` is the
    stricter option). The site's typical lows keep `is_mature`.
  - **New low** (`require_new_low`, default true; `new_low_margin` 0,05): a promotion candidate
    must also be at most `(1 − margin) × Baseline.min_low.price`, the cheapest eligible offer of
    the baseline window, **every day counted or not** ("cheaper than anything we have seen for
    the route-month in 90 days"). `Decision.new_low` carries the answer whether or not the rule is
    on (None without a window), so a price-cap deal has the flag too. Backtest: on the only gate
    with candidates (pre-D40), 27 → 16 candidates and 56 % → 75 % of them still a promotion today;
    every domestic candidate but one dropped (0 of 6 held).
  - **Lead time** (`baseline_min_lead_days`, 7): the baseline takes only offers with
    `detector.lead_days` (found day → departure) of at least that many days; a last-minute
    candidate is still judged against the month's typical low. Backtest: changes 12 October
    route-months (nine down, three up, median −4 %), −10 % low prices, no hindsight gain yet;
    shipped as the ticket proposed, flagged in the report as the threshold with the weakest
    evidence (0 is a one-line change).
  - `Baseline` also gains `median_lead_days`. `recheck.promotion_expiry` (the queue's
    re-evaluation, D40) inherits the new-low rule through `evaluate`: a deal undercut since
    detection expires with "já não é um novo mínimo: entretanto vimos 49 € para este mês, e 51 €
    teria de ficar 5% abaixo disso".
- **Stored and shown:** a deal stores `confidence` and `new_low` at detection (schema v15:
  `SCHEMA_VERSION` 15, `schema.sql`, migration 15 = two nullable ALTERs; upgrades tested from the
  real v5/v7 schemas; older deals keep NULLs). The review snapshot gains optional `confidence`
  (enum or null) and `new_low` (boolean or null), additive within contract v1 under D40's
  condition (the Function never validates the snapshot; a snapshot without them renders as
  before: `web/test/review/page.test.ts`). Both review pages append "· confiança média · novo
  mínimo" to the discount line (`review.CONFIDENCE_PT`, ported to `rules.ts` and checked on both
  sides through `contract/review/v1/fixtures/review-rules.json` `confidence_pt`); `deal check`
  prints them; `detect` and `stats` print the confidence (and the CV).
- **What posts claim:** captions, the WhatsApp text (which now carries the same claim line as the
  caption) and the slides' price block say "−x %" only through `DealView.claimed_discount`:
  medium or high confidence. Otherwise a new low says "o preço mais baixo que vimos nesta rota
  para partidas em novembro" (`DealView.new_low_line`; the slide tag "novo mínimo"), and a deal
  that is neither makes no claim. A deal detected before D44 (confidence NULL) makes no
  percentage claim either: honest by default. The reviewer still sees the raw `discount_pct`.
- **Values are Miguel's to choose** (the issue's "Ações do Miguel"): the report's §5 lists the
  proposal, the alternatives and what each costs today. Rejected here: estimating a seasonal
  fallback for thin months (more-data §3.5; measured gain unknown, and nothing in the backtest
  needed it), confidence on the site's route pages (the research's point 1 second half; the
  export is unchanged, a follow-up once months reach `high`), and judging candidates against the
  run archives instead of the presence approximation (cost without a question it would answer
  yet).
- **Tests:** detector (CV, floor and lead stats; the levels and `at_least`; `low_confidence`;
  a −30 % day that is not a new low is no candidate, a new low below −30 % is; the margin; the
  flag without a window and on a price cap; the lead filter and a last-minute candidate; the
  config's nesting), recheck (the new-low expiry reason), captions and WhatsApp (the claim only
  at medium or high, the new-low line alone at low, nothing otherwise), `run_detect` stores both,
  the snapshot and both pages show them (schema validated), the shared rules fixture on both
  sides, and `tests/test_backtest.py` (a synthetic database: the copy is read-only, run
  selection, one flag per candidate, the 24 h recheck, hindsight, the new-low rule, presets, the
  Markdown and JSON, `--state`, the script end to end).

## D45: Route demand from Eurostat `avia_par_pt`: page order, the far-month pass, thin-route notes (2026-10-19, #48)
- **Why:** 121 of the 360 active routes had never returned a price (D42) and nothing told a
  route that matters (Lisbon–London, 200 000 passengers a month) from one that barely flies
  (Terceira–Flores, 1 300). The research (`docs/research/2026-10-15-more-data-and-site-ideas.md`
  A12, T3) probed Eurostat's `avia_par_pt` (passengers carried per month on each airport pair
  with a Portuguese airport, compiled by INE from ANA and ANAC data; public dissemination API,
  JSON-stat, no key; reuse authorised with the source acknowledged) and proposed it as the
  demand signal: not a price source, never one (D13's no-scraping rule untouched; ANAC and ANA
  allow no reuse, A13).
- **What the pipeline does:** `demand.py` (pure) parses the JSON-stat answer by flattened
  position into `{(reporting ICAO, partner ICAO, month): passengers}`, skipping cells without a
  value; maps ICAO to IATA with `ICAO_IATA` (Eurostat labels pairs by ICAO, the provider's
  catalogues carry IATA only, and `airports.json` has no ICAO field, so a hand table of the
  Portuguese airports and the ~190 partner airports the dataset lists, each checked against the
  catalogue's name and city on 2026-10-19; a partner not in it adds nothing); sums the partner
  airports of a city through `airports.json` `city_code` (Orly + Charles de Gaulle + Beauvais =
  PAR); and gives each route the dataset's **last twelve months with any value** and their mean,
  a month without a value counting 0 (`Demand`: `pax_month`, `period`, `months`,
  `zero_months`). The reporting airport is the route's origin, so LIS-FNC and FNC-LIS each read
  their own pair. `collector/eurostat.py` makes the one GET per monthly discovery
  (`unit=PAS&tra_meas=PAS_CRD&freq=M&sinceTimePeriod=<demand.since_months ago>`), refuses an
  answer that is not the dataset, and archives it as it came under `archive/eurostat/`.
  `pipeline.run_demand` runs inside `run_discover` after the routes are applied (so new routes get
  a figure too), stores every route's figure with `db.set_route_demand` (NULLs and no months for
  a pair the dataset lacks, so a dropped pair loses its old figure) and reports a `DemandUpdate`
  (`Discovery.demand`); a failure of any kind is one more entry in the discovery's `errors`, the
  previous figures stay and the discovery and the collection go on. Dry runs fetch and report,
  store nothing.
- **Schema v16:** `routes.demand_pax_month` (NUMERIC), `routes.demand_period` (TEXT, "YYYY-MM")
  and the table `route_demand (origin, destination, month, pax)` with a foreign key to `routes`;
  `schema.sql` and migration 16 (two ALTERs + CREATE); upgrades tested from v5, v7 and a v15
  database. `Route` carries both columns; nothing else changed shape.
- **What it drives:**
  - **The day's pass (D42 revised):** `collector.deep_routes` (80) routes, ranked by
    `demand.rank_routes` (passengers descending, ties by key), get `daily_months_ahead`; the rest
    of the pass asks `months_ahead` like a regular run, and an open promotion's far month is still
    asked (`Plan.far_months`, `Plan.deep`; `describe()` says "daily pass: months 1–6 of 80 routes,
    months 1–3 of 280 routes"). With no figure stored on any route (the dataset never fetched)
    every route gets the far months, as before; a route without a figure in a fleet that has
    them is not among the busiest, so it gets the near months (the far months exist for
    Christmas and Easter on routes people fly). Regular runs are unchanged. On the real routes
    (210 of 360 with a figure on the 2026-10-19 copy, 56 of the 121 never-priced ones) the pass
    drops from 360 × 6 = 2 160 to 80 × 6 + 280 × 3 = 1 320 requests: −840 a day.
  - **Site:** `routes.json` gains `demand` (nullable, additive within v1: `pax_month`,
    `period`, `months`) and `meta.json` `demand.thin_pax_month` (config `demand.thin_pax_month`,
    5000). Origin pages and destination hubs order by the cheapest price found now, then
    passengers, then the previous order (`routes.byPriceThenDemand`); the explorer breaks a price
    tie by the route's passengers (`explore(…, demand)`, the per-origin JSON file carries the
    map). The route page shows "Procura: cerca de 141 591 passageiros por mês … (Eurostat, dados
    até dezembro de 2024)" and two notes (`routes.demandView`): "Rota com pouca procura: os
    preços aparecem raramente" when the route has no recent price and fewer than
    `thin_pax_month` passengers, "Rota sazonal" with the months at zero (hubs show a "rota
    sazonal" tag). Nothing shows for a route without Eurostat data. The number is formatted by
    `format.integer` (pt-PT space grouping, no sign): a passenger count is never a price, so the
    traceability tests need no `data-obs` and the pt-PT lint passes. "Como funciona" gains "De
    onde vêm os dados" with Eurostat's attribution line, checked by `web/test/seo.test.ts`.
  - **CLI:** `routes discover` prints the summary (dataset month, routes with a figure, seasonal
    ones, the five busiest with `i18n_pt.integer`).
- **Choices:** 36 months of history instead of the ticket's 24, because the monthly series lagged
  22 months on 2026-10-19 (24 months gave three months of values; `demand.since_months` makes it
  one setting). A month without a value counts 0 in the mean (the dataset reports tiny values
  such as 5 passengers, so a missing month is no service, not suppression; the sample has 56
  pairs with partial series and 2 explicit zeros), which ranks a summer-only route by its annual
  demand and shows its empty months. The window is the dataset's last twelve months for every
  route (one `period`), not each route's own last twelve. Thin threshold 5000 passengers a month
  (the first quartile of the routes with a figure is about 6 900; 22 of the never-priced routes
  with a figure fall under it). Rank over active routes in the plan and the mean over all routes
  on the site, each from the same stored figure.
- **Fixtures:** the committed `routes.json` and `meta.json` were hand-edited (CLAUDE.md's
  additive-field rule) to the value a regeneration writes: `demand: null` on every route (the
  fixture database has no Eurostat data) and `meta.demand.thin_pax_month: 5000`; the full
  regeneration (#52, D40) since brought the real figures. `web/test/synthetic-data.ts` gives three routes in four a
  figure (thin and seasonal ones among them), so the scale build exercises the notes and the
  order.
- **Rejected:** the ticket's "6 or 3 months read per route by the collector" (the plan stays the
  one place that decides what a run asks, D42: the rank is computed there from the routes passed
  in); INE's API (fresher, CC BY 4.0, but airport totals by country, no pairs; A12); showing the
  figure on origin pages and hubs (the number would crowd the price; the order carries it);
  keeping a dormant-but-busy route active longer (A12's idea; dormancy judges prices, D23, and
  nothing yet shows a busy route going dormant for lack of them).
- **Tests:** `tests/test_demand.py` on the real answer saved in
  `tests/fixtures/eurostat_avia_par_pt.json` (97 KB; Lisbon–Madrid December 2024 = 141 591 as the
  research read it), `web/test/routes.test.ts`, `explorer.test.ts`, `seo.test.ts`,
  `scale.test.ts`, the hub order in `route-pages.test.ts`.
- **Fix after the merge (2026-10-20):** the attribution line marked `avia_par_pt` with `<em>`, the
  first italic on the site. Both text fonts ship an italic WOFF2 (`font-display: optional`), and
  that one fetch took the About page's first paint from 2.4 s to 3.5 s on Lighthouse's throttled
  mobile (performance 0.95 → 0.84, the `web` check red; merged by mistake on a wrong exit code).
  Now `<code>`, a system font: 0.95 again. Rule of thumb: no `<em>`/`<i>` in page copy unless the
  italic faces are dropped from `astro.config.ts`.

## D46: Website first: automatic approval, paused channels, 30-minute runs, the partner's second opinion (2026-10-24)
- **Miguel's decision (2026-10-24):** "Until I say so, we're not posting anything on Instagram or
  Telegram. Only website." And: good deals should appear on the site by themselves, with the
  information deals sites lead with (deferias.pt: route, baggage, airline, best months, how to
  book). Research behind it: `docs/research/2026-10-24-faster-deal-discovery.md` (measured: a fare
  reached us a median 12.5 h after a traveller found it; none of the 13 candidates so far was ever
  reviewed; the pipeline, not the data, was the slow part).
- **Publishers paused.** `posting.publishers` is `instagram: paused`, `telegram: paused`: a new
  publisher name (`PublisherName`, `pipeline.PUBLISHERS["paused"]`, `posting.Paused` with
  `pipeline.PAUSED_REASON`). Approvals still queue their posts (D32 unchanged); every due post
  waits with the reason in `queue list`, nothing is settled, so a dry run never "publishes" what
  Miguel said not to publish. To resume: switch the two names back (D36, D38) after reading
  `queue list`: the backlog would go out for every promotion still valid and rechecked within
  `max_check_age_hours` (Telegram at once, Instagram one per run at its slots). Only Miguel flips
  this.
- **Automatic approval for the website.** Config `review.auto_approve` (`AutoApproveConfig`,
  on): in the full path, right after `render_deals`, `pipeline.run_auto_approve` takes every
  `rendered` candidate that `auto_review.disqualified` accepts (rule `median`; `confidence` at
  least `min_confidence` = `high`; `new_low` when `require_new_low`; nonstop both ways when
  `direct_only`; a known `found_at` at most `max_found_age_hours` = 48 old; under `max_per_day` = 3
  applied automatic approvals on the Lisbon day) and approves it through `pipeline.approve`:
  the **live price check is the gate**, exactly as for a human (a moved price writes nothing and
  the next recheck expires the deal). The event is an ordinary D26 event, actor
  `auto_review.ACTOR` (`auto:regras`), note `auto_review.NOTE`; with R2 the run applies the
  pending events at once (`apply_review_events`) so the export that follows publishes the deal
  in the same run's deploy (new deal → full path, D25). Both review pages show it under
  "Aprovadas" with the note and "Aprovado pelas regras (D46): já está no site"; a reject there
  expires the page as before (approved → rejected is allowed). `max_per_day: 0` reports only.
  CLI `escapadinha auto-approve`. The site's rule "only deals a human approved" becomes "only
  deals a human or the rules approved": `website.is_public` is unchanged (it reads statuses).
- **30-minute runs.** Worker cron `17,47 * * * *`, `SKIP_IF_RUN_WITHIN_MINUTES` 20 (below the 30
  minutes between ticks, or every tick would skip), `pipeline.RUN_GAP_WARNING` 2 h ("the
  half-hourly schedule missed runs"), fallback unchanged (every 6 h, window 180 min);
  `tests/test_scheduler.py` keeps `window + 30 min < warning ≤ fallback window` and
  `10 ≤ window < 30`. The Worker is deployed by hand (`docs/runbooks/agendamento.md`); **deployed
  2026-10-24 13:43 UTC** (version `0803f378`, Miguel: "corre tu o worker"; the secret stayed), so
  the half-hourly schedule runs from the 14:47 UTC tick. **Minutes:** 48 runs a day at ~2.2 billed minutes is about
  3 200 min/month. *Corrected 2026-10-24, same day:* this entry first said "over GitHub Free's
  2 000, Miguel sets a spending limit on Actions before the deploy", but the repo is public and
  GitHub does not meter standard GitHub-hosted runners in public repositories (D25 already noted
  it as an option), so there is no quota and no spending limit to set; the 2 000-minute figure
  applies only if the repo ever goes private (D41's knobs). README "Minutes used" and the
  runbook say the same.
- **Rebuild throttle (D25/D35 amended).** A live promotion's "verificado a" moves on every
  recheck, so with one on the site the site data changes every run. `run_path.decide`: when the
  **site data is the only changed component** and the last full path (meta `run.full_path_at`,
  written by `record_full_path`) is less than `site.refresh_min_gap_minutes` (120) old, the run
  stays fast ("site data changed, rebuilt at most every 120 min"); a new or expired promotion, a
  route, a new Lisbon day or code still rebuild at once. The site's "verificado a" may lag up to
  2 h; the page's small print says the hours are Lisbon's and the price can change.
- **The partner's second opinion.** Every run, after enrichment, `pipeline.run_special_offers`
  asks the GraphQL `special_offers_round_trip` once per origin with an open deal
  (`graphql.SPECIAL_OFFERS_QUERY`, introspected 2026-10-24: `ParamsSpecialOfferRoundTrip`, rows
  are the `Price` type plus `discount`, "deviation from average price for current ticket" in
  percent). A deal whose trip is on the list (`graphql.special_offer_for`: same city or airport,
  local dates and a price within rounding; the largest discount of several rows) stores
  `deals.partner_discount_pct` and `partner_offer_at` (schema v17, two nullable ALTERs; upgrade
  tested from v5/v7 and a v15 database); off the list stores null (their current list, not a
  memory). **A percentage, never a price:** nothing of theirs is stored as an observation, and the
  pages print "oferta especial do Aviasales: −48% face à média deles (visto a …)", on the review
  pages only. Answers archived under a `special_offers` run; a failing origin is reported and its
  deals keep what they had. CLI `escapadinha special-offers`.
- **Exact found time on the review pages.** The snapshot gains `found_at` (UTC, from D43's
  enrichment; null when only the day is known) and `partner_offer` (`{discount_pct, seen_at}` or
  null), both optional additions within v1 (CLAUDE.md's snapshot exception: the Function reads
  the JSON as is). Both pages print "encontrado a 24/10/2026 às 13:05 (há 1 h 20)", the age in
  bold under two hours (`format.timeAgo` on the Function, `i18n_pt.time_ago` locally, the same
  rule). The approved notice says the price is verified every 30 minutes.
- **The promotion page, deals-site style.** Live pages lead with a one-line summary ("Voos
  diretos por 69 € ida e volta, com a Ryanair, só bagagem de mão.", the price on its `data-obs`;
  `promotion.summaryParts`), and the ficha gains "Rotas" (Lisboa – Madeira (FNC) – Lisboa,
  `routesLine`), "Melhores meses" (the route's three cheapest typical lows by month, names only,
  linked to the route page where every day's price is traced; `routes.bestMonths`), "Publicada"
  (`approved_at`, Lisbon) and, live only, a three-step "Como reservar" (open the partner's search,
  confirm the final price and extras, the fare was found at X and verified at Y and can change).
  The home card shows the airline and the baggage line. No new price field, no new contract
  field: `web/test/traceability.test.ts` counts one more traced price on the live page.
- **Rejected:** Telegram paging of the reviewer and a second `publish_due` after the deploy
  (the research's items 1 and 2: Miguel wants no Telegram messages at all for now, and the
  posts are paused); a per-channel kill switch instead of `paused` (one word in config is
  clearer); dropping `checked_at` from the fingerprint (a page would then render a per-run
  field, which `tests/test_web_build.py` forbids); Google Flights or airline endpoints as
  sources (D13 stands; the research lists them with their risks for Miguel to decide).
- **Tests:** `tests/test_auto_review.py` (rules, the run step, the live-check gate, the cap, the
  switch, the command, paused publishers), `tests/test_special_offers.py` (query, parsing, match,
  run step, archive, snapshot, local page, `time_ago`), `tests/test_scheduler.py` (the new
  cadence), `tests/test_actions.py` (a full path approves and publishes; the throttle),
  `tests/test_site_data.py` (the run order with the two new steps), `web/test/review/page.test.ts`
  (found time, Aviasales row), `web/test/format.test.ts` (`timeAgo`), `web/test/pages.test.ts`
  (summary, routes, best months, publication, how to book; expired pages have neither),
  `web/test/traceability.test.ts`.
- **Addendum (Miguel, 2026-10-26): `min_confidence: medium`.** Two days in, the queue held 43
  candidates on four routes (OPO-FNC, LIS-PAR, OPO-PAR, OPO-BCN), every one a direct Ryanair new
  low 40–60 % under the typical low, and every one left to a human for the same single reason:
  the typical low's confidence was `medium` (past the maturity gate but under `high_days` daily
  lows with CV ≤ `high_max_cv`, D44), while only four LIS-FNC deals had reached `high`. Miguel
  chose to let the rules approve at medium ("Sim, muda review.auto_approve.min_confidence para
  medium"): a config change only, as D46 intended ("looser rules are a config change"); the
  other rules (new low, nonstop, found within 48 h, 3 a day, the live check as the gate) stay.
  The D44 claim rule is unchanged: a post or page says "−x %" at medium or high, so every
  automatically approved promotion may still claim its discount.

## D53: One promotion per route, listing all its cheap dates; a euro is not an expiry (2026-10-28)
- **Miguel's decision (2026-10-28):** "repeated" deals merge into one promotion per route that
  lists every cheap date, the way deferias.pt lists dates, and the 1 € churn stops. He accepted
  the proposal in `docs/research/2026-10-28-one-promotion-per-route-proposal.md` as written
  (eight points: 5 % tolerance, 5 % and 2 € re-flag margin, additive v1 contract, the opening
  deal's id in the slug, approve/reject all, expired dates disappear, one post per promotion).
  Measured on the bucket's copy of 28/10: 400 deals for 112 trips (up to 15 for one), 54 % of
  expiries a price rise with a median of 1,83 € (143 of 216 within 5 %), 277 deals born on a trip
  that already had an expired deal, a median lifetime of 7 h.
- **Tolerance and margin** (config `detector`, pure): `recheck.recheck` holds a rise within
  `recheck_tolerance_pct` (0,05) plus `tolerance_eur` while `still_promotion` against the
  deal's stored typical low (`threshold`, `min_saving_eur`; the pipeline passes
  `deals.baseline_median`); the reason reads "subiu para 59 €, dentro da tolerância de 5%", or
  "o preço subiu para 62 € e já não é promoção face ao preço habitual (85 €)". The review
  Function ports it (`live-check.ts`: `tolerance_pct`, `threshold`, `min_saving` and the deal's
  `typical_low_eur` from the snapshot's `live_check`, optional within v1: an older snapshot
  checks with tolerance 0), with five new shared cases in `live-check-cases.json`. The pages
  show the latest verified price on its own observation (`last_seen_price` traces to a stored
  observation, as before). `detector._already_flagged(candidate, recent, cfg)` re-flags a trip
  only `reflag_margin_pct` (0,05) **and** `reflag_margin_eur` (2) below every earlier deal of
  the trip, and `db.recently_flagged_offers` now includes expired deals: a fare bouncing
  55 → 61 → 55 is one deal. Backtest preset `churn` over 14 days (14–27/10): 279 → 133
  candidates with the margin (−52 %), held-today 96 % → 91 %; the tolerance barely registers
  there because the replay's presence approximation (`run_id ≤ r ≤ last_run_id`, one row per
  price) reads most price moves as "a viagem já não aparece", so the production expiry reasons
  above are the evidence for it. Expiries within 24 h stay at 93–97 % either way: a promotion's
  dates still turn over fast; the page just stops being replaced by a new one every bounce.
- **Data model (schema v18):** `promotions (id, origin, destination, opened_at, closed_at,
  closed_reason)`, `deals.promotion_id`, `posting_queue.promotion_id`; the migration's callable
  `_backfill_promotions` groups what exists (open deals of a route into one open promotion;
  an expired deal a human approved into a closed one of its own; expired-unreviewed and
  rejected deals stay ungrouped; posts take their deal's promotion). A deal stays one trip on
  one observation (D2). `pipeline.promotion_for` at detection (one open promotion per route:
  Miguel chose per route, not per destination across origins), `promotion_dates` (cheapest
  first), `promotion_lead`, `close_empty_promotions` (after `apply_review_events`, `run_recheck`,
  `run_reevaluate`, the local `live_check`; reason `REJECTED_ALL` = "todas as datas foram
  rejeitadas", else "todas as datas expiraram; última: …" / "a data expirou: …"). The
  promotion's status is derived from its dates: review events stay per deal, so
  `contract/review/v1/event.schema.json` is unchanged. Rejected: a parent deal with children
  (states of a trip mixed with a group's).
- **Site (contract v1, additive):** every item of `promotions.json` keeps its fields and gains
  optional `promotion {id, path, lead, dates}` (`site_data._promotion_groups`: the lead is the
  cheapest live date, else the cheapest exported one; `dates` the live ids, cheapest first;
  `path` = `website.promotion_path`: today's slug with the id of the deal that opened the
  promotion, so the URL holds while dates change; a member's `path` is the promotion's).
  `src/lib/promotion.ts` `pagePromotions` builds one page per lead, `promotionDates` lists the
  dates: the page's "Datas em promoção" section (each date: dates, nights, baggage, price on its
  `data-obs`, its own booking link through `cta.ts`, the disclosure once), the home one card
  per promotion ("2 datas a este preço ou perto"). Counts (`meta.counts`, routes, origins) count
  promotions. Old URLs of member deals 301 to the promotion page through the path history
  (`routing.current_pages` keys `deal:<id>` now map to the promotion's path); `tests/test_crawl.py`
  still proves no old URL 404s. The fixtures are unchanged (no `promotion`: every item its own
  page, as before); the configured test build adds a second live date to the live promotion
  (`web/test/build-site.ts`), `web/test/promotion-group.test.ts` checks the page, the card and
  the member's absence, and the traceability test counts the extra link. Rejected: a v2 with
  one item per promotion (a second schema set and a fixtures regeneration that waits for #52).
  **One date per trip, the latest price shown:** a trip two deals share (the dearer one
  survives a bounce the cheaper one does not: a fall never expires a deal) counts once on the
  site and in posts, by its cheapest deal (`pipeline.promotion_dates(one_per_trip=True)`; the
  review pages pass False and see both), and dates are ordered by `pipeline.current_price`
  (the last recheck's price, else the detected one). A live item carries optional `latest
  {obs, price}` (the recheck's price on the stored observation of the trip that has it, as
  `expired.latest` did); `promotionView` shows it as the price, on that `data-obs`, with the
  discount recomputed against the typical low, so a page never shows a price the tolerance
  let drift (`web/test/trace.ts` and `tests/test_site_data.py` `CHECKED` trace it).
- **Review:** the snapshot's deal gains optional `promotion {id, path, dates}` (v1 under D40's
  condition) and `page_url` is the promotion's page; both pages group the cards of a promotion,
  cheapest first, under a header ("Lisboa → Paris · 3 datas", the page's link) with *Aprovar
  todas* (queue only, every date rendered) and *Rejeitar todas*, each one decision per date in
  turn (an approval checks each price; the Function's buttons click the cards' own buttons,
  the local page awaits `act` per id). A lone deal, or an older snapshot, has no header.
- **Posting queue:** one post per promotion. `_post_planner` queues nothing for a date whose
  promotion already has queued or published posts; `run_publish` takes `post_subject` (the
  promotion's lead at send time, else the date that queued it) for the verdict and the text,
  which lists the other live dates (`DealView.other_dates`, `presentation.OtherDate`, the
  caption's and WhatsApp text's "📆 Outras datas em promoção" lines; each price another
  deal's observation, so `tests/test_traceability.py` references a caption by its deal and the
  other dates' deals); `promotion_closed` cancels a post once the promotion closed ("A
  promoção expirou: …" / "A promoção foi rejeitada."). The dry run settles posts and marks
  nothing (D32); Instagram and Telegram stay paused (D46).
- **Tests:** `tests/test_recheck.py` (tolerance, the promotion rule, no typical low),
  `tests/test_detector.py` (the margin), `tests/test_live_check_cases.py` +
  `web/test/review/live-check.test.ts` (the five cases), `tests/test_promotions.py` (grouping,
  the lead, closing on expiry and on rejection, the backfill), `tests/test_site_data.py` (the
  group export, counts), `tests/test_posting.py` (no second post, the lead's text, the close),
  the schema upgrade tests (v18 columns, the backfilled promotion), `web/test/review/page.test.ts`
  (the grouped page), `web/test/promotion-group.test.ts`.
- **Addendum (#52, 2026-11-02): one card per promotion on route pages and destination hubs too.**
  Only the home page used `pagePromotions`; `/voos/<rota>/` and `/destinos/<destino>/` still
  drew every item, so a promotion's expired dates showed as "Expirada" cards linking to its live
  page (Porto → Paris: five of them) and a live member would have had a card of its own. Both
  pages now take the leads from `pagePromotions` and pass `promotionDates` ("2 datas a este
  preço ou perto"); a route page still leaves every live date's offer out of its low prices.
  Found by the regenerated fixtures, which carry a real group; `web/test/route-pages.test.ts`
  checks the Porto → Paris page.

## D52: The stay length that makes sense for each destination (2026-10-28)
- **Miguel's decision (2026-10-28):** promotions respect the stay that makes sense for the
  destination. If Paris is 3–4 days, a 10-night Paris trip must not appear. Until now the nights
  range came only from the route's kind (`routes.kinds`: europe and domestic 2–10, long_haul
  7–21), the same for Paris and Madeira, and nothing had been researched. His two answers that
  decide the shape: the range applies to **everything the route's rules already shape**
  (collection, typical low, low prices, promotions), not to promotions only; and promotions
  stay per route (Lisbon → Paris and Porto → Paris apart), a traveller books from one origin.
- **One mechanism, extended:** `routes.overrides` accepts a destination as key (`PAR`: every
  route to Paris), the way `exclusions` already did; a route key (`LIS-PAR`) beats its
  destination (`routes.override_for`, used by `routes.sync`, which mirrors the override into
  the route's columns as before; `routes.resolve_rules` is the pure config-only resolution the
  backtest uses). Nothing changes in the detector, the collector, the recheck or the site: they
  read `RouteRules` as before. Rejected: a second nights rule that only filters candidates
  (two mechanisms to explain, and a typical low computed on trips the destination doesn't make
  sense for, which the backtest shows inflates it).
- **The research** (`docs/research/2026-10-28-stay-length.md`): one search per destination for
  the 158 with active routes (the bucket's database at generation 305), limited to established
  guides (Lonely Planet, Rough Guides, Rick Steves, Fodor's, Frommer's) and the official tourism
  board where one answers; where no guide gives a number (regional airports such as Doncaster,
  Brive, Memmingen), the forum consensus of those houses, marked as such. Days become nights by
  one rule per destination type, written in the note: cities `[days_min − 1, days_max]` (never
  under 2, max never under 3); beach and islands `[days_min − 1, 10]`; long-haul cities
  `[max(4, days_min), days_max + 3]`; long-haul beach `[max(5, days_min), 14]`. Examples: Paris
  2–5, Milan 2–4, Madeira 3–10, Lanzarote 3–10, New York 4–8, Maldives 5–14. Every entry in
  `config.yaml` names its source; `tests/test_stay_lengths.py` checks that the config and the
  note list the same destinations, that every range is sane, and that a 10-night Paris trip is
  refused while a 3-night one passes.
- **Backtest** (`scripts/backtest_detector.py --preset stays --days 14`, the new preset:
  `backtest.RuleSet` gains `rules` (route key → `RouteRules`), so two sets can replay the same
  detector under different ranges; the report gains a "Nights (median, max)" column): over 266
  runs (14–27/10) candidates fall from 220 to 108, low prices per run from 60 to 34, mature
  route-months from 54 to 43. Of the 142 candidates lost, 97 % would still be promotions today;
  95 are trips of 5 nights or more that the destination's range now refuses, 47 are short trips
  that stop being −30 % once the dearer long trips leave the typical low (comparing like with
  like, the intended effect). The 30 new candidates (Madeira, Paris) hold today at 67 %: the
  cost, accepted, is about half of the last fortnight's candidates and low prices.
- **Open deals outside the new range expire on the next recheck**, approved ones too:
  `recheck.recheck` already checks the route's rules before the price, with the reason "fora do
  intervalo de 2–5 noites da rota" (pipeline-owned, D26: never an approve or reject event; the
  page goes `noindex` like any expired promotion, D35). Tested end to end in
  `tests/test_pipeline.py` (an approved 3-night London deal after London moves to 4+ nights).
  On the copy: LIS-PAR 9 nights and OPO-FNC 9 nights (approved) go; LIS-FNC 5 and 7, LIS-PAR
  2 and OPO-MIL 3 nights stay.
- **Site:** nothing new. Route pages already print the range from the contract
  (`routes.ts`: "estadias de 2 a 5 noites"); the fixtures are unchanged (their routes keep the
  kinds' ranges, test data). The first run with the new config takes the full path (config.yaml
  is code in `run_path.fingerprint`) and rebuilds every route page.
- **Tests:** `tests/test_routes.py` (a destination override shapes every route there, a route key
  beats it, the 7-night fixture trip is no longer collected), `tests/test_pipeline.py` (the
  expiry), `tests/test_backtest.py` (the `stays` preset, its rules and report, the script),
  `tests/test_stay_lengths.py` (config ⇔ note). The test context clears `routes.overrides`
  like it clears `long_haul`: tests set their own.

## D51: The automatic approval has no daily cap (2026-10-28)
- **Miguel's decision (2026-10-28):** remove the limit of 3 automatic approvals a Lisbon day
  (`review.auto_approve.max_per_day`, D46). The other rules are unchanged: rule `median`,
  confidence at least `min_confidence` (`medium`, the D46 addendum), a new low when
  `require_new_low`, nonstop both ways when `direct_only`, a known found time at most
  `max_found_age_hours` old, and the live price check through `pipeline.approve` as the gate.
  `posting.max_per_day` (D32, the Instagram slot rule) is a different thing and stays.
- **What went:** the config field, `auto_review.disqualified`'s `approved_today` argument and
  its "limite diário atingido" reason, and `pipeline.auto_approvals_today` (the count of applied
  `auto:regras` approvals on the Lisbon day). With it goes the report-only mode `max_per_day: 0`
  gave: `enabled: false` is the switch; a candidate the rules refuse is still listed with its
  reason by `escapadinha auto-approve` and in the run log, as before.
- **Context:** this is the first of three changes to the promotions (the others: a researched
  stay length per destination, and one promotion per trip listing all its cheap dates instead
  of a new deal on every drop), each its own decision.
- **Tests:** `tests/test_auto_review.py`: four qualifying candidates (one more than the old cap)
  are all approved in one pass; the config has no `max_per_day`; the switch still turns it off.

## D50: The probe in a container: Chrome for Linux on a virtual display, off Miguel's desktop (2026-10-26)
- **Miguel's decision (2026-10-26):** the visible Chrome every half hour got in the way of his
  work on the PC ("para não me estorvar enquanto tou a fazer outras coisas neste PC"); asked
  for Docker and, given the trade-off below, chose it: "Avança com o Docker: Chrome Linux num
  ecrã virtual (Xvfb), perfil num volume, a tarefa agendada a chamar o docker, runbook e D50."
- **What runs where.** The price collection never ran on the PC (GitHub, D41); only the probe
  (D48, D49) does. It now runs in a container on the same PC (`docker/probe/Dockerfile`,
  `docker/probe/compose.yaml`): Python 3.14, the project from the lock (`uv sync --frozen`),
  **Google Chrome for Linux** through Playwright's `chrome` channel (the same `channel="chrome"`
  as on Windows) on a **virtual display** (`xvfb-run`): a headed browser that nobody watches,
  not headless (D48: headless is detected more and buys nothing honest). Same residential IP
  (Docker Desktop's NAT), same `escapadinha probe setup|run|status`, same pauses and walls. The
  profile lives in the named volume `pontonomada-probe`, mounted at `/root/.pontonomada`, which
  is where `cli._probe_profile` already defaults (`~/.pontonomada/probe-chrome`): no code
  change. The R2 keys reach the container from `.env` at run time (compose `env_file`); the image
  holds no secret, no database and no `data/` (`.dockerignore`). `TZ=Europe/Lisbon`,
  `shm_size: 1g` (Chrome's shared memory), `init: true` (reaps Xvfb's children).
- **The code is baked in, not mounted.** `docker compose build` copies the checkout into the
  image; a code or config change reaches the probe only after a rebuild. That is on purpose:
  until now the Windows task ran `uv run escapadinha probe run` straight from the working tree,
  so a half-edited branch was live at the next :05/:35 (2026-10-26, while D49 was being written).
  The runbook says to rebuild after `git pull`.
- **The trade-off, stated.** D48 chose a visible Windows Chrome because that is what Google
  expects from a person; a Linux Chrome with a fresh profile looks more like a server, so Google
  may answer with more consent pages or "unusual traffic" walls. The rules are unchanged: the
  first wall pauses that engine a day, nothing retries, nothing hides. **Measured on the first
  container run (2026-10-26 13:55 UTC):** `probe setup` declined both consent pages by itself
  ("Reject all", "Recusar tudo"); `probe run --limit 2` searched 2 of 2 trips, Google Flights
  priced 1 and Kayak 2, no wall, 4 minutes, the file in R2 for the next pipeline run. Kayak gave
  no sign of caring either way.
- **Not done here:** a VNC/noVNC view into the container (the container's profile is its own,
  separate from the Windows one, so a consent page without a reject button cannot be answered
  by hand yet: the runbook says to report it); a Linux cron inside the container (the Windows
  task keeps the schedule and the log, now calling `docker compose run`); a second machine.
- **Rejected:** headless Chromium (D48); mounting the working tree into the container (brings
  back the half-edited-branch hazard and clashes with the Windows `.venv`); an off-screen
  window on Windows (`--window-position`: Chrome treats an occluded window as hidden and
  throttles it; it still steals focus on launch); running the task "whether the user is logged
  on or not" (Docker Desktop lives in the user's session).
- **Tests:** `tests/test_probe_docker.py` (the image's Python is the project's, the `chrome`
  channel and Xvfb, headed, the same `escapadinha probe` command, the lock; compose: the profile
  volume at the CLI's default home, `env_file` and no secrets in the image, `.dockerignore`).

## D47: The airlines' own fares next to the cache: Ryanair's fare finder, the link goes to the seller, a comparison per source (2026-10-24)
- **Miguel's decisions (2026-10-24), after the research in
  `docs/research/2026-10-24-faster-deal-discovery.md` and D46:** no paid data source ("Eu não
  quero pagar por APIs"); accept D13's risk ("Aceitar os riscos do D13"); go through the
  airlines' own endpoints ("Segue pelos endpoints das companhias"); several sources per
  promotion, for comparison ("Não quero só 1 solução se pudermos implementar várias para fins
  de comparação"); the deals sites' own mix is good enough ("O deferias.pt utiliza tanto as
  companhias como o Skyscanner + Kayak"). Phase 1 (this entry) runs on GitHub; phase 2 (a browser
  probe on Miguel's own PC for Google Flights / Kayak, where a residential IP and a real browser
  profile are what those sites expect) is designed in `docs/plan/2026-10-24-pc-probe.md` and
  installed by him.
- **What the rule is now (D13 amended, not dropped).** Reading public fares with an automated
  client is a breach of a site's terms, not a crime: in the EU it is enforceable as a contract
  (CJEU C-30/14 Ryanair v PR Aviation, 2015), and the German BGH (I ZR 224/12, 2014) held that
  scraping as such is not unfair competition but circumventing a site's technical barriers can be.
  So the line moves from "no automated access" to **"no step around a technical barrier"**: a
  plain request to the JSON the airline's own page calls, one at a time, with a user-agent that
  names the site (`ryanair.user_agent`: `pontonomada.pt price check (+<base_url>/sobre/)`),
  no retries, and the **first 403, 429 or challenge page stops the pass and pauses the source**
  (`airlines.<source>.blocked_hours`, meta `airlines.<source>.blocked`). No stealth plugins,
  proxies, captcha solving or user-agent spoofing, ever. Low volume: a bounded, rotating hot list,
  never a bulk collector. The worst case is a cease-and-desist, not a surprise.
- **Measured before building (2026-10-24):** Ryanair's `farfnd/v4/roundTripFares` answers a
  plain `curl` with that user-agent in 0.24 s from the PC and **0.42 s from a GitHub-hosted
  runner** (a throwaway workflow on `master`, removed here): one JSON per airport pair and
  outbound window, the cheapest return per outbound day within the trip length, with each leg's
  `priceUpdated`. **Wizz Air is out:** `wizzair.com/buildnumber` (the version every Wizz endpoint
  needs) redirects to an AWS WAF "Human Verification" page on the first request, from the PC and
  from the runner alike; by the rule above that door stays closed. easyJet blocked the 2026-10-15
  fetch (research A-series). Ryanair is 2 665 of the copy's 7 845 observations (34 %), 259
  (origin, destination, airport) pairs carry a Ryanair or Wizz fare.
- **Source `ryanair` (`collector/ryanair.py`).** `parse_fares` (pure): one `Observation` per
  fare, `source="ryanair"`, the route's city code as `destination` and the airport the fare lands
  at as `destination_airport`, nonstop by construction (the fare finder lists Ryanair's own
  flights), `found_at`/`found_date` = the newer `priceUpdated` of the two legs (when Ryanair last
  changed the price: the closest thing to a traveller's "found" time for a live source),
  `gate="Ryanair"`, `deep_link` = ryanair.com's flight selection for the same dates
  (`booking_url`: the airline's page, no tracking, no commission). Dropped, never patched: a fare
  without both legs or a positive summary price, or outside the route's nights range.
  `RyanairSource.fetch_fares(origin, destination, airport, month, rules=)` is not a
  `PriceSource` (those take a city code; the airline flies to airports). `RyanairError.kind`:
  `blocked` (403/429, or 200 that is not JSON), `http`, `api`. `insert_observations` now stores
  `gate` and `found_at` when the source gives them (the GraphQL enrichment, D43, still sets them
  for Aviasales offers and matches Aviasales offers only).
- **Hot list (`collector/hotlist.py`, pure; `pipeline.run_airlines`, CLI `airlines`).** Pairs =
  (active route, airport) for every airport the cache's Ryanair offers used in the last
  `lookback_days`, busiest route first (Eurostat demand rank, D45, then offers seen). Each run
  asks **the open promotions' months on Ryanair flights first** (their recheck and the comparison
  need the airline's price every run), then the next `max_requests_per_run` (pair, month) tasks
  of a rotation over pairs × the run's `months_ahead` (cursor in meta `airlines.ryanair.cursor`):
  20 per run, 48 runs a day, about 450 pair-months, so every pair-month about twice a day, under
  1 000 requests a day at 20 a minute. Its own run row (source `ryanair`, scope `airlines`):
  `latest_completed_run_id` keeps keying on the `full` collection run, and detection, the recheck
  and the export read the airline's offers through `observations_seen_since` that older run. The
  step runs right after the collection and never fails the run (`cli._airlines`). `routes.
  last_observed_at` counts an airline sighting.
- **The link goes to the seller (D13's "same place as the link", kept).** A deal from an airline
  observation gets `affiliate_url` = its `deep_link` (`ensure_affiliate_links`, no partner API
  call); the name stays, the meaning is "the booking link". The site exports `link_kind`
  (`partner` | `airline`), `seller` and `source` on the promotion (contract v1, additive) and
  `labels.disclosure.direct` ("Ligação direta ao site da companhia aérea: não recebemos comissão
  por esta reserva."), and `cta.bookingCta(…, kind, seller)` gives an airline link the airline
  note and that disclosure (it throws without the label: an airline button is never shown under
  the affiliate disclosure, which would be false). "Como reservar" says "abre o site da Ryanair".
- **The recheck trusts the deal's own source only.** `_fetch_trip_month` (behind `price_now`,
  `live_check`, the approval gate) prices a Ryanair deal at Ryanair (same airport pair and
  month); `run_recheck` judges a deal against the newest offers **of its own source** on the
  route. Another source's price of the same trip is a comparison, never a confirmation: the
  price shown must still hold where the link goes. `check_failure` names Ryanair's errors in
  pt-PT. The review Function's live check is the prices_for_dates port, so the snapshot carries
  `live_check.source` and the source's own `query` (`pipeline.live_check_query`; the schema's
  `query` is now one of the two shapes), and **the Function refuses to check or approve a deal
  from an airline source** (`handler.pipelineOnly`, 409, pt-PT): the automatic approval (D46)
  or `deal approve` on the PC decide those. Rejecting needs no price and stays allowed.
- **A comparison per source.** `pipeline.also_seen(conn, obs)`: the newest stored observation of
  the same trip (route, dates) at every other source, cheapest first
  (`db.trip_observations_by_source`). The snapshot carries `source`, `source_label` and
  `also_seen` (each with `price_eur` and `observation_id`: `tests/test_review_events` traces
  them), both review pages show "Fonte" and "Também visto" (`presentation.seller_label`:
  "Aviasales via Kiwi.com", "Ryanair"), and a live promotion exports `also_seen`
  (`{source, label, obs, eur}`, checked by `tests/test_site_data` like every price) which the
  promotion page lists as "Também visto · Aviasales via Kiwi.com · 44 €", each on its
  `data-obs`. The comparison prices change between runs: that is shown content, so it goes
  through the fingerprint and the D46 throttle, not `PER_RUN`.
- **Fixture by hand (allowed by the contract rule):** `contract/site/v1/fixtures/labels.json` regenerated
  from a fixture export on an empty database (it holds no database data; `tests/test_affiliate_blocks`
  compares it with such an export), which adds `disclosure.direct`. The other committed fixtures
  keep their pre-D47 shape: every new promotion field is optional and absent there.
- **Config `airlines.ryanair`** (`AirlinesConfig`): `enabled`, `max_requests_per_run` 20,
  `requests_per_minute` 20, `blocked_hours` 24, `lookback_days` 90. Nothing in `.env`: the fare
  finder needs no key.
- **Not done here, on purpose:** Ryanair offers are **not low-price rows** on route pages: a row
  cannot say its link kind yet and the list carries one partner disclosure for all its buttons;
  the airline's fares still count for detection, the route's cheapest and the calendar (prices,
  no button). The posts' caption and WhatsApp text keep `presentation.DISCLOSURE` ("links de
  afiliado") for every deal, airline ones included: both channels are paused (D46) and that text
  must change before an airline deal is ever posted. Wizz Air (behind a WAF challenge), easyJet
  (blocked us), TAP and Vueling (no stable fare-calendar JSON) have no source; for them the
  cache and its `price_now` stay the check. Phase 2 (the PC probe) is a separate design.
- **Rejected:** a paid scraping API (SerpApi, Apify: Miguel pays for no API); a headless browser
  from the GitHub runners (it is caught in hours and only survives with stealth plugins and
  proxies, the very barrier-circumvention that turns a terms breach into something worse, and
  it is slow and brittle); retries on 403/429 (the pause is the point); making `RyanairSource` a
  `PriceSource` behind a city code (an airline flies to airports: the pair is explicit);
  converting ryanair.com links through the partner links API (not a partner brand: a hand-built
  URL to the airline is not a `marker=` URL and D19 does not apply); filtering the recheck's
  "latest" by source only for airline deals (the rule is the same for every source).
- **Tests:** `tests/test_ryanair.py` (parsing, the found time, the link, the request window,
  the user-agent, blocked/http/api without retries), `tests/test_hotlist.py` (pairs, rotation,
  promotions first, wrap-around, empty inputs), `tests/test_airlines.py` (the step and its run
  row, a wall that pauses and the later retry, off/empty, a Ryanair fare that becomes the deal,
  its airline link, its live check and recheck at Ryanair only, the snapshot and the export with
  `link_kind`, `seller`, `also_seen`, the direct disclosure, no Ryanair low-price rows),
  `tests/test_site_data.py` and `tests/test_review_events.py` (the price tracers learn
  `also_seen`), `web/test/cta.test.ts` (the airline kind), `web/test/review/decision.test.ts`
  (the Function leaves airline deals to the pipeline).

## D48: The browser probe on Miguel's PC: Google Flights as a comparison source (2026-10-24)
- **Miguel's decision (2026-10-24):** "Avança com a fase 2: constrói a sonda para o meu PC, só
  Google Flights para começar, e dá-me o runbook de instalação." Design: `docs/plan/2026-10-24-pc-probe.md`;
  runbook (pt-PT, Task Scheduler): `docs/runbooks/sonda.md`. Phase 2 of D47.
- **Why at home and only there.** The agencies Miguel wants to compare with have no price API
  for us and sit behind bot walls; the one page that compares them live is a metasearch, and from
  GitHub's runners an automated browser is caught within hours and only survives with the
  barrier circumvention D47 forbids. On his PC, with his residential IP and a real Chrome profile,
  one search at a time at a human pace is what the site expects from a person comparing fares.
  Nothing hides the probe: a visible Chrome (`probe.headless: false`; true is detected more
  often and buys nothing honest), no stealth, no proxy, no captcha solving; the first wall
  (consent page, "unusual traffic", captcha, 403) ends the run and pauses the probe
  `probe.paused_hours` (`probe/state.json`).
- **Read once before building (2026-10-24, from this PC):** the public `q=` URL ("Flights from
  LIS to STN on … returning … nonstop one adult economy", `hl=en&gl=PT&curr=EUR`) lands on round-trip
  results after a consent page (declined once per profile); each row's text is
  `3:10 PM | – | 6:00 PM | Ryanair | 2 hr 50 min | LIS–STN | Nonstop | 137 kg CO2e | Avg emissions | €65 | round trip`
  (the operating carrier appended as "RyanairOperated by Malta Air"); choosing the outbound
  lists the returns with the round-trip total; choosing the return opens the booking page, whose
  sellers are links labelled "Continue to book with Ryanair airline for 65 euros" (an OTA reads
  "… with eDreams online travel agency for …"), with a "View options" button for more. Google's
  own price insight ("€65 is low … usually €100–315") is there too and is not read (its measure,
  not a price of ours: the D46 rule for the partner's opinion would apply).
- **The pipeline decides what is searched (`probe/wanted.json`, `pipeline.run_probe_wanted`,
  after detection on every run):** every open promotion's trip first (the comparison next to
  it), then the cheapest fresh nonstop offer of each route, busiest route first (Eurostat rank,
  D45), in rotation (meta `probe.cursor`), up to `probe.max_trips` (10: three page loads a trip,
  8–12 minutes a run at 20–45 s pauses). Pure: `probe/wanted.py`. *Same evening:* the first
  list had 23 open promotions for a limit of 10, so the rotation now runs over the promotions
  and then the routes' offers as one sequence; every promotion gets its turn within three runs.
- **The probe (`escapadinha probe setup|run|status`, `probe/runner.py`, `probe/google_flights.py`):**
  `setup` opens the probe's own profile (`~/.pontonomada/probe-chrome`, never Miguel's) on the
  home page and declines consent (the most privacy-preserving answer); `run` reads the list,
  searches each trip (`gf.search`: results → cheapest nonstop outbound → cheapest return →
  booking options, with `expand_options`; the parsers are pure over the page's texts and never
  guess: no price, no row), pauses between trips, writes one `probe/results/<stamp>.json`
  (every page text it used, per trip) and `probe/state.json`; a `Wall` stops it (exit 2) and the
  results read so far are still written. Playwright over the PC's Chrome (`channel="chrome"`) is
  the only browser code (`ChromeFlights`); tests drive a fake `Flights`.
- **The import (`pipeline.run_probe_import`, after the airline step on every run, never failing
  the run):** one run row (source `google_flights`, scope `probe`), an observation per
  (trip, seller) with `gate` = the seller, `airline` from the row's carrier name when the pt-PT
  table knows it, `found_at` = the read time, **`deep_link` None**; the files are archived with
  the run and deleted; a file that cannot be read is listed and left for the next run.
- **A comparison source (`pipeline.COMPARISON_SOURCES`, `comparable`).** Its offers never enter
  detection (candidates, low prices, the typical low: `run_detect`, `route_history`), nor a
  route page (`site_data` `by_route`): D47's rule that a deal links to, and is rechecked at, a
  source the pipeline can ask itself, and the probe is neither always on nor a seller. They
  show as "Também visto" (`also_seen`, now one entry per source **and seller**:
  `db.trip_observations_by_source` keys by `(source, gate)`), "Google Flights via eDreams 55 €",
  on both review pages and the promotion page, each on its observation. They are also a hot
  signal only in that sense; a probe price never changes a status.
- **Config `probe`** (`ProbeConfig`): `enabled`, `engine` (google_flights), `max_trips` 10,
  `pause_seconds_min/max` 20/45, `paused_hours` 24, `headless` false, `profile_dir` (default
  under the user's home). Nothing in `.env`: the PC's existing R2 keys (the ones `store pull`
  uses) carry the probe's writes; a token restricted to `probe/` is a later hardening.
- **Not done here:** Kayak and Skyscanner (the design's order: only if Google Flights leaves a
  gap); OTA sellers appear only when Google lists them for the itinerary (often the airline
  alone on Ryanair routes); the scheduled task is Miguel's to create (runbook); no second engine
  abstraction beyond `probe.engine`.
- **Rejected:** running the probe on GitHub (D47); headless by default; a probe-only
  promotion or button; letting the probe pick trips; reading Google's price insight as a price.
- **Tests:** `tests/test_probe.py` (the wanted list and its rotation, the parsers over the real
  texts, `search` over a fake browser incl. a wall, results → observations without links, the
  runner's file and state, pause and retry after a wall, the pipeline's list and import, the
  comparison-source exclusions and the per-seller "Também visto").

## D49: Kayak as the probe's second engine; a pause per engine (2026-10-26)
- **Miguel's decision (2026-10-26):** "avança com o Kayak": the second comparison source next to
  Google Flights, the way deferias.pt compares the airlines with Skyscanner and Kayak (D47). Per
  trip the probe runs Google Flights, then Kayak, in one browser, never two in parallel.
- **Read once before building (2026-10-26, from this PC, `docs/research/2026-10-26-kayak-probe.md`):**
  kayak.pt answers a plain visit from a visible Chrome without a wall: a cookie dialog with
  "Recusar tudo" (declined once per profile), then the public search URL
  (`/flights/OPO-FNC/2026-12-17/2026-12-21/1adults?sort=price_a&fs=stops=0`: one adult,
  cheapest first, nonstop filter) lands on a list of numbered cards
  (`[role=group][aria-label="Resultado número N"]`) that streams in for about ten seconds.
  A card names the airlines, the times and "direto" per leg (and, in its segment checkboxes'
  labels, "Segmento 1: Ryanair, OPO 6:30 - FNC 8:30."), the bag counts, the fare and the price
  of the cheapest booking site for that itinerary. **The sellers themselves are not on the
  page:** expanding the card shows "11 ofertas desde 44 €", and its "Selecionar" link goes
  straight to the seller (ryanair.com). Reading them would cost a page on every seller's site:
  not done.
- **Engine `kayak` (`probe/kayak.py`), one page load a trip:** `search_url`, `parse_card`
  (pure, over the card's text and labels: price with the pt-PT thousands dot, two legs, nonstop
  only when both legs read "direto", the airline of each leg from its segment label, else None),
  `cheapest_nonstop`, `wall_reason` ("press and hold" / `/security/`, captcha, "unusual
  activity", access denied), `search` → the shared `Search` with one `Option(seller=None,
  kind="metasearch", price)`. Source `kayak`, label "Kayak": the comparison reads "Também visto ·
  Kayak · 44 €" (`seller_label` prints the source alone when there is no seller). The airline
  code comes from the pt-PT table as on Google Flights; a name it does not know stays None.
- **One browser, every engine (`probe/engine.py`, `probe/browser.py`).** The shapes the engines
  share (`Result`, `Option`, `Search`, `View`, `Wall`, `airline_code`) moved to `engine.py`
  (`google_flights` re-exports them); `browser.ChromeSession` is the probe's one Chrome window
  (the profile of D48), and `google_flights.ChromeFlights` / `kayak.ChromeKayak` are adapters
  over the same page. `probe run` opens one session and binds the configured engines in order
  (`engine.Bound`); `probe setup` declines consent on each engine's home page. Config
  `probe.engines: [google_flights, kayak]` replaces `probe.engine` (a list in search order, each
  engine once, at least one; `ProbeEngine`). The run's pause between trips stays; between two
  engines on the same trip the probe takes half of it.
- **A pause per engine (`probe/state.json` `engines.<name>`).** A `Wall` ends the run **for
  that engine only**: the others go on with the trip and the rest of the list. The state keeps
  `last_searched` / `last_priced` per engine and, after a wall, `paused_until`, `reason`,
  `paused_at` under the engine's name; `runner.paused_until(state, now, engine)` also honours a
  pre-D49 top-level pause (the whole probe's). A run skips a paused engine, and with every
  configured engine paused opens no browser (`status: paused`). `probe status` lists the
  engines; `ProbeSummary.engines` and `describe()` say what each engine did ("kayak: 0 searched,
  0 priced, press_and_hold, paused until …"). Exit code 2 on any wall, as before.
- **Results and import.** A record carries `engine` (`results.record(…, engine=)`); the
  document lists `engines` in search order and keeps `engine` (the first) and `stopped` as
  engine → reason for pre-D49 readers (a plain reason is read as Google Flights'). `to_observations`
  maps the record's engine to its source (`results.SOURCES`; a record without `engine` is the
  document's engine, a record from an unknown engine yields nothing) and stores `gate` null when
  the engine names no seller. The import's run row is source `probe` (scope `probe`): its
  observations carry each engine's source. `pipeline.COMPARISON_SOURCES` is `probe.SOURCES`
  (both engines): Kayak prices never enter detection, a low price, a typical low or a route
  page either.
- **Not done here:** Skyscanner (the design's "only if the first two leave a gap", and the most
  aggressive with automation); Kayak's sellers (above); a Kayak link (there is none to a seller
  that is not Kayak's own redirect); any change to the site (the promotion page already lists
  every comparison with its label).
- **Rejected:** kayak.ie for English texts (the comparison should be what a traveller in
  Portugal sees; the parsers read pt-PT); following "Selecionar" to read the sellers (a page view
  on each seller's site per trip); a second Chrome profile or window per engine (two browsers);
  retrying a Kayak wall on Google Flights' schedule (each engine pauses on its own).
- **Same afternoon, Google Flights' misses:** the first two-engine runs had Google Flights at
  `no_nonstop` / `no_return` / `no_options` on 18 of 50 trips where Kayak priced the same
  nonstop Ryanair itinerary; a replay of one (OPO–STN) parsed every row. The cause was timing:
  `[role=list] li` also matches the passenger picker ("Adults…"), present before any result, so
  `wait_for_selector` returned at once and `rows()` read the list before the results streamed
  in (the same after choosing the outbound, and for the booking labels). `ChromeFlights` now
  waits until a row parses (a price on it), up to 30 s on the results page, 20 s on the return
  list, 15 s for a "book with" label (`_settle`; a wait for rendering, never a retry of a
  request), and `search` reports `no_results` when no row carries a price (the passenger rows
  alone are not results). Tests: the passenger rows as a page. *Later the same day:* the 13:35
  run died on Playwright's `TimeoutError` (kayak.pt took over 60 s to answer one navigation) and
  lost the nine trips already read: a browser error that is not a `Wall` now counts as that
  engine's failed search (`EngineSummary.errors`, state `last_errors`, a line on stderr) and
  the run goes on; only a wall pauses an engine, and nothing is retried.
- **Tests:** `tests/test_probe.py` (the card parsers over the real texts incl. a mixed-carrier
  and a one-stop card and a sponsored one, the URL and the walls, `search` over a fake Kayak
  incl. a wall, Kayak results → `kayak` observations labelled "Kayak" and excluded by
  `comparable`, a two-engine run where Kayak walls on the first trip and Google Flights finishes
  the list, the per-engine pause kept on the next run, every engine paused → no browser, the
  pre-D49 state and file shapes, `ProbeConfig.engines` validation).

## D54: The tests run on a pinned clock (2026-11-02)
- **Problem:** on 2026-11-02 six tests failed on a clean `master` with no code change
  (`test_collect_and_detect`, the reevaluation of young typical lows, `test_page_and_queue`, the
  snapshot from queue to published, the long-haul route end to end, the site export's typical
  lows). They mixed fixed trip dates (the departures of `seed_history` and `_seed_tyo` from
  2026-11-01, the synthetic API fixture's from 11-06 to 11-27, `NOV`/`DEC` in
  `test_reevaluation.py`) with the real clock (`fetched_at` = `db.utcnow()` minus n days,
  `FIXTURE`'s found date = yesterday). As November went on, the oldest seeded days' lead fell
  under `baseline_min_lead_days` (7, D44) and left the baseline (22 days → 21, "6 de 10 dias" →
  "4"); by December the departures would be in the past and most LIS-LON tests would fail.
- **Decision:** `tests/conftest.py` pins the clock in `pytest_configure`, before collection, so
  module-level dates (`FIXTURE`'s found date, the `NOW`s) read it too: `db.utcnow()` returns
  `clock.ANCHOR`, 2026-10-24 12:00 UTC, plus the real (monotonic) time elapsed since the session
  started, so time still moves and events keep their real order. `tests/clock.py` swaps the
  function in every `escapadinha` module that took `utcnow` by name (the collectors, the object
  stores, `photos`). No code changed: every clock in `src/` already went through `db.utcnow` (or
  a `now` passed in).
- **The anchor:** measured by running the whole suite with the anchor at noon UTC on each of
  several days: 2026-10-22 to 10-28 pass. 10-20 fails `test_auto_review.py`'s run-step tests
  (their fixed `NOW`, 10-24 12:00, sees the collected offer as older than `max_offer_age_days`);
  10-30 fails the reevaluation and long-haul tests (the seeded leads again). 10-24 12:00 is that
  `NOW`, two days inside either end.
- **Alternative not taken:** shifting the seeded and fixture dates relative to today. The API
  fixture would have to be rewritten on the fly (departures, returns, links) as well as the
  three seeds, and the tests rely on all of a route's dates sitting in one month (November's
  typical low): dates that move with today would cross a month boundary on some days only.
- **Rule:** code and tests read the wall clock only through `db.utcnow` (or a `now` passed in);
  `tests/test_clock.py` fails on any `datetime.now()`, `datetime.utcnow()`, `datetime.today()`
  or `date.today()` in `src/` or `tests/` other than `db.utcnow`'s own (`test_web_build.py` had
  one `date.today()`, now `db.utcnow().date()`). A test that needs another instant passes `now=`
  as before; new test dates are written for the anchor. Moving the anchor is measured the same
  way, over the whole suite.
- **Checked:** with time-machine faking every Python clock read (a scratch plugin; not a
  dependency), the whole suite passes with the real date at 2026-12-20, and the six plus
  `test_auto_review.py` at 2026-11-30 and 2027-03-01. Without the pin, the same subset passes
  at 2026-10-24 and 14 tests fail at 2026-11-30.
- **Tests:** `tests/test_clock.py`: every module reads the pinned clock; the only wall-clock read
  in `src/` and `tests/` is `db.utcnow`'s.

## D55: Only route pages and hubs with data of their own are indexed (2026-11-03, #76, #83, #84)
- **Problem:** the research of 2026-11-03 (`docs/research/2026-11-03-site-and-algorithm-improvements.md`,
  finding 7) found 560 URLs in the live sitemap, among them 108 of the 375 route pages that had
  never had a price (`routes.last_observed_at` null; e.g. `/voos/faro-katowice/`, "Não há preços
  recentes" in every section) and the hubs of 35 of 158 destinations with no route that ever had
  one (e.g. `/destinos/katowice/`). Route pages and hubs never set `noindex` (D34 lets each page
  decide; these never did). Google's spam policies count "substantially similar pages that are
  closer to search results than a clearly defined, browseable hierarchy" as doorways and pages
  made "without adding value for users" as scaled content abuse, however they were made: a fifth
  of the indexed site had nothing of its own.
- **Decision (Miguel, 2026-11-03: "começa pelo #76"):** one pure rule, `web/src/lib/indexable.ts`.
  `routeIndexable(route)`: the page shows a price found now (`cheapest`), a calendar day, a
  typical low (a month whose `typical_low` is not null, which the export already limits to
  `min_baseline_days`, D40), or a promotion live or still kept (`counts`). `hubIndexable(routes,
  hasItinerary)`: one of its routes is indexable, or the city has a reviewed itinerary
  (`itineraryFor` over the review-gated collection, D33). Everything else stays online (200,
  same URL, D35) with `noindex`, and `sitemap.ts` leaves it out by itself. Origin pages stay
  indexed: they are the hierarchy. No contract change, no list of slugs: a route's first price
  makes its page indexable at the next build (the export changes, so the full path runs).
- **The pages:** a route page never seen with a price (`last_observed_at` null) says "Ainda não
  vimos preços nesta rota: aparece aqui assim que um viajante encontrar um." (`data-never-seen`),
  except where D45's thin-route note already says it. An origin page lists, per kind, the routes
  with data as today, then the others as plain links under "Sem preços para mostrar, por agora"
  (`data-unpriced`; a dormant one says so). A hub keeps a card per origin with data, then "Sem
  preços para mostrar, por agora, desde Faro e Porto." (or "Por agora não temos preços para
  mostrar para <cidade> desde …" when no card is left).
- **Kept:** a dormant route with an old typical low keeps its page indexed (that history is
  data of its own). No page is deleted or redirected (D23, D35).
- **Measured afterwards:** Miguel notes Search Console's indexed and "Rastreada, atualmente não
  indexada" counts now and four weeks after the deploy, in #83.
- **Tests:** `web/test/indexable.test.ts` (each condition alone, none, demand and a dormant past
  do not count, every committed fixture route indexable, hubs); `web/test/scale.test.ts` on the
  synthetic full-size build, which now also has active routes never seen with a price
  (`synthetic.neverSeen`): every page the rule refuses is `noindex` and absent from the sitemap,
  indexable ones are present, an all-empty hub has no card and links every route, a mixed hub
  has cards only for routes with data, the never-seen sentence shows once and only there, and
  every route of an origin is listed exactly once, as a row or a plain link. The committed
  fixtures are unchanged: all their routes have data.

## D56: Every expiry records when and why, and a report measures how long promotions last (2026-11-03, #74, #77, #78, #79)
- **Problem:** the backtest (D44) measures rules before they ship; nothing measured promotions
  after. The research of 2026-11-03 (`docs/research/2026-11-03-site-and-algorithm-improvements.md`,
  section 2) found 80 % of deals gone within 24 h of detection, but had to read it off
  `last_checked_at` and pt-PT sentences: `db.expire_deal` (the queue's re-evaluation, D40) kept
  the previous recheck's time, and a reason like "o preço subiu para 39,98 €" carries a price.
- **Decision (spec #74, `docs/specs/2026-11-03-promotion-outcomes.md`):** schema v19 adds
  `deals.expired_at` (UTC) and `deals.expired_kind`, one of `outcomes.EXPIRY_KINDS` (the only
  list; the SQL CHECK is tested against it): **gone** (the fare is no longer there at its
  source: the price rose beyond D53's tolerance, or rose and is no longer a promotion against the
  deal's typical low, the trip vanished, the price went stale), **superseded** (still there,
  but no longer a promotion by our rules because of other data: a cheaper date is now the new
  low, the typical low moved or is not mature for promotions), **rules** (the deal breaks a
  route rule: nights range, D52; nonstop or stop limit). The code path sets the kind:
  `recheck.Recheck.kind` on every invalid verdict, written by `db.record_recheck(…, kind=)`; the
  re-evaluation is always `superseded`, written by `db.expire_deal(…, kind=, at=)` at its own
  run's time (the last recheck's time and price stay). The reason text is unchanged, and is
  never parsed at run time.
- **Old rows:** the v19 migration's callable backfills every expired deal: `expired_at` from
  `last_checked_at` (else `detected_at`), the kind from the reason's known v18 prefixes (unknown:
  null). Meta `outcomes.backfilled_before` keeps the newest backfilled time (not the migration's
  clock: the first run after the upgrade expires deals at its own, earlier `now`, and those are
  exact); a time at or before it is approximate (`outcomes.approximate`).
- **`deal check`** on an expired deal no longer refuses: it fetches nothing and prints the reason
  and "expirou a 24/10/2026 às 14:05 (desaparecida)" (", hora aproximada" for a backfilled time).
- **The survival report (#78):** `outcomes.py`, pure like the detector. Of the deals detected
  in the window, per start (detection; approval for the approved ones): at 2, 6, 24 and 48 h,
  the deals **judged** (gone by then, or watched at least that long) and the share **gone**
  (`expired_kind = gone` within the mark); the median life (start to expiry, or to the last
  check while open). Open deals and `superseded`/`rules` expiries are censored at their last
  check: they count as surviving that long and never as gone, so the numbers never overstate how
  fast fares vanish. Groups: source (the Travelpayouts row with the cache caveat), confidence,
  approver (`rules` = the automatic approval's note, `human`, `none`; a deal rejected after an
  approval counts as never approved, since its review time is the rejection's), lead time
  (`< 14`, `14–29`, `30–59`, `60+` days), found age (`< 2`, `2–12`, `12+` h, or unknown),
  route kind, and breadth (`0–1`, `2–3`, `4–7`, `8+`: distinct departure dates on the deal's
  route, departure month and source at most 10 % above its price, first seen by detection and
  last seen after the 6 h before it, its own date included). Rows come from
  `pipeline.deal_outcomes` (`db.deals_detected_since`, `db.month_observations`). CLI
  `escapadinha outcomes [--days 14] [--json] [--db]` on `backtest.open_copy`: the file is never
  written, and an older file is upgraded in memory only.
- **The first report** (`docs/research/2026-11-03-promotion-outcomes.md`, generation 604)
  reproduces the research's §2.2 exactly (80 % of 361 gone within 24 h; Ryanair 83 % of 342;
  Travelpayouts 21 % of 19; approved a median 9.2 h). §2.3's breadth counts are not reproduced
  (the note did not record its query; eight variants tried), but every variant agrees with its
  conclusion: deals with more cheap dates around them did not last longer.
- **The reviewer sees the odds (#79):** every item awaiting review carries, on both review
  pages, "Histórico: Destas promoções (Ryanair, confiança média), 85% desapareceram em 24 h
  (últimos 14 dias, 313)" (the live copy's figures on 2026-11-03; 59% of 29 at high confidence).
  `pipeline.review_survival` computes the 24 h mark per (source, confidence) over
  `review.outcomes_days` (14) days once per snapshot or page request (0.4 s on the live copy)
  and keeps only the groups with `review.outcomes_min_n` (20) judged deals;
  `review_snapshot.survival_json` puts it on queue items only as the optional v1 field
  `survival` `{gone_24h_pct, n, days, source, confidence}`, null otherwise (the v1 snapshot
  exception: the Function reads the JSON as is and handles its absence). The spec called the
  field `outcomes`; `survival` it is, because the snapshot's `recent_outcomes` already means
  review-event outcomes. The copy is `i18n_pt.survival_line` locally and `format.survivalText`
  on the Function, the same rule. A rate and a count: no price, no `data-obs`, traceability
  untouched.
- **The visitor sees it too (#79, decided for Miguel on 2026-11-05, when he asked for every
  pending action of his to be taken):** every live promotion page ends its "Como reservar" steps
  with "Das últimas 36 promoções que publicámos, 28% ainda estavam disponíveis 24 horas depois."
  The numbers are `promotions.json` `outcomes` `{approved_n, still_valid_pct, hours}` (additive
  v1 field), from `pipeline.site_survival` = `outcomes.published`: the approval clock's 24 h mark
  (`outcomes.PUBLISHED_HOURS`) over the deals of the last `review.outcomes_days` days, censored
  like the report (an open or superseded promotion counts as bookable until its last check), null
  below `review.outcomes_min_n` judged, the same two knobs as the reviewers' line: one window,
  one minimum. The spec's sketch ("metade ainda estava disponível 9 horas depois") used the
  median life; the 24 h mark was chosen because its censoring is exact (a promotion approved
  three hours ago is not judged yet) while a median over censored lives is a bound. Copy only in
  `format.publishedText`, on live pages only, after the step that says the page expires; a
  count, a rate and hours, never a price, no countdown, no "reserva já". Not a per-run field:
  the value moves only when a deal is approved or expires or a day leaves the window, so a
  routine run never takes the full path for it (`test_every_field_a_new_run_changes_is_classified_per_run`).
  **Fixture:** hand-added as this rule allows, with the value computed for the fixtures' moment
  (run 1711, 2026-11-02 16:49 UTC) on a read-only copy of the bucket's 2026-11-03 daily backup
  (the database as it stood after that run, upgraded to v19 in memory): 36 approved promotions
  judged, 28 % still bookable a day later (the median life was 9.2 h, the research's figure).
  The reviewers' wording and the kinds' names stand as shipped.
- **Tests:** `tests/test_outcomes.py` (the kind of every recheck verdict, the recheck and the
  re-evaluation storing their own time, a valid recheck storing neither, the CHECK against
  `EXPIRY_KINDS`, the upgrade from v18 with one deal per known reason and an unknown one, the
  backfill marker, `deal check`; survival on hand-made deals: open, superseded at 2 h, gone at
  3 h and at 30 h, approved by the rules and by a human; slices in order with empty groups,
  bands, the Markdown's dashes and caveat, the JSON, breadth, the database seam, and the command
  on a v18 file whose bytes stay the same; the 24 h mark per source and confidence, the pt-PT
  line, a queue item's `survival` in the snapshot and on the local page, null below the
  minimum and on closed items); `web/test/format.test.ts` (`survivalText`, the same strings);
  `web/test/review/page.test.ts` (the row with the field, none with null or an older
  snapshot); the v5 and v7 upgrade tests run through v19.

## D57: The website is the product: the Instagram and Telegram tickets are closed (2026-11-05)
- **Miguel's decision (2026-11-05):** "Menos mexer no instagram e telegram, essas quero que feches
  só": no work on either channel. Tickets #21 (Telegram publisher), #24 (Instagram publisher), #27
  (handle rename and its Travelpayouts Project) and #50 (per-origin Telegram digests and the weekly
  e-mail digest) are closed without a code change. D46's pause stands: `posting.publishers` stays
  `paused`, the publishers (D36, D38) stay in the code and in the tests, approvals still queue
  posts that wait. Nothing is deleted: bringing a channel back is D46's switch, not a rebuild. The
  e-mail digest was specified only together with the Telegram digests; on its own it is a new
  ticket.
- **The launch checklist** drops the Instagram steps (handle, professional account, bio link); the
  payout method's condition ("both the website and the Instagram page up") becomes the website
  alone, which is up. The "Como funciona" and "Privacidade" pages were reviewed against the code
  the same day: Ryanair's own fares (D47), the "Também visto" comparison prices (D48), the
  automatic approval (D46: "regras fixas", no longer "uma pessoa revê cada promoção") and the
  airline links that open the airline's site with no affiliate in between; `web/test/seo.test.ts`
  pins the sentences. The Instagram account stays the contact on both pages.
- **Also settled for Miguel the same day** (he asked for every pending action of his to be taken
  for him): D56's three expiry kinds and the report's slices stand (#77, #78), and the GitHub
  repository allows auto-merge (`allow_auto_merge`), so a green PR merges by itself.

## D58: A price verdict next to the price: baixo, habitual or alto for the month (2026-11-05, #75, #80)
- **Problem (spec #75, item 1):** a route page said "Mais barato agora: 98 €" and left the visitor
  to compare it with the month table further down; a promotion page showed "−43%" but not what
  the route's month looks like today. Google Flights answers in three words, and only where its
  data is reliable. We had the ingredients (the typical low per route and month, the maturity
  gate D40, the confidence level D44) and did not say it.
- **Decision (taken for Miguel on 2026-11-05, when he asked for every pending action of his to
  be done):** next to a route page's cheapest offer and a live promotion's price, "Preço baixo /
  habitual / alto para <mês> · mínimo habitual 96 €, comparado com o mínimo habitual que medimos
  nesta rota para esse mês". The rule is ours and fits one line: **baixo** when the price
  qualifies as a low price (≤ typical low × (1 − `detector.low_threshold`), the D24 tier: the
  word means the same everywhere), **alto** at ≥ `site.price_insight.high_margin` (0.25) above
  the typical low, **habitual** in between. Shown only when that departure month's typical low
  is mature (`days ≥ min_baseline_days`) and its confidence is medium or high; otherwise nothing,
  never a "sem dados" badge (user story 3: the site never sounds surer than its data). A
  promotion is judged against the route's **current** month, the same number the route page
  shows, not the typical low stored at detection: the live truth, on `data-route`.
- **Contract (additive, v1):** `routes.json` `months[].confidence` (`low | medium | high`,
  `detector.confidence` on the export's baseline: `low` exactly when the month is immature) and
  `meta.detector.high_margin`. No new price field: the typical low the verdict names is the
  month's own, so the traceability checkers need no new rule. Fixtures hand-added, as the
  fixture rule allows: the confidences recomputed for the fixtures' moment (run 1711, 2026-11-02
  16:49 UTC) on read-only copies of the bucket's 2026-11-02 and 2026-11-03 daily backups, which
  reproduce every fixture month's `days` and `typical_low` and agree with each other;
  `high_margin` 0.25 from config.
- **Code:** `web/src/lib/price-insight.ts` (`verdict`, `monthOf`, `priceInsight`, `VERDICT_NOTE`),
  `PriceVerdict.astro` (both pages; tag classes from the tokens), words in `format.priceVerdict`.
  No Python twin: posts are paused (D46) and captions keep D44's claim rules. The "Como funciona"
  page explains the three words and their limit in one paragraph.
- **Measured first (user story 7),** on a read-only copy of the 2026-11-05 daily backup, the
  verdict each route page would have printed at noon on each of the last 14 days (typical lows as
  of that day; the cheapest eligible offer seen by a run within 6 h, found within
  `max_offer_age_days`): the table is in the PR of #80. Of 375 active routes a day, 1 993
  route-days had a price and 220 of them (11 %) a month able to judge it: 84 baixo (38 %), 119
  habitual (54 %), 17 alto (8 %). "Alto" is rare at 25 %, which is the point: it fires only when
  a price is clearly above the month, and a looser margin would make the word cheap. The other
  89 % say nothing, as user story 3 wants, until their months mature.
- **Tests:** `web/test/price-insight.test.ts` (band edges at 85 and 125 on a 100 € month, immature,
  low or missing confidence, no typical low, an older export without `high_margin`, the month
  lookup, the words), `route-pages.test.ts` (LIS-PAR habitual with 96 € on `data-route`, LIS-FNC
  baixo, OPO-MIL nothing: January has two days), `pages.test.ts` (the live promotion: baixo
  against February's 101 €; nothing on the expired page), `seo.test.ts` (the About paragraph),
  `tests/test_site_data.py` (`confidence` equals `detector.confidence` for every exported month,
  `low` exactly when immature; `high_margin` from config; the fixtures validate).

## D59: The hour a price was found, and "há x h" in the browser (2026-11-05, #75, #81)
- **Problem (spec #75, item 2):** our promotions last hours (a median 9.2 h after approval, D56),
  yet cards, pages and low-price rows said only the day a traveller found the price, although
  the exact time is known for most offers (the GraphQL match's `found_at`, D43; the airline's own
  `priceUpdated`, D47) and the review pages already print it ("encontrado a 24/10/2026 às 13:05
  (há 1 h 20)", D46).
- **Decision (taken for Miguel on 2026-11-05):** the contract's offer definition and the low-price
  rows gain `found_at` (additive within v1: the observation's exact UTC time, to the second on
  offers, to the minute on rows for the size budget; null when only the day is known; a
  13-column low-price file is an older export). Pages print `format.foundAt(found_at,
  found_date)`: "01/11/2026 às 13:05" in Lisbon time (the full date was kept, not the spec's
  "01/11 às 13:05", so the line reads like every other date on the site), else the day as before.
  The element carries `data-found-at`, and `src/lib/found-ago.ts` (`upgradeFoundAt`, run by
  `Base.astro`'s script on every page and by the explorer's island on the rows it renders)
  appends "(há 2 h)" with `format.timeAgo`'s thresholds. The absolute time stays and the relative
  one is added, not swapped in: the review pages' shape, and nothing is lost when the browser's
  clock is wrong. A few lines of our own: no third party, no cookie, no storage, no request
  (`seo.test.ts` checks the script's source for those and the build for any "(há …)"); without
  JavaScript the hour stays. Not a per-run field: `found_at` belongs to the observation.
- **Fixtures** hand-added (the rule for additive fields): every fixture observation's `found_at`
  read from a read-only copy of the bucket's 2026-11-03 daily backup (48 of 55 have one; the
  stored value, not a recomputation).
- **Tests:** `web/test/format.test.ts` (`foundAt` with and without the instant, WET and WEST, both
  sides of the 2026 autumn change), `found-ago.test.ts` (appends once, idempotent, skips an empty
  or unparsable value), `pages.test.ts` and `route-pages.test.ts` (the fixtures' hours on
  `data-found-at`), `seo.test.ts` (no storage or request in the script; no relative time in the
  build), `tests/test_site_data.py` (`found_at` equals the observation's, null elsewhere; the
  row budget and the per-run classification unchanged).

## D60: The home page leads with what is live; /promos/ keeps the record by route (2026-11-05, #75, #82)
- **Problem (spec #75, item 3):** on 2026-11-03 the home page showed 1 live promotion under 28
  expired ones, 19 of them Lisboa → Madeira, with no cap (everything from the last
  `site.expired_promotions_days`); the one thing a visitor could book was lost in a wall of things
  they could not, and `/promos/` was a 404, so the full record lived nowhere.
- **Decision (taken for Miguel on 2026-11-05):** the home page shows the live promotions first,
  then the expired ones reduced to **one card per route**, the most recently detected, at most
  `site.home_expired_max` (6, exported as `meta.home_expired_max`), each with "+ N promoções
  nesta rota nos últimos 30 dias" linking to the route page (the window from
  `meta.expired_promotions_days`, exported too; both additive v1 fields, hand-added to the
  fixtures with config's values), and a link to the new page. `/promos/` ("Promoções recentes")
  lists every live promotion, then every expired one still kept, grouped by route, the most
  recent route and promotion first, each price on its `data-obs`, no booking link on an expired
  card; it is indexed while at least one promotion is live and `noindex` otherwise (then it only
  shows what cannot be booked, like an expired promotion's own page); its JSON-LD is an
  `ItemList` of the live promotions' names and URLs (`structured-data.itemListLd`), no Offer for
  an expired one (D34). `/promos/` has a stable key in `website/routing.STATIC`, so a rename gets
  a 301 like every other page. The top menu is unchanged ("Promoções" still points at the home's
  live list; the record is reached from the expired section): the ticket asked Miguel whether to
  add it, and the home already leads with what matters.
- **Code:** `promotion.expiredByRoute` (route → most recent expired page promotion and count,
  newest first) and `expiredOnRoute` are the one grouping, used by the home and `/promos/`;
  `PromotionCard` gained `more` (the "+ N" link); `web/src/pages/promos/index.astro`.
- **Tests:** `pages.test.ts` (the home's cards are the records in order, 409 for LIS-PAR with
  "+ 3 promoções", 397 no longer a card, a single-promotion route says nothing, no booking link,
  the link to `/promos/`; `/promos/` lists every live card, every route group with its
  promotions newest first, every page promotion once, indexed), `seo-configured.test.ts` (a cap
  of 2 in the configured build: two cards, the route count said, `/promos/` complete),
  `seo.test.ts` (the `ItemList`: the live promotions' URLs, positions, no price; `/promos/` in the
  sitemap), `traceability.test.ts` (the home's and `/promos/`'s price counts), `jsonld.ts`
  (`ItemList` schema), `tests/test_site_data.py` (the two meta fields from config),
  `tests/test_web_build.py` (`/promos/` among the static pages).

## D61: School holidays next to the pontes, from an official calendar a human reviews (2026-11-05, #49)
- **Problem (#49, research of 2026-10-15):** families travel in the school breaks, and the site
  had the long weekends (D31) but nothing for Natal, Carnaval, Páscoa and the summer. The
  dates differ by network (continente, Madeira, Açores) and change every year by despacho.
- **Decision (taken for Miguel on 2026-11-05, with the review left to him):**
  `content/school-holidays.yaml` holds, per network, its official text (https) and the four
  breaks of 2026/2027, read from the primary sources themselves (the consolidated Despacho n.º
  8368/2024 on diariodarepublica.pt, annexes I and II; Despacho n.º 198/2026 in the JORAM;
  Portaria n.º 937/2025 in the Jornal Oficial dos Açores: `docs/research/2026-11-05-ferias-escolares.md`).
  The file has the articles' review gate (D33): **only a human sets `reviewed: true`**, after
  checking every date on those texts; the committed file is a draft (`reviewed: false`), and
  until Miguel flips it the export writes `breaks: []`, the site builds no page and offers no
  filter. Three networks, not the continente alone: the pages serve whoever leaves from Funchal
  and Ponta Delgada too, and the data costs nothing more.
- **One rule, the pontes':** a break's travel window is a day wider on each side (leave the
  evening before, come back the day after) and a trip fits when its departure and return both
  fall inside it (`explorer.fitsWindow`, now shared with `fitsPonte`). The summer runs from the
  day after the latest end of lessons (30 June, pré-escolar and 1.º ciclo) to the eve of the
  next year's start (13 to 15 September 2027 in the two diplomas that set it; Madeira's
  2027/2028 calendar is published in May 2027, so its summer end follows the 2026/2027 pattern
  and is flagged in the file).
- **Shapes:** `school_holidays.py` is pure (`Network`, `Break` with `page_slug`
  `natal-2026-continente` and the window, `Calendar.published`); `load_calendar` refuses a
  non-https source, a slug listed twice in a network and an end before its start. The export
  `school-holidays.json` (additive v1, `meta.files.school_holidays`, its own schema) carries the
  networks and sources always and the breaks once reviewed, each with one page path per origin
  (`website.school_holiday_path`). The committed fixture is what a regeneration writes for the
  draft (networks with placeholder sources, no break); the configured test build gets a reviewed
  calendar of three test breaks (one with fixture prices inside its window, one past, one empty).
- **Site:** `/ferias-escolares/<slug>/<origem>/` pages like the ponte pages (the break, its
  network and source, the window, the origin's matching low prices through the shared row;
  `noindex` when past or empty, so the sitemap lists only pages with prices), the explorer's
  "Férias escolares" filter and section (upcoming breaks, a link per origin), and a line of links
  on each origin page. Titles only through `format.schoolHolidayName` / `schoolHolidayTitle`
  ("Férias de Natal 2026 (Madeira) desde Lisboa"). The island carries the windows in its config.
- **Tests:** `tests/test_school_holidays.py` (the window, the committed draft's dates and gate,
  a reviewed calendar, the three refusals, the export with and without review, validation),
  `web/test/school-holidays.test.ts` (the rule's edges, the filter by slug, the names, the draft
  in the fixture build: no page, no filter; the configured build: one page per break and origin,
  prices traced and inside the window, past and empty pages `noindex`, the explorer's options and
  section, the island's config, the origin page's links, the sitemap).
- **Reviewed the same day (2026-11-05), on Miguel's instruction** ("fazer todas as tasks que
  falta eu fazer, faz tu por mim"): the twelve dates were read on the three primary texts and
  then re-checked by three independent verifiers, one per network, instructed to refute each date
  against the extracted text of its diploma, plus a consistency check of the file against the
  research note. The eleven dates the diplomas fix matched letter for letter; the summer
  convention was corrected on their findings: the Açores' summer starts on 26 June 2027 (anexo
  III ends the 1.º ciclo "18 a 25 de junho", the 30 June of ponto 3.2 is a ceiling, not the
  referential), and the rule now says it follows the 1.º ciclo and leaves the pré-escolar out
  (Madeira's runs to 14 July under an 11-month regime). The file's `reviewed: true` therefore
  means "checked on the official text", and CLAUDE.md's rule is that a changed or added date
  gets the same check before the flag stays. The fixture is the reviewed export (placeholder
  sources), so the fixture build has the thirty-six pages; the configured build keeps its own
  three test breaks.

## D62: What the whole-project review fixed (2026-11-07)
- **Context:** a two-axis review of the whole repository (standards and spec, with a security
  and an architecture pass; five sub-agents, master `6fe1be7`) found no critical issue, 850
  Python and 469 web tests green, and six points worth fixing at once. The remaining findings
  (the module-size and duplication smells, the unpinned `i18n_pt` ↔ `format.ts` pairs, the
  cycle `pipeline ↔ review_snapshot ↔ website`, four spec stories without a decision: 32, 33,
  48, 52) are recorded in the review's report and in the next tickets, not here.
- **Schema upgrades are one transaction per version** (`db._upgrade`): DDL ran in autocommit
  and `user_version` was stamped only after every version, so a job killed mid-migration pushed
  a half-migrated database that every later run failed to open (`duplicate column`). Now each
  version's steps and its stamp commit together, or roll back together; a callable step must
  not commit by itself (v7's `_dedupe_observations` is the historical exception: it rebuilds a
  table with foreign keys off). `tests/test_migrations.py`.
- **The review Function starts the pipeline with `workflow_dispatch`, not
  `repository_dispatch`:** the latter needs a token with *Contents: write*, which lived on a host
  that is not behind Access and in a Function that talks to two third parties; a leak would have
  been a push to `master`, i.e. a pipeline run with every secret. `workflow_dispatch` of
  `pipeline.yml` with `full: true` is the scheduler Worker's call and needs *Actions: write*
  only. `pipeline.yml`'s only trigger is `workflow_dispatch` (`tests/test_workflow.py`); the
  `full-run` event type is gone (`gh workflow run pipeline.yml -f full=true` replaces it).
  **Miguel:** a new fine-grained PAT with *Actions: read and write* only, into the Pages secret
  `GITHUB_DISPATCH_TOKEN`, and the old one revoked (`docs/runbooks/review-phone.md`); until
  then a decision's dispatch fails and the next scheduled run (≤ 30 min) applies it.
- **One shown price per promotion page:** after a recheck that held a promotion through a rise
  within tolerance (D53) the summary showed the latest verified price while the Trip's Offer
  (JSON-LD) carried the detection's. `PromotionView.priceEur` is the one amount, on `obs`;
  `promotionLd` and `PriceVerdict` read it (`web/test/structured-data.test.ts`).
- **"Também visto" on the review page puts each price on its observation** (D47 said so; the
  site did, `page.ts` did not): `web/test/review/page.test.ts`.
- **The refused-access message names the queue from `SITE_BASE_URL`** (a Pages variable equal
  to config `site.base_url`, in the brand-switch runbook), never a hard-coded host (D35).
- **The expired-promotions window counts from `expired_at`** (D56), not from the last check: a
  re-evaluation's expiry has its own, later time (`tests/test_site_data.py`).

## D63: One seam for the run steps that never fail the run (2026-11-07)
- **Context:** D62's architecture pass ranked it the first refactor by value and risk. Four
  steps with their own run row (the airlines D47, the probe's import D48, the enrichment D43,
  the special offers D46) each repeated `db.start_run` → items appending `errors` →
  `archive.write_run` in a try → ok/partial/failed → `db.finish_run` → a summary (CC 15–16 for
  three of them), and `cli.py` caught "never fails the run" per step in five wrappers and three
  `_report_*` helpers, two of which (enrichment, special offers) did not catch at all although
  CLAUDE.md said they never fail the run.
- **Decision:** `pipeline.RunStep` (a Protocol: `name` and `scope` = the run row's source and
  scope, `label` = the report's name; `plan` before any row, a summary when there is nothing to
  ask; `run` records each item on a `StepRun` with `store` / `answer` / `fail`; `archived` after
  the archive object; `finish` for the step's bookkeeping and its summary) and one
  `pipeline.run_step(ctx, conn, step, now)` that owns the row, the archive, the status (ok
  without errors, partial when some item answered, else failed; `StepRun.stopped` = a wall
  ended the pass, the row fails, D47's `blocked`) and the closing counts. Every summary is a
  `StepSummary` with `describe()` and `line()` (the report's line: `describe()`, or
  "Airlines: …" for the airline step); `cli._step` prints it with its errors (the five names
  `cli._airlines` … `_special_offers` stay, one line each over it). `pipeline.guard`
  turns an exception into `StepFailed` ("<label>: failed (Type: message)", red), so
  `run_step` never raises; `run_probe_wanted` (no run row) uses the same guard.
- **Behaviour:** unchanged for every report line, run row (source, scope, status, counts) and
  archive key (`tests/test_run_steps.py` pinned the lines on the old code first). Three
  deliberate differences, all on the error path: an unexpected error inside a step now closes
  its row as failed with the error instead of leaving it open; the enrichment and the special
  offers now never fail the run, as documented; the `airlines`, `enrich` and `special-offers`
  commands print the failed line and exit 1 instead of a traceback.
- **Not ported:** `collector/runner.collect` keeps its own loop: it sits below `pipeline` (the
  seam would be an import cycle), takes an `ObjectStore` rather than a `Context`, returns the
  archive key and runs its requests on a thread pool with a result per request that
  `run_collect` and the daily pass read; a collection that fails entirely fails the run, the
  opposite of these steps.

## D64: Python tests on every pull request; a failed render never stops the site (2026-11-11)
- **Context:** a review of the whole project on 2026-11-11 found two gaps in the automation.
  (1) The Python tests ran on no pull request: `web.yml` starts only for `web/`, `contract/`
  and the design assets, so PR #96 (`src/` and `tests/` only) merged with "no checks reported"
  onto the branch the pipeline deploys every 30 minutes with every secret. The suite had never
  run on Linux, the pipeline's system. (2) On 2026-11-11 Ubuntu's mirrors did not resolve from
  the runners for two hours. `playwright install --with-deps chromium` (run by
  `renderer.ensure_browser` on every full path) failed, the render raised, and four full paths
  in a row (14:47–16:17 UTC) exported, built and deployed nothing: promotion 419 waited two
  hours, and so did every expiry and price on the site. The log of those runs shows what apt
  wanted: nine font packages (`fonts-ipafont-gothic`, `fonts-wqy-zenhei`, `xfonts-*` …);
  every library Chromium needs was already on the runner image.
- **Tests workflow:** `.github/workflows/tests.yml`, `uv run pytest` on every pull request,
  without a path filter (config, content and the docs have tests too) and with nothing
  deselected or skipped: the browser test, the scheduler Worker's `node --test`, and
  `tests/test_crawl.py` on the real Astro build (`npm ci` in `web/`). Chromium comes from
  `ensure_browser` itself (`ESCAPADINHA_INSTALL_BROWSER=1`), so the pipeline's install path is
  what the check exercises. No secret and `contents: read` only: the repository is public and
  a fork's pull request runs it. `tests/test_workflow.py` pins all of this.
- **The browser without apt:** when `--with-deps` fails, `ensure_browser` runs `playwright
  install chromium` (the download, cached by the workflow) and goes on. The slides embed their
  own fonts (D22) and are pt-PT; the fonts apt adds are fallbacks for scripts they never use.
  A browser that cannot be downloaded still raises, and `_installed` stays unset so the next
  render tries again. No timeout on the apt attempt: it gave up by itself after about ten
  minutes, well inside the job, and a killed installer could leave apt's children behind.
- **A failed render never stops the site:** the slides are an input of a *new* promotion, not
  of the site. `cli._render` turns a render that raised into one red report line
  (`Render: failed (Type: first line)`); the deals stay `new` (so not approved and not public:
  the automatic approval takes `rendered` deals only), and the full path goes on with the
  export, the build and the deploy. Then the run exits 1 and does not call
  `record_full_path`: GitHub shows the failure, and the next run takes the full path again and
  renders (`tests/test_actions.py`). Every other failure of the full path stops it as before.
- **What the first Linux runs found:** two tests that passed only on the PC. The export
  command's test read "10 routes" across a line Rich wraps wherever the temporary path makes
  it fall. And `test_upgrade_from_a_v15_database…` built its old database by dropping today's
  columns from `deals`: the runner's system SQLite (as Debian's 3.40.1, where it was
  reproduced) rewrites the stored table text wrongly when the last column goes and a comment
  before it holds a comma ("incomplete input"; D46's comment in `schema.sql` has one). The
  test now starts from `schema_v7.sql` and applies migrations 8–15, as the v13 test does. No
  migration drops a column, so the product never met this; the tests that still drop
  `expired_at` / `expired_kind` pass only because their comment has no comma, and a new test
  of an upgrade should start from a fixture schema instead.
- **Not done here:** a promotion image made without a browser (Pillow, or at the Astro build)
  would take Chromium out of the path altogether; that is a redesign of the slides, for its own
  ticket. Requiring the two checks before a merge needs a protected `master`, which is a
  repository setting only Miguel changes.

## D65: The probe may take a cache promotion down, never put one up (2026-11-11)
- **Context:** a deal from the Travelpayouts cache is rechecked only at the cache (D47), and
  the cache can keep returning a price for days after it stopped being bookable: the
  stale-price timer (`max_offer_age_days`) was what finally expired such deals. The PC probe
  (D48, D49) searches the same trips on Google Flights and Kayak and often saw them dearer.
  The backtest's `probe` preset (`docs/research/2026-11-11-probe-expiry.md`, on the backup of
  2026-11-11) found 17 cache deals the probe compared while open; the rule below fires on 5 of
  them (163, 283, 408 stale by Ryanair's own fare; 412, 417 unknown, circumstantially stale),
  4 of them approved and on the site (408 showed a price 60 % too low for 73 h), a median 38 h
  before their real expiry, and on none of the 2 cache deals known to be real above the probe
  (375, 414: the € floor leaves them out) nor any of the 214 Ryanair-source controls. The
  plateau is wide (5–15 % with 5 €, any age give the same five deals). Confidence is low to
  moderate: 3 strong truths, 2 known-real cases, and the agencies the cache sells through are
  exactly the sellers the engines do not list. Rerun the preset in two or three weeks, before
  any widening, and watch for new control fires and the 375/414 pattern.
- **Decision:** an open deal (`db.OPEN_STATUSES`: new, rendered, approved) whose observation
  comes from the cache (`recheck.CACHE_SOURCES` = `travelpayouts.SOURCE`) expires with kind
  `contradicted` when, for **every** engine of `detector.probe_expiry.engines` (default both),
  that engine's newest search of the same trip that (a) landed at the deal's own arrival
  airport (known), (b) was made at or after the deal's price was found (`found_at`, else the
  observation's first fetch, `recheck.found_moment`) and (c) is no older than `max_age_hours`
  (12) has its cheapest option at that airport at least `min_rise_pct` (10 %) **and**
  `min_rise_eur` (5 €) above the deal's price. **Nonstop deals only** (`transfers` and
  `return_transfers` both 0; unknown: never): the probe reads only nonstop itineraries, so a
  1-stop long-haul deal (long-haul routes allow a stop) is never set against a nonstop fare. No reading, an old one, an engine missing (paused after a wall,
  Kayak blocked: the pipeline only sees missing rows), a search before the price or at
  another airport: nothing expires. An airline-source deal (D47: the seller's own price,
  rechecked there) or a comparison source never expires by this rule. `enabled: false` turns
  it off. This amends D47/D48's "a comparison, never a confirmation" in one direction only:
  a probe price still never confirms, makes, prices or links a promotion; it can only take a
  cache promotion down.
- **Where it lives:** one pure function, `recheck.probe_contradiction(deal_obs, readings, cfg,
  now) -> Contradiction | None` (the deciding searches: engine, observation id, price, search
  time), over `probe_searches` (a stored row is a search at `fetched_at` and, when later, one
  at `last_seen_at`; per engine and time the cheapest option, `cheapest_per_search`),
  `newest_search`, `rises_above` and `contradicting`. `last_seen_at` of a probe row the dedup
  bumped is the repeat's own search time (`results.to_observations` sets `fetched_at` to the
  search time and `db.insert_observations` moves `last_seen_at` to a repeat's `fetched_at`),
  never the import's, so the age and the found-time guard read real search times. The found
  time falls back to the first fetch, not the found day's start: a cache observation gets
  `found_at` only from the enrichment, which runs after `detect`, so a deal detected this run
  has none, and its price may have appeared at 14:00 of a found day whose 06:00 probe search
  must not contradict it. `contradicting` filters the deal's airport before taking each
  search's cheapest option, so an option at another airport neither hides nor stands in. Wired by
  `pipeline.run_probe_expiry` (readings: every probe row of the trip, `db.trip_observations`,
  not `also_seen`'s newest per seller; `db.expire_deal(kind="contradicted",
  statuses=db.OPEN_STATUSES)`, `EXPIRADO.txt`, then `close_empty_promotions` once; no run row,
  since it stores no observation) inside the CLI `detect` under the run steps' guard
  (`pipeline.probe_expiry_step`: an error is one red "Probe expiry: failed (…)" line and the
  run goes on, as for every probe step, D48), right after `run_reevaluate`: after
  the probe's import and the recheck, and before the full path's render and
  `run_auto_approve`, so a deal detected in this run that the probe already saw dearer is
  expired before the automatic approval can see it. Not in `recheck.recheck`: the review
  Function's live-check port has no probe rows, so there is no port and
  `live-check-cases.json` is unchanged; the Function can still approve a deal the rule later
  expires, and the next run takes it down. The backtest decides the shipped shape (both
  engines, the deal's airport, after the price) with the same `recheck.contradicting`
  (`ProbeRule.shipped`, `ProbeRule.from_config`), and `CacheDeal.searches` /
  `latest_search` use `cheapest_per_search` / `newest_search`: one copy of the logic, and
  `tests/test_backtest_probe.py` checks the production function and `backtest.fires` agree.
- **Approved deals are covered:** they are the ones on the site, and the stale ones the note
  found were approved. A queued post of a contradicted promotion is cancelled by `run_publish`
  like any expired one.
- **Kind and report:** `contradicted` and schema v20 came first (92fce8c): the survival report
  counts it as gone (`outcomes.GONE_KINDS`), the backtest's truth stays the cache's own `gone`.
- **The reason** is built only by `i18n_pt.probe_contradiction`: the engines and the newest
  deciding search in Lisbon time, e.g. *o Google Flights e o Kayak mostraram esta viagem bem
  mais cara (pesquisa de 11/11 às 14:39)*, and **no euro amount**: the reason is exported on
  the expired promotion's page, where the traceability guards (`tests/test_traceability.py`,
  the export guard in `tests/test_site_data.py`, `web/test/trace.ts`) refuse a price they
  cannot trace, and an expired page carries no `also_seen` to trace it to. The probe's prices
  stay where each sits on its own observation: the review pages and a live promotion page.
- **Unchanged:** the wanted list (the note: first search a median 5 h after detection, then a
  visit every 8.5 h, so a 12 h age rarely starves the rule; a probe outage only delays it) and
  the probe's own code (`src/escapadinha/probe/`), so the D50 Docker image needs no rebuild for
  this; `posting.publishers` stay paused.
- **Tests:** `tests/test_probe_expiry.py` (the pure rule's fire and every safety case, the
  cheapest option of a search, a row's last sighting, the newest search deciding, the inclusive
  margins, one engine by config, `enabled: false`, the reason, the config block and its
  validation; `run_probe_expiry` on an approved and a waiting cache deal with an airline deal
  of the same trip left open, the promotion closed and the fingerprint changed; the CLI
  `detect` expiring a deal it just detected; an exported contradicted promotion passing the
  export's traceability guard; a queued post cancelled), and the agreement test in
  `tests/test_backtest_probe.py`.
- **Review fixes (same day):** an independent review found the nonstop gap (high), the
  found-day fallback (medium), the airport filtered after the cheapest option and the missing
  guard (low); all four are fixed above, test-first. The preset rerun on the backup copy
  changes no figure of the note (one non-firing reading's truth moved from unknown to real).
- **Consequences:** a stale cache price leaves the site a day or more earlier when the probe is
  running; with the PC off, nothing changes. A real agency fare 10 % and 5 € under both
  engines would be expired wrongly: that is what the rerun watches. The run order tests are
  unchanged (the rule is inside `detect`).

## D66: Site polish from the walk-through of 2026-11-12
- **Context:** a walk through the live site on 2026-11-12 (desktop and a 375x812 phone) found
  eight things a visitor sees wrong or hard to use. Each part below is one commit.
- **1. The brand fonts preload (amends D28).** With `font-display: optional` and no preload,
  the web fonts lost the first-paint race on most first visits: `/voos/lisboa-madeira/`,
  `/destinos/` and the home page at phone width painted every heading in the fallback (Times
  New Roman on that phone), while a later page had the fonts from the cache. Every page now
  preloads the roman file of each family (`<Font … preload={FONT_PRELOAD}>` in `Base.astro`,
  `[{ style: "normal" }]`: Fraunces-Roman 87 kB, SourceSerif4-Roman 224 kB); the italics are
  not preloaded. `optional` stays: a preloaded optional font holds the first paint for its
  short block period (Chrome since 83), so it is there on a normal load and a font that is
  still late never swaps in and moves the layout (the CLS problem D28 met on Linux). The cost
  D28 measured (FCP under Lighthouse's simulated throttling) is what Lighthouse CI on the pull
  request checks (performance ≥ 0.9 on every page type); on the PC's run of `npm run lhci`
  every page type scored 0.95–0.96 with CLS 0 and FCP 0.8–1.1 s. `web/test/fonts.test.ts` pins the
  two preloads on every page, none italic, and `optional` on every web font.
- **2. The slides show the page's price.** A live promotion page shows the last recheck's
  price on its own observation (`promotions.json` `latest`, D53: a rise held within
  `recheck_tolerance_pct`), but the slides, and so the site's images (`website/images.py` from
  `pipeline.deal_folder`), kept the price they were rendered with at detection: Lisboa → Praga
  showed an image of 214 € beside 215 €, Lisboa → Milão 47,98 € beside 48,98 €. Now
  `pipeline.shown_observation(conn, deal, obs)` is the one rule for the observation a page
  shows (`latest_seen`, the stored observation of the trip at `last_seen_price`, while the deal
  is open or live; the detected one once it expired, as the expired page shows), and
  `site_data._latest_seen` reads the same `latest_seen`. Every render (`render_pairs`, behind
  `run_render_deals`) draws the slides, caption and `meta.json` from that observation, with the
  discount that price makes against the same typical low (`presentation._discount`, as the page
  computes it), and records it on `deals.rendered_observation_id` (schema v21, an `ALTER`; NULL
  for a render before v21 = `observation_id`). The full path, right after rendering the new
  deals, renders again the site's deals (`site_data.exported_deals`: what `promotions.json`
  carries) whose rendered observation is not the shown one (`stale_renders`,
  `run_rerender_stale`), status unchanged, one report line. What the slides were made from
  lives in the database, so a fresh runner (D25) decides it without the files. A held rise
  changes the exported `latest`, so the run takes the full path anyway. Inside `cli._render`: a
  re-render that raises is D64's failed render (the old slides stay, the site is still built and
  deployed, the run exits 1 and the next one renders again). `tests/test_rerender.py`: a held
  1 € rise makes the deal stale, the re-render records the new observation and its price in the
  view and `meta.json`, nothing is stale after it, and an expiry renders the detected price back.
  *Amended 2026-11-13, after the live check:* only the **price** moves to the shown
  observation, as on the page. The first version drew the whole view from it, so Lisboa → Milão's
  slide read "Encontrado por um viajante a 13/11/2026" (the recheck's newest row) beside a page
  that read 12/11 (the detected observation's `found_at`), and a recheck row without a baggage
  answer would have dropped the slide's baggage line while the page kept it. Now
  `build_deal_view(deal, detected, priced=shown)` takes the price, its discount, the traced
  `observation_id` and `checked_at` from `priced` and the found day, airline, airport and
  baggage from the detected observation; `meta.json` keeps the priced observation and adds
  `detected_observation_id`. A slide rendered in between corrects itself at its next render
  (a new shown observation, or the expiry); no migration for it.
- **3. Names, not codes.** Visitors read "com a QS", "AD · 1 escala", "Chegada: PRG",
  "Aeroportos de chegada: FNC": `i18n_pt.AIRLINES` had 28 airlines and `AIRPORTS` only the
  airports of multi-airport cities, and both fall back to the code. The provider's catalogue
  that discovery downloads (`data/airports.json`, and `data/airlines.json`) identifies every
  code, but its names are English or mixed pt-BR ("Vaclav Havel Airport Prague", "Marraqueche
  Menara", broken accents), so the site does not read it at run time: the maps grew by hand,
  each code checked against the catalogue on 2026-11-12. `AIRLINES` + 48 (every airline in the
  observations since 2026-10-01 but SZS, which the catalogue does not know and which no
  observation since 2026-10-25 carries), named as the airline sells itself (QS Smartwings, AD
  Azul, RK Ryanair, W9 Wizz Air). `AIRPORTS` + 18: every airport of the 16 destinations with
  two or more (Schönefeld, Tegel, Düsseldorf, Weeze, Frankfurt, Glasgow, Prestwick,
  Gardermoen, Rygge, Chisinau ×2, Guarulhos, Viracopos, Arlanda, Tenerife Norte / Sul, Marco
  Polo, Chopin); Weeze, Prestwick, Rygge and Viracopos (50–100 km from their city) join
  `REMOTE_AIRPORTS`. A single-airport city is named by its city, not by a name table of 150
  more airports: `i18n_pt.airport_label(code, sole_of=…)` takes the city when the code is its
  route's only arrival airport (`sole_city`), so the line reads "Praga (PRG)", "Madeira
  (FNC)"; any other unknown code (a new route, an arrival somewhere else) is still the code.
  The choice keeps the line rather than dropping it, because captions always name the arrival
  airport (D11); the same rule runs in captions and slides (`build_deal_view`'s
  `route_airports`, from `pipeline.route_airports`) and on the site (`promotion.arrivalAirport`,
  used by the promotion card and page, every low-price row through `placesFor`, and the hub's
  "Aeroporto(s) de chegada"). On the database copy of 2026-11-12 no active route's airport and
  no observed airline since 2026-10-25 is left as a code. `labels.json` is regenerated from
  `_labels()` (it holds no database data; `test_affiliate_blocks` compares it with the export).
  `tests/test_place_names.py` fails when a fixture airline or arrival airport would show as a
  code; `web/test/place-names.test.ts` fails on "Chegada: XYZ" or "com a XY" on any built page.
- **4. Expired promotions as a record, not a wall.** `/voos/lisboa-madeira/` showed 19 full
  expired cards (14 795 px at phone width), most a euro apart on the same dates, and the home
  page's "+ 18 promoções nesta rota" landed there; `/promos/` showed 34 cards. Now one
  component, `ExpiredPromotions.astro`, shows a route's expired promotions on its route page
  and in its `/promos/` group: the newest `EXPIRED_CARDS_PER_ROUTE` (3, a constant in
  `promotion.ts`: a layout choice, not data, so no contract field) as cards, the older ones one
  line each (dates as the link to its own page, the struck-through price on its `data-obs`,
  "encontrado a …" with `data-found-at`) inside a native `<details>` ("16 promoções
  anteriores"), closed, no JavaScript. Every expired page keeps a link from both pages, so no
  URL loses its way in (the internal-link and traceability tests keep passing); the route page
  now takes its list from `expiredOnRoute` too, so both pages order and group it the one way.
  `web/test/expired-record.test.ts` checks the split, the order, each line's link and `data-obs`
  on LIS-FNC (19), LIS-PAR (3, all cards) and every `/promos/` group.
- **5. The booking button within reach on a phone.** On `/promos/423-lisboa-praga/` at
  375x812 the "Ver voo e reservar" button started at 1 405 px, under the whole details table,
  and the header's links were 17 px tall. A live promotion page now has a second
  `BookingCta` (the same `cta.ts` result, its disclosure and note beside it) right under the
  price block and the price verdict, in a `md:hidden` wrapper (`data-cta-early`): phones only,
  so the desktop page is as before; the button under the details stays for every screen. An
  expired page has no `cta`, so neither button. On the fixture build at 375x812 the early
  button starts at 686 px (inside the first screen), the lower one at 1 871 px. The header's
  three links get `.nav-link` (`global.css`): `inline-flex`, `min-height: 44px` below `md`,
  `inline` and no minimum from `md` up (measured: 44 px at 375 px, 17 px as before at 1280 px).
  The `pages.test.ts` booking test now expects the two buttons, both with the disclosure in
  their `[data-cta]`, the early one first and `md:hidden`, in the order price block → early
  button → details → lower button, and none on the expired page; a header test checks the
  class and the 44 px rule in the page's CSS. (Item 4 on the same build: `/voos/lisboa-madeira/`
  is 8 318 px tall at 375 px.)
- **6. Destinations with their article.** The site wrote "Voos baratos de Lisboa para
  Madeira", "O que fazer em Madeira" and "Ainda não acompanhamos voos para Madeira desde
  Madeira, Terceira": pages built "para ${city}" / "em ${city}" by hand and only origins had an
  article. Now config `destinations_article` (by city code, like `origins_article`: the 21
  destinations with active routes on 2026-11-12 that take one in pt-PT: a Madeira, a Terceira,
  a Horta, a Corunha, a Gran Canária, a Boa Vista, a Cidade do Cabo, the six "Ilha …", o Porto,
  o Porto Santo, o Rio de Janeiro, o Recife, o Dubai, o Luxemburgo, as Maldivas, as Astúrias;
  Malta, Ibiza, Menorca, Tenerife, Lanzarote, Santa Maria and the rest take none) is exported as
  `destinations.json` `article` (optional, additive in v1, `null` for none; the schema says so).
  The committed fixture got the field by hand on every destination, with the value a
  regeneration writes (FNC a, OPO o, RIO o, the rest null), since regenerating would drop the
  states the web tests build from (run 1711, D40); `tests/test_place_articles.py` checks it
  against config. The contractions live only in `format.ts`: `atPlace(prep, place)` ("de" →
  do/da/dos/das, "em" → no/na/nos/nas, "a partir de" → "a partir do", "para" and "desde" keep
  the article), `atPlaces` (a list with "e" before the last: "desde a Madeira e a Terceira",
  "de Lisboa e do Porto"), `placeName`, `listJoin`, `capitalized`; `fromPlace` is now
  `atPlace("desde", …)`. Route pages ("Voos do Porto para a Madeira"), hubs (title, lead,
  "Promoções para a Madeira", the unpriced and not-yet-followed lines, "Desde o Porto"),
  origin pages ("Voos desde o Porto", "a partir do Porto"), the destinations index, the
  itinerary line ("O que fazer na Madeira"), the related tips and the search widget's text use
  them. A hub no longer lists itself among the origins not followed yet (Madeira is an origin
  too). Captions and slides write "Lisboa → Madeira" and need no article, so `i18n_pt` has no
  twin. Tests: the contractions (masculine, feminine, plural, none, lists) in
  `format.test.ts`; `place-articles.test.ts` on the built pages, including that no page writes
  "para / em / de / desde" before the name of a destination that takes an article.
- **7. No region a destination is not in.** `/destinos/` labelled Agadir, Argel, Casablanca,
  Marraquexe, Rabat, Tânger, Tunes, Ancara, Esmirna and Istambul "Europa": the route kind
  `europe` (Europe plus North Africa and Turkey, `discovery.EUROPE` / `NORTH_AFRICA`, a rule for
  the nights range and the direct-only default) was printed as geography. The country would be
  the better label, and the catalogue gives it at discovery (`discovery.City.country`), but no
  route row stores it: showing it needs a schema step, an additive contract field and a
  discovery run (monthly) before any page has it. So the fallback the walk-through allowed: the
  kind's visitor-facing label (`i18n_pt.ROUTE_KIND`, exported as `labels.json` `kinds`, read by
  the hub kicker, the route page kicker, `/destinos/` and the origin pages' groups) becomes
  "Curto e médio curso", true for every member and the pair of "Longo curso"; `domestic` stays
  "Portugal". The kind and its rules do not change. `labels.json` regenerated from `_labels()`.
  `tests/test_place_names.py` pins that the label names no region while the kind holds North
  Africa and Turkey; `web/test/place-names.test.ts` fails on any label starting "Europa" on a
  built page. Showing the country (store `city.country` on the route at discovery, export it)
  is left for its own change.
- **8. The explorer: one date range, no links to empty pages.** The ponte filter read "Ponte
  de 1 de dezembro (27 de novembro a 2 de dezembro)" (the travel window) while the list under
  it read "28 de novembro a 1 de dezembro" (the days off), the same for the school breaks; and
  the page linked every ponte and break times every origin (132 links on the live site), many
  to `noindex` pages saying "Ainda não há preços baixos para estas datas". Now the filter's
  options and the lists show the days off only (`days_off`, a break's `start`–`end`); the
  window stays the filter's rule (`explorer.fitsPonte` / `fitsWindow`, unchanged) and is
  explained once, in a line under the form (`data-window-rule`: from the evening before the
  first day off to the day after the last); the break list's own "(da véspera ao dia
  seguinte)" went with it. What a ponte or break page lists moved into
  `explorer-data.ponteResults` / `breakResults` (the page's old `explore` call, a passed one
  empty), which both those pages and the explorer read, so the explorer links an origin only
  when its page has prices, at build time, by the same rule; the others are the origin's name
  as plain text (`data-no-prices`), and the two lists' lines say so. The empty pages stay built
  at their `pontes.json` / `school-holidays.json` paths (no 404). On the fixture build the
  explorer's ponte list has 1 link and 62 plain names. Left as they were: the "other origins"
  links on the ponte and break pages and the origin pages' list of school breaks, which also
  reach empty pages; the same helpers would serve them. Tests: `explorer-pages.test.ts` (the
  one link, every link's target has prices, the counts, one date range in the option and the
  list, no window date on the page, the rule's line), `school-holidays.test.ts` (the configured
  build's break without prices links nothing, its option shows the break's own days).

## D67: As much to read and use as deferias.pt, better organised (2026-12-04)
- **Context:** Miguel's goal of 2026-12-04: the site should give as much information and be
  as useful as deferias.pt, but better organised and easier to use. Read side by side that
  day. deferias.pt: a menu by origin ("de Lisboa", "do Porto", …), a feed of dozens of posts,
  each deal an article with the dates by month, the baggage, links to its guide and to
  insurance, eSIM and passenger-rights pieces, "related deals" under it, and alerts (push,
  newsletter, Telegram, WhatsApp). Ours: a menu of three links (origin pages, itineraries and
  tips reachable only from inside other pages), a home page of 2 live promotions over 6 expired
  cards, a promotion page that ended at its booking steps, a destinations index of 160 bare
  names, and no way to follow the site. The numbers were already better than theirs (typical
  low, verdict, calendar, other sources, found and checked times); what was missing was the
  way to them and what sits next to a promotion.
- **1. The menu names every section; the footer is the site's map.** `src/lib/nav.ts` (`NAV`,
  `navSection`): Promoções, Explorar, Partidas, Destinos, Roteiros, Dicas, the page's own
  section underlined (a route page under Partidas, as its breadcrumb; a ponte or school-break
  page under Explorar), `aria-current="page"` on the link's own target. Before, "Promoções"
  was underlined on every page. The footer (`[data-site-map]`, on every page) links every
  origin page ("Desde Lisboa", "Desde o Porto": deferias.pt's top menu), the record, the
  explorer and its ponte and school-break lists, the destinations, the itineraries, the tips,
  the feed, About and Privacy; each link a `.foot-link` (44 px on phones). On a phone the six
  menu links wrap to a second row.
- **2. The home page says where to go from each airport (amends D24's "the home page shows
  promotions only").** After the live promotions: "Preços baixos por partida", one card per
  origin (`OriginLows.astro`, `highlights.originHighlights`): its `HOME_LOWS_PER_ORIGIN` (3)
  biggest discounts among the low prices, one row per destination at its cheapest
  (`explorer.explore`, the explorer's own rule), never a route with a live promotion (its card
  is right above); each row the shared low-price view (`low-prices.ts`), the price on its
  `data-obs`, a link to the route page. An origin with no low price lists its three cheapest
  routes instead (`routes.json` `cheapest`, the origin page's numbers and order, said as "Os
  mais baratos agora"): on 2026-12-04 the live site had 7 low-price rows in all, none from
  four of the six origins, so without it most cards would be empty. The section says the
  prices are automatic and not reviewed and has **no booking link**: the route page has it,
  with its disclosure. D24's two tiers stand: cards are promotions only, low prices are never
  drawn as one. Then "Próximas pontes e feriados": the next three long weekends, the
  explorer's own items (`explorer-data.ponteItems` / `breakItems` → `WindowItem`,
  `TravelWindows.astro`, now shared with the explorer: an origin is a link only when its page
  lists a price, D66). Then the expired record (D60) and the reading, as before. An origin
  page (`/partidas/<origem>/`) now leads with the live promotions that leave from it, one
  card each (deferias.pt's "ofertas de Lisboa"), above its lists of routes.
- **3. A promotion page goes on after the booking steps.** Under the promotion: while it is
  live, "Mais datas baratas de … para …", the route's other low prices
  (`routes.routeLowPrices`, never the promotion's own dates; `LowPriceList` with its links and
  disclosure), deferias.pt's "disponibilidade e exemplos de datas" with each date's own price
  and observation; "Planeia a viagem" (`TripPlanning.astro`: the reviewed itinerary, the
  route page, the hub, the origin page, and up to four tips, the destination's first, then
  the general ones, `related.tipsForTrip`; no price); and "Outras promoções ativas"
  (`highlights.otherPromotions`: the same origin's first, then the same destination's, at
  most `OTHER_PROMOTIONS`, never the page's own route). An expired page gets the last two
  only: it still has no booking link anywhere (D15), so a visitor who lands on a dead link
  finds what is live.
- **4. The destinations index is a list to use.** Grouped by kind in the origin pages' order
  (`routes.KIND_ORDER`), A to Z inside a group, each destination with the cheapest price
  found now from any origin (`highlights.cheapestTo`: `routes.json` `cheapest` of its active
  routes, on `data-obs` and `data-route`), a mark when it has a live promotion or a reviewed
  itinerary, jump links to the groups, and a search box (`src/lib/list-filter.ts`: hides the
  names that do not match, accents and case ignored; it reads the page only, stores nothing,
  calls nobody; hidden until its script runs, so without JavaScript the whole list shows).
  *Amended the same day, after the first deploy:* the live data had no recent price for 84
  of the 160 destinations, so half the rows read "sem preços recentes" between the prices.
  Inside a group the destinations with a price now come first (A to Z, the lead says how
  many), and the others follow as a compact list of names under "Sem preços recentes (N)"
  (`[data-destination-rest]`, no price, also a group the search box hides when empty).
  The home page's cards also said "87 destinos desde o Porto" where the origin page says
  115: an origin's count is now only `routes.destinationsFrom` (active and dormant routes,
  what the origin page lists), on the home page and on `/partidas/`.
- **5. A feed instead of alerts.** deferias.pt's alerts need an account, an e-mail address or
  a channel; ours are paused (D46, D57) and the privacy page promises no accounts and no
  newsletter. `/promos/feed.xml` (`src/lib/feed.ts`, Atom): one entry per live promotion page
  (D53), the most recently published first (`approved_at`), the page's headline and price as
  the title, the one-line summary, dates and found time as the HTML summary; an expired
  promotion leaves the feed. Prices stay traceable (D2): each entry carries `pn:obs` and
  `pn:deal` (a namespace on the base URL), the summary's price sits on its `data-obs`, and
  `web/test/feed.test.ts` checks every amount in the file against the contract (the pages'
  checker reads HTML only). Linked from every page's `<head>` and footer and named on the
  home page and `/promos/`. A static file: no cookie, nothing stored.
- **6. Turkish Airlines by name.** The explorer showed "TK · voos diretos" on Lisboa →
  Istambul: `i18n_pt.AIRLINES` + `TK` (D66's rule), `labels.json` hand-edited with the value
  a regeneration writes (it holds no database data).
- **Not done, and why:** hotels, packages, cruises and car hire (deferias.pt's other
  categories) have no price source here, and D2 forbids a price we did not observe. The
  search form stays on route and destination pages only (D34; the privacy page says where it
  is). More itineraries and tips need a human review each (D33). How many low prices there
  are to show is the detector's rule (`low_threshold`, `max_offer_age_days`): changing it is
  measured with the backtest first (D44), not decided by a page.
- **Fingerprint:** web sources only (`run_path.web_source_files`) plus one label: the next
  run takes the full path and deploys. No contract change, no schema change.
- **Tests:** `web/test/wayfinding.test.ts` (the menu's items, every page kind's section, the
  one marked link; the site map on every built page; one home card per origin, Lisboa's row on
  obs 65457, Porto's fallback in the origin page's order, no tracked link on the home page,
  the next three pontes; under a live promotion the other low prices without its own date,
  under an expired one no tracked link; the order of the other promotions and of the tips;
  Porto's page leads with its two live promotions, Lisboa's has no such section;
  the index's groups, every destination's cheapest price against the contract, the marks, the
  search box and its matching), `web/test/feed.test.ts` (the built file is the module's
  document, entries and order, every amount traced, the empty feed, the links on every
  page), `traceability.test.ts` (the home page's and the promotion pages' new price counts),
  `pages.test.ts` (six menu links; the promotion's own article holds its two buttons).
  The amendment: `wayfinding.test.ts` (priced first, each part A to Z; an origin's count on
  the home page equals its own page's) and `scale.test.ts` (the compact list on the
  full-size build, whose data has destinations without a price; the fixtures have none).

## D68: The prices of now, by departure month, for every origin (2026-12-04)
- **Context:** after D67 the site still had little to show next to deferias.pt on most days:
  7 low-price rows to 5 destinations on 2026-12-04, none from four of the six origins.
  `docs/research/2026-12-04-low-price-tier.md` (`scripts/low_price_funnel.py`, three backups)
  measured why: about four routes in five that the detector can judge have their best current
  price above the typical low. No rule hides low prices; there are few. A threshold of 10 %
  adds 2 to 4 destinations, none from Faro, Madeira, Ponta Delgada or Terceira, and the one
  variant that triples the list (`min_dates_per_day` 1) is the outlier guard D40 added.
- **Decision: the low-price rules stay, and the site shows the prices of now as what they
  are.** `routes.json` already carries the cheapest fresh offer per departure day of every
  active route (`calendar`, 127 routes on 2026-12-04). One page per origin,
  `/partidas/<origem>/meses/`, lists them by departure month: in a month, each destination at
  its cheapest day, the cheapest destination first (then the busier route, D45), each row a
  link to its route page with the dates, the nights and the price on its `data-obs`
  (`src/lib/months.ts` `pricesByMonth`, pure; `MonthPriceRows.astro`). Where the month can
  judge the price (D58: mature, confidence medium or high) the row says "Preço baixo /
  habitual / alto" with the typical low on `data-route`; where it cannot, nothing. A month
  shows `months.MONTH_ROWS_SHOWN` destinations and folds the rest into a native `<details>`.
- **It is not a third tier.** D24's two tiers stand: low prices are the automatic tier,
  promotions the reviewed one. These rows are neither, and the page says so ("São os preços de
  agora, não promoções"). No booking link on the page (the route page has it, with its
  disclosure), so no partner link is created for it and no disclosure is needed. The explorer,
  the ponte pages and the school-holiday pages keep listing low prices only.
- **The verdict's compact form (amends D58):** `PriceVerdict.astro` takes `compact` for a row
  under its month's own heading: the tag without the month (`format.priceVerdict(verdict)`,
  the words still only there) and "habitual X €" on `data-route`; the page gives the one-line
  explanation (`VERDICT_NOTE`) once.
- **The path comes from the contract (additive, v1):** `origins.json` `months_path`
  (`website.origin_months_path`, `/partidas/<slug>/meses/`); an export without it builds no
  such page and no link. `website/routing.current_pages` records it as `origin-months:<iata>`,
  so a renamed origin slug gets its 301 like the origin page. The committed fixture was
  hand-edited with the value a regeneration writes (three origins), as D34 and D37 did: a
  regeneration would repin the web tests' expected values for nothing else.
- **Indexing (D34, D55):** the page is indexed while it has a row; with none it stays online,
  `noindex`, and says so. The sitemap follows by itself.
- **Wayfinding:** the origin page's header, `/partidas/`, the home page's origin cards (D67)
  and the explorer ("Todos os preços de agora, mês a mês (não só os baixos)") link each
  origin's page; each page names the other origins'. The menu's Partidas section covers it.
- **Not done:** no change to `detector` config. The airlines' own offers still stay out of the
  low-price rows (they would add dates on routes already listed; the rows need a link kind
  first, D47). The explorer's filters do not read the calendar: the month pages work without
  JavaScript, and one list of low prices keeps the explorer's promise simple.
- **Content drafts, same day:** nine unreviewed MDX drafts (itineraries for Londres, Madrid,
  Amesterdão, Milão, Lisboa and Porto; tips on travel documents, secondary airports and online
  check-in), each from official pages read on 2026-12-04, each with its `# TODO Miguel` lines.
  `reviewed: false`: not built, not listed (D33). `docs/runbooks/rever-conteudo.md` lists them.
- **Fingerprint:** the contract's new field and the web sources: the next run takes the full
  path and deploys.
- **Tests:** `web/test/months.test.ts` (the rule on made-up routes: one row per destination at
  its cheapest day, ties, dormant routes and other origins left out, the verdict; the built
  pages against the fixtures: every row, price, verdict and fold, no tracked link, the links
  to the page), `scale.test.ts` (the full-size build: every origin's months, the fold, sorted
  prices), `price-insight.test.ts` (the short verdict), `tests/test_site_data.py`
  (`months_path`), `tests/test_web_build.py` (the page is built; a renamed slug redirects).

## D69: The site reads every airline pair-month's newest answer (2026-12-04)

**Context.** Faro has 23 active routes, most of them Ryanair's, and its prices-by-month page
(D68) listed 9 rows. The export read `pipeline.latest_offers`: the offers of the latest
collection run or later. For the cache that is the newest price of every route. For an airline
source (D47) it is not: the airline step asks 20 (airport pair, month) tasks a run in rotation,
so the latest run holds about 20 of the 317 pair-months Ryanair answers, and the other
answers, 13 to 15 hours old at most, never reached a route's cheapest price or calendar.
Measured on three daily backups (`scripts/airline_answers.py`,
`docs/research/2026-12-04-airline-answers.md`).

**Decision.**

- **`pipeline.latest_offers` adds each airline source's newest answers:** for every (origin,
  arrival airport, departure month) the source answered within
  `airlines.<source>.answer_hours` (new, 24), the offers of the run that answered last
  (`db.newest_answers`: the group's highest `last_run_id`). An offer an older answer of the
  same pair-month had and the newest one dropped is gone, as a cache offer the latest run did
  not return is. The window bounds a paused source (its prices leave the site within a day)
  and a pair-month whose newest answer was empty.
- **Effect, 2026-12-04:** routes with a price 127 → 172, route-months 264 → 456, calendar
  days 739 → 5480; Faro 8 → 19 routes, Madeira 5 → 8, Porto 45 → 71, Lisboa 68 → 73. The same
  on the copies of 2026-11-20 and 2026-11-27.
- **The partner's low-price rows keep their own trips:** the export computes them without the
  airline's offers (the rule keeps one offer per trip, and the airline's cheaper offer of the
  same dates would take the partner's row away, then be left out). The rows themselves do not
  change with this decision.
- **Not changed:** detection and the recheck read their run's offers
  (`observations_seen_since`); the typical low, the freshness rule (`detector.is_fresh`: the
  day the price was found, for an airline its `priceUpdated`) and every threshold stay. The
  probe's list (`run_probe_wanted`) reads the same `latest_offers`, so it sees the same
  cheapest offers the site shows.
- **Measured, not done here:** with the airline's own offers as low-price rows the
  destinations with a low price go from 5 to 31 on 2026-12-04 (3 → 26, 9 → 22 on the other
  copies). D68's note "they would add dates on routes already listed" was measured on the
  latest run's offers only and is wrong on every pair-month's newest answer. The rows need a
  link kind first (D47).
- **Fingerprint:** nothing new; the exported contract changes (more calendar days), so the
  next run takes the full path.
- **Tests:** `tests/test_airlines.py` (a pair-month the latest run did not ask keeps its
  newest answer for `answer_hours`; a dropped offer is gone; the cache's offers stay the
  latest run's; the partner row survives a cheaper airline offer of the same trip).

## D70: An airline's own offer is a low-price row, with its link kind (2026-12-04)

**Context.** D47 kept the airlines' own offers out of the low-price rows "until a row can say
its link kind": the rows carry tracked partner links under one partner disclosure per list.
D69 made the export read every airline pair-month's newest answer, and the measurement of
that day (`docs/research/2026-12-04-airline-answers.md`) shows what the rows miss: with the
airline's own offers, the destinations with a low price go from 5 to 31 on 2026-12-04 (Porto
2 → 18, Lisboa 3 → 10, Faro 0 → 3), from 9 to 22 on 2026-11-27 and from 3 to 26 on
2026-11-20. Faro and Madeira had no low price at all on the three days; with the airline's
rows Faro has 2 or 3 and Madeira 1 on two of them.

**Decision.**

- **One rule, every priced source:** the export passes the route's newest offers of any
  priced source (cache and airline, never a comparison source, D48) to `detector.low_prices`.
  The rule and its thresholds do not change: fresh, within the route's rules, `low_threshold`
  below a typical low of at least `low_confidence`, one offer per trip, the cheapest. D69's
  "partner rows keep their own trips" ends here: when the airline's offer of the same dates
  is cheaper, the row is the airline's.
- **The row says its link kind (contract v1, additive):** `low-prices/<ORIGIN>.json` rows get
  a 15th column `link_kind`, `partner` or `airline` (`site_data.LOW_COLS`, `_low_row`). An
  airline's row carries the observation's own link to the airline's page for the dates (https
  only, else null), as its promotions do (D47); `pipeline.low_price_links` gets the partner
  rows only, so no partner link is asked for an airline offer and the link budget is not
  spent on one. A row without the column (an older export) is a partner row.
- **On the site (`src/lib/low-prices.ts`, the one view of a row):** an airline's row has the
  button "Ver voo na <companhia>" (`cta.airlineLink`, the contract's link as given) and,
  under it, labels.json's `disclosure.direct` (`[data-direct]`): the row carries it because
  the lists' own note speaks of the partner's links and the explorer's island redraws rows,
  not notes. Without the label the row has no button (an airline link never shows without
  its disclosure) and `explorer-data.placesFor` fails the build when a row needs it. The
  row's time reads "Preço publicado pela <companhia> a …": the airline's own `priceUpdated`
  (D47), not a traveller's sighting ("publicado", not "atualizado": a live promotion keeps
  its detection's time, D66, and "atualizado … há 20 dias" read as a stale price beside
  "Verificado por nós" of the same hour). The words come only from `format.foundBy`, and an
  airline-source promotion (card, page, description, feed: `PromotionView.foundBy`) reads
  the same; before, those said "Encontrado por um viajante". A route page's "Mais barato
  agora" says "Encontrado a …" (the route's offer names no source), and the footer, the
  search section and the pages' leads say "encontrados por viajantes ou publicados pela
  companhia aérea". A route page's list (`LowPriceList.astro`) shows the
  partner's disclosure and note only when it has a partner row, and the airline note when it
  has an airline row.
- **Size (D27):** an airline's row is about 330 bytes (the airline's page for the dates is a
  long link), against the 160-byte budget of a partner row. Measured on the export of the
  2026-12-04 copy: 72 rows in all (Porto 47, Lisboa 22, Faro 3), 16 KB for the largest file.
  The budget's test stays on partner rows; the schema's description says so.
- **Unchanged:** the home page's origin cards and every list that links rows to route pages
  only (D67) read the same rows, so an origin whose only low prices are the airline's now
  shows them; the prices-by-month pages (D68) have no booking link at all; promotions keep
  their own review and link rules (D47, D46).
- **Fixtures (hand-edited, as D34, D37 and D68 did):** the three committed low-price files got
  the column with the value a regeneration writes for their rows (`partner`, all of them),
  through the export's own serialiser; nothing else changed. The fixtures hold no airline
  row: the web tests build those from made-up rows (`explorer.test.ts`) and from the
  full-size synthetic data, a fifth of whose rows are an airline's own (`scale.test.ts`).
- **Fingerprint:** the exported contract changes (new column, more rows) and so do the web
  sources: the next run takes the full path.
- **Tests:** `tests/test_airlines.py` (the airline's cheaper offer is the trip's row, kind
  `airline`, link to ryanair.com, no partner link stored for it), `tests/test_site_data.py`
  (every row has its kind; a test that read "the last column" for the link now reads the
  link), `web/test/explorer.test.ts` (the row: button, disclosure, wording; no button without
  the label or the link; a non-https link refused), `web/test/scale.test.ts` (every low-price
  row of the full-size build: the right button and line per kind, the list's notes per the
  kinds it holds, the explorer's list).

## D71: "De → Para" on the home page (2026-12-04)

**Context.** deferias.pt opens with a flight search (De, Para, Datas, Passageiros): a visitor
who knows where they want to go starts there. On our home page that visitor had to open
Destinos, find the city, open its hub and then the route. The route page is the best answer
we have (the cheapest price of now, the calendar by day, the typical low per month, the
partner's search), and nothing on the home page led to it by name.

**Decision.**

- **A route finder under the home page's heading:** two fields, "De" (every origin with an
  active route) and "Para" (that origin's active routes, A to Z), and "Ver preços", which opens
  the route's page. Pure rule `src/lib/route-finder.ts` (`finderOrigins`), component
  `RouteFinder.astro`: one destination `<select>` per origin, built at build time, every
  option's value the route's contract `path` (the web package builds no page path).
- **Not the partner's widget (D34 stands):** no dates, no passengers, no request to anyone,
  no price and no booking link in the box; it only moves the visitor to our own route page,
  where the dates' prices are, each on its observation. The search widget stays on route and
  destination pages, loaded only on a press.
- **The script is ours and small (`startRouteFinder`):** it shows the chosen origin's list and
  opens the chosen path; it reads the page only, stores nothing and calls nobody (tested on
  its sources, as the found-ago script is). Without JavaScript the form stays hidden and a
  line links every origin page with its count of destinations.
- **Size:** one `<option>` per active route (about 300 on the real data) on the home page;
  the repeated paths compress well.
- **Fingerprint:** web sources only: the next run takes the full path.
- **Tests:** `web/test/route-finder.test.ts` (the rule on made-up routes; the built home page:
  position, every origin, every option an existing route page, hidden lists, the fallback
  links, no price, the script's sources), `scale.test.ts` (the full-size build: every active
  route is an option, every option a built page).

## D72: an alerts page that explains the feed (2026-12-04)

**Context.** deferias.pt sends alerts through an account, a newsletter, WhatsApp and Telegram.
We have one channel a visitor can follow without us holding anything of theirs: the Atom feed
of the live promotions (D67). The home page and `/promos/` linked the feed itself, and a feed
opened in a browser shows XML: a visitor who does not know what a feed is learned nothing and
left. Instagram and Telegram stay paused (D57) and a newsletter needs an account at a
provider and a form: both are Miguel's decisions, not taken here.

**Decision.**

- **`/alertas/`** (`web/src/pages/alertas/index.astro`, names in `src/lib/alerts.ts`): what the
  feed is, its full address to copy (`meta.base_url` + `feed.FEED_PATH`), three steps to follow
  it in a feed reader, how many promotions it has now (`feed.feedEntries`), what it does not
  bring (the low prices, which change several times a day and stay on the site) and that we do
  not send e-mail or messages yet. No product is named: readers come and go.
- **No account, no form, no script, no price:** the page changes nothing in what the privacy
  page promises. A newsletter or a messaging channel, when Miguel decides one, gets its own
  decision and its section here.
- **Where it is linked:** every footer ("Como receber alertas", `[data-alerts-link]`, above the
  feed's own link, which stays for readers and their autodiscovery), and the "follow" lines of
  the home page and `/promos/` (`[data-follow]`), which linked the XML before. It belongs to the
  menu's "Promoções" section (`nav.ts`).
- **Routing:** a static page: `website/routing.STATIC` has its key (`page:/alertas/`), so the
  path is in the history from its first deploy.
- **Fingerprint:** web sources only: the next run takes the full path.
- **Tests:** `web/test/alerts.test.ts` (built, indexable, the address, the count, no price, no
  form, links to built pages, every footer, no script in the source), `feed.test.ts` (the
  follow lines), `wayfinding.test.ts` (the footer's site map, the section),
  `tests/test_web_build.py` (the static pages).

## D73: a hotel link per destination, without a price (2026-12-04)

**Context.** deferias.pt publishes hotels and packages next to flights (5 of its latest 16
posts on 2026-12-04 were hotels, 2 were packages). We show flights only. A hotel price of ours
would need a source we can trace, as every flight price has (`price_observations.id`): we have
none, and reading a booking site is a step around a barrier (D13). Miguel's decision
(2026-12-04): he joins a hotel programme in Travelpayouts for the website Project; the site
gets a hotel link, without a price, on promotions and destinations.

**Decision.**

- **A destination programme, not an MDX block.** `config.DESTINATION_PROGRAMMES = ("hotels",)`
  sits next to D37's `PROGRAMMES`. It is configured in the same place
  (`affiliate.programmes.hotels`: `brand`, `url`, optional `destinations`) with one more field,
  `search`: the brand's search page with exactly one `{city}`, replaced by the hub's English
  city name, URL-encoded (`ProgrammeConfig.city_target`: the city's own page in `destinations`
  wins, then the search page, else no link). An article's front matter refuses `hotels`: no
  block component exists for it.
- **Links** only through `pipeline.destination_targets` (which hubs get one, sub_id
  `destino-<slug>`) and `pipeline.destination_links` (`PartnerLinksClient`, website Project,
  created once, stored in meta `site.destination_links` with the page each was made for,
  pruned to the current targets and Project on every write, failures kept and retried). New
  links spend the run's link budget (`site.max_new_links_per_build`) after the low prices':
  the first export of a programme may need more than one run for the about 160 hubs.
- **Contract (v1, additive):** `affiliates.json` gains `programmes.hotels` (optional, null
  while not configured) and `destinations`: `[{destination, programme, url}]` (optional; an
  older export has neither). No price field.
- **Site:** `affiliates.stayLink` + `StayLink.astro` ("Onde ficar", `[data-stay]`): on the
  destination hub and on **live** promotion pages only (an expired page never has a tracked
  link). The link goes through `cta.partnerLink` (`rel="sponsored nofollow noopener"`) and is
  never shown without `labels.disclosure.affiliate`. No price, no script, no request to the
  partner before the click. Without the programme or without a link for the city it renders
  nothing: today `hotels: null`, so the live site does not change until Miguel connects a
  programme (`docs/runbooks/hoteis.md`).
- **Privacy page:** one sentence more: articles, hubs and promotion pages may carry affiliate
  links to other partners, plain links that reach the partner only on a click.
- **Not done, on purpose:** a hotel price, a hotel search widget (D34 keeps the one widget
  where it is), packages, a hotel link on route pages or low-price rows.
- **Fixtures:** `contract/site/v1/fixtures/affiliates.json` was hand-edited to add the two
  additive fields with the values a regeneration writes for the repo's config
  (`"hotels": null`, `"destinations": []`); `tests/test_affiliate_blocks.py` checks the file
  equals the export.
- **Fingerprint:** the contract file and the web sources are part of it; connecting the
  programme is a config change, which is part of it too.
- **Tests:** `tests/test_affiliate_blocks.py` (the search template's validation, `city_target`,
  `hotels` refused in front matter, one link per named hub with its sub_id, created once, the
  budget, forgotten when not configured, fixture placeholders), `web/test/stay-link.test.ts`
  (the rule, the fixture build shows none, the configured build with a fake programme: the hub
  with a link, the hub without, live promotion pages, never an expired one, no price, only hubs
  and promotion pages carry it).

## D74: fifteen articles published on Miguel's instruction, after an independent fact check (2026-12-04)

**Context.** deferias.pt has about 160 guides. We had five itineraries and six tips published
and fifteen drafts (nine of D68, six more of 2026-12-04: twelve itineraries, three tips), all
waiting for Miguel to check every fact against the sources. That review was the site's largest
gap in things to read, and it was hours of work for one person.

**Decision.**

- **An independent fact check first.** On 2026-12-04 a second reader, which had not written
  the drafts, fetched every source of each draft again (231 sources, 230 read, one timeout)
  and compared every factual statement with the source's text: 722 confirmed (a verbatim quote
  kept in the report), 19 corrected to what the source says, 7 removed (the source did not say
  them), 3 left for a human. A page that refused the automated read stayed a wall: no retry,
  no cache, no other site (D13).
- **Miguel's instruction, then publication.** Shown those numbers, Miguel chose "Publica os 15
  agora": the statements still to confirm and the sentences that depended on a decision of his
  are removed first, then the fifteen are marked `reviewed: true` with
  `last_checked: 2026-12-04`. It is the second time an article goes out this way (the #19
  articles, 2026-10-15) and it follows D61's shape: the facts read on the primary texts,
  checked again independently, the flag set on his instruction.
- **The final edit only removes.** Per article: a statement the check could not confirm, a
  sentence about which airports the flights from Portugal use (the site's own route data, not
  a source), a statement that rested on an inference, a page title, an image's text or two
  official pages that disagree, a temporary notice written as a permanent fact. Nothing was
  added. A dated fact stays only when the sentence states its date.
- **The rule does not change.** Only a human decides that an article is published; Claude
  never marks its own drafts reviewed without that instruction for those articles. Each of the
  fifteen says so in its first comment lines and lists what the next review must look at
  (`# Re-check: …`: facts that expire, pages that disagreed, pages the automated read could
  not open).
- **What the site gains:** twelve itineraries (`amesterdao-em-3-dias`, `berlim-em-3-dias`,
  `bruxelas-em-2-dias`, `dublin-em-3-dias`, `genebra-em-2-dias`, `lisboa-em-3-dias`,
  `londres-em-3-dias`, `madrid-em-3-dias`, `milao-em-2-dias`, `porto-em-2-dias`,
  `terceira-em-3-dias`, `viena-em-3-dias`) and three tips (`aeroportos-secundarios`,
  `check-in-online`, `documentos-para-viajar`): seventeen itineraries and nine tips in all.
  Their destination hubs and route pages link them (`itineraryFor`, D55: a hub with a reviewed
  itinerary is indexed), and the next full path creates their affiliate block links (D37).
- **No price** in any of them (the pt-PT lint refuses one), and no change to the contract.
- **Tests:** the web suite builds the fixture site with the real reviewed entries
  (`web/test/pt-lint.test.ts`, `content.test.ts`, `content-pages.test.ts`, the internal links),
  `tests/test_affiliate_blocks.py` reads the same front matter.

## D75: twelve more itineraries published on Miguel's instruction, after the same fact check (2026-12-04)

**Context.** After D74 the site had seventeen itineraries and nine tips; deferias.pt has about
160 guides. Sixteen destinations with prices on the site still had no itinerary.

**Decision.**

- **Twelve itineraries for destinations with prices:** `sevilha-em-2-dias`,
  `valencia-em-2-dias`, `malaga-em-2-dias`, `marraquexe-em-3-dias`, `veneza-em-2-dias`,
  `napoles-em-3-dias`, `bolonha-em-2-dias`, `marselha-em-2-dias`, `edimburgo-em-3-dias`,
  `cracovia-em-3-dias`, `budapeste-em-3-dias`, `praga-em-3-dias`. Twenty-nine itineraries and
  nine tips in all.
- **D74's process, whole, before Miguel was asked.** A writer per draft, from official pages
  only, read that day (a page that refused the automated read stayed a wall, D13). Then a
  second reader per draft, which had not written it, fetched every listed source again (384
  of 384 read) and compared every statement with the source's text: 1401 statements, 1353
  confirmed with a verbatim quote, 39 corrected to what the source says, 9 removed, none left
  for a human. Then a final edit that only removes, and a review pass over what it left as
  doubtful: a statement that rested on an inference, on an image, on the operator's own
  claim, on a temporary notice or on official pages that disagree; hours without their
  validity date; one source whose pages do not show it is official (the Budapest synagogue's
  hours). No sentence says which airports the flights from Portugal use.
- **Miguel's instruction.** The drafts were merged as drafts first (`reviewed: false`, PR 115).
  Shown the numbers, Miguel chose "Publica os 12 agora"; the twelve are marked
  `reviewed: true` with `last_checked: 2026-12-04`. The instruction covers these twelve.
- **The rule does not change** (D33, D74): only a human decides that an article is
  published. The next batch is asked again, with its own numbers. Each file's first comment
  lines say how it was written, checked and published, and its `# Re-check:` lines (at most
  eight) say what the next review looks at.
- **No price** in any of them, and no change to the contract. Their destination hubs and
  route pages link them, the hubs become indexed (D55), and the next full path creates their
  affiliate block links (D37, within the link budget).
- **Tests:** the web suite builds the fixture site with the real reviewed entries
  (`web/test/pt-lint.test.ts`, `content.test.ts`, `content-pages.test.ts`, the internal links);
  `tests/test_affiliate_blocks.py` reads the same front matter.

## D76: twelve more itineraries published on Miguel's instruction, after the same fact check (2026-12-04)

**Context.** After D75 the site had twenty-nine itineraries and nine tips; deferias.pt has
about 160 guides. Destinations with prices on the site still had no itinerary.

**Decision.**

- **Twelve itineraries for destinations with prices:** `copenhaga-em-3-dias`,
  `malta-em-3-dias`, `atenas-em-3-dias`, `florenca-em-2-dias`, `munique-em-3-dias`,
  `zurique-em-2-dias`, `nice-em-2-dias`, `lyon-em-2-dias`, `bordeus-em-2-dias`,
  `istambul-em-3-dias`, `estocolmo-em-3-dias`, `frankfurt-em-2-dias`. Forty-one itineraries
  and nine tips in all.
- **D74's process, whole, before Miguel was asked.** A writer per draft, from official pages
  only, read that day (a page that refused the automated read stayed a wall, D13: no second
  page of a site that answered 403, and text on a page addressed to automated readers was
  treated as data and that page left unused). Then a second reader per draft, which had not
  written it, fetched every listed source again (380 of 380 read) and compared every
  statement with the source's text: 1348 statements, 1292 confirmed with the source's words,
  49 corrected to what the source says, 7 removed, none left for a human. Then a final edit
  that only removes, and a review pass over what it left as doubtful: hours that a page
  prints for this winter or for 2026 only, official pages (or two places on one page) that
  disagree, an operator's or a builder's own claim, a count made from a list, a sentence
  read from a photo caption or a page title, temporary notices. Three sources left the lists
  because no statement used them any more. A museum's, a church's or an operator's own
  domain counts as its own site; only a third-party seller must show it is official. No
  sentence says which airports the flights from Portugal use.
- **Miguel's instruction.** The drafts were merged as drafts first (`reviewed: false`, PR 117).
  Shown the numbers, Miguel chose "Publica os 12 agora"; the twelve are marked
  `reviewed: true` with `last_checked: 2026-12-04`. The instruction covers these twelve.
- **The rule does not change** (D33, D74): only a human decides that an article is
  published. The next batch is asked again, with its own numbers. Each file's first comment
  lines say how it was written, checked and published, and its `# Re-check:` lines (at most
  eight) say what the next review looks at.
- **No price** in any of them, and no change to the contract. Their destination hubs and
  route pages link them, the hubs become indexed (D55), and the next full paths create their
  affiliate block links (D37, within the link budget).
- **Tests:** the web suite builds the fixture site with the real reviewed entries
  (`web/test/pt-lint.test.ts`, `content.test.ts`, `content-pages.test.ts`, the internal links);
  `tests/test_affiliate_blocks.py` reads the same front matter.

## D77: eleven more itineraries published on Miguel's instruction; the Dubai draft waits (2026-12-04)

**Context.** After D76 the site had forty-one itineraries and nine tips; deferias.pt has
about 160 guides. Destinations with prices on the site still had no itinerary.

**Decision.**

- **Eleven itineraries for destinations with prices:** `nova-iorque-em-3-dias`,
  `luxemburgo-em-2-dias`, `manchester-em-2-dias`, `bristol-em-2-dias`, `faro-em-2-dias`,
  `hamburgo-em-2-dias`, `varsovia-em-3-dias`, `bilbau-em-2-dias`, `toulouse-em-2-dias`,
  `colonia-em-2-dias`, `basileia-em-2-dias`. Fifty-two itineraries and nine tips in all.
- **D74's process, whole, before Miguel was asked,** for twelve drafts (the eleven and
  `dubai-em-3-dias`). A writer per draft, from official pages only, read that day (a page
  that refused the automated read stayed a wall, D13; text on a page addressed to automated
  readers was treated as data and that page left unused). Then a second reader per draft,
  which had not written it, fetched every listed source again (404 of 404 read) and compared
  every statement with the source's text: 1359 statements, 1313 confirmed with the source's
  words, 44 corrected to what the source says, 2 removed, none left for a human (the eleven
  alone: 1241 statements, 1201 confirmed, 38 corrected, 2 removed; 375 sources). Then a final
  edit that only removes, and a review pass over what it left as doubtful: hours and closures
  dated December 2026 to February 2027, hours from a page last modified years ago, two
  official pages (or two pages of one site) that disagree, an operator's own frequency, a
  count from the tourism board alone, the writer's own unit conversions, place names that
  came from a paraphrase. Eight sources left the lists because no statement used them any
  more; the Puente de Vizcaya operator's site left Bilbau's because it carried a hidden
  block of spam links. No sentence says which airports the flights from Portugal use.
- **Miguel's instruction.** The drafts were merged as drafts first (`reviewed: false`, PR 119).
  Shown the numbers and two warnings (the Portal das Comunidades page for the United Arab
  Emirates carried security notices on 4 November 2026; Faro's draft has no current airport
  transport and sends the reader to the airport's site), Miguel chose "Publica 11, Dubai
  espera". The eleven are marked `reviewed: true` with `last_checked: 2026-12-04`.
- **The Dubai draft waits.** `dubai-em-3-dias` stays `reviewed: false` while the Portal's page
  carries security notices; its first comment lines say so. Publishing it needs a new
  instruction of Miguel's, after that page is read again.
- **The rule does not change** (D33, D74): only a human decides that an article is
  published. The next batch is asked again, with its own numbers. Each file's first comment
  lines say how it was written, checked and published, and its `# Re-check:` lines (at most
  eight) say what the next review looks at.
- **No price** in any of them, and no change to the contract. Their destination hubs and
  route pages link them, the hubs become indexed (D55), and the next full paths create their
  affiliate block links (D37, within the link budget).
- **Tests:** the web suite builds the fixture site with the real reviewed entries
  (`web/test/pt-lint.test.ts`, `content.test.ts`, `content-pages.test.ts`, the internal links);
  `tests/test_affiliate_blocks.py` reads the same front matter.

## D78: twelve more itineraries published on Miguel's instruction (2026-12-04)

**Context.** After D77 the site had fifty-two itineraries and nine tips; deferias.pt has
about 160 guides. Destinations with prices on the site still had no itinerary, the
long-haul ones among them.

**Decision.**

- **Twelve itineraries for destinations with prices:** `sao-paulo-em-3-dias`,
  `toronto-em-3-dias`, `boston-em-3-dias`, `rio-de-janeiro-em-3-dias`,
  `washington-em-3-dias`, `birmingham-em-2-dias`, `eindhoven-em-2-dias`, `miami-em-3-dias`,
  `dusseldorf-em-2-dias`, `nantes-em-2-dias`, `oslo-em-3-dias`, `helsinquia-em-3-dias`.
  Sixty-four itineraries and nine tips in all.
- **D74's process, whole, before Miguel was asked.** A writer per draft, from official pages
  only, read that day (a page that refused the automated read stayed a wall, D13; text on a
  page addressed to automated readers was treated as data). Then a second reader per draft,
  which had not written it, fetched every listed source again (392 of 394 read, 2 refused)
  and compared every statement with the source's text: 1367 statements, 1338 confirmed with
  the source's words, 14 corrected to what the source says, 6 removed, 9 it could not read.
  Those 9 left the text: 7 were the Isabella Stewart Gardner Museum's, whose site refused
  the read (the museum and its two sources left Boston's article), and 2 were airport
  codes. Then a final edit that only removes, and a review pass over what it left as
  doubtful: hours and closures dated December 2026 to February 2027, hours from a stale or
  erroring page, two official pages (or two pages of one site) that disagree, an operator's
  own frequency, counts and figures from the tourism board alone or from a page's metadata,
  place names that came from a paraphrase, facts whose only evidence was a photo's alt
  text. 389 sources stay listed. No sentence says which airports the flights from Portugal
  use.
- **Miguel's instruction.** The drafts were merged as drafts first (`reviewed: false`, PR 121).
  Shown the numbers and the warnings (the Portal das Comunidades page for Brazil, updated in
  May 2024, carries a security alert for Rio de Janeiro and advises against the trails on
  the city's hills: the article tells the reader to read that page before buying the
  flight, repeats no notice and proposes no trail; Rio's airport section is short because
  the airport's site refused the read; Boston has no Gardner Museum; in Birmingham and
  Toronto the airports' sites refused the read), Miguel chose "Publica os 12 agora". The
  twelve are marked `reviewed: true` with `last_checked: 2026-12-04`.
- **The rule does not change** (D33, D74): only a human decides that an article is
  published. The next batch is asked again, with its own numbers; `dubai-em-3-dias` still
  waits (D77). Each file's first comment lines say how it was written, checked and
  published, and its `# Re-check:` lines (at most eight) say what the next review looks at.
- **The content lint lets a place keep its own name.** The English UI word list holds
  "Next" and Eindhoven's museum is the Next Nature Museum: `web/test/pt-lint.test.ts`
  takes the whole names of `PLACE_NAMES` out of an article's text before the word lists
  run. The word alone still fails.
- **No price** in any of them, and no change to the contract. Their destination hubs and
  route pages link them, the hubs become indexed (D55), and the next full paths create their
  affiliate block links (D37, within the link budget).
- **Tests:** the web suite builds the fixture site with the real reviewed entries
  (`web/test/pt-lint.test.ts`, `content.test.ts`, `content-pages.test.ts`, the internal links);
  `tests/test_affiliate_blocks.py` reads the same front matter.

## D79: Visual overhaul: "Calçada" replaces "Caderno de Viagem" (2026-12-21)
- **Context.** Miguel asked for a visual and UX overhaul of the site. D20's look (cream paper,
  terracotta, double rules, serif for everything) had three problems on the pages of today: it
  showed almost no photographs, so a page about a place looked like a page of text; prices in a
  high-contrast serif were slow to compare in a list; and long pages (route, origin, destinations)
  gave every section the same weight. This decision replaces D20's palette and components and
  amends D22 (fonts), D28 (tokens), D60 and D67 (home page), D66 (preloads, early button).
- **The direction.** Azulejo cobalt, limestone and basalt neutrals, the wave pavement ("mar
  largo") as the one ornament (`src/lib/calcada.ts`, `Calcada.astro`: one SVG pattern, no file),
  and the logo's dot in vermilion as the mark of what is live. The contract is
  `docs/design/design-system.md`; values only in `renderer/tokens.py`, as before, with new
  tokens `hero`, `on-hero`, `on-hero-muted`, `spot`, the type size `figure` and the family `ui`.
  Every text pair passes WCAG AA in light and dark (lowest 5.48:1, tested).
- **Type.** Fraunces for places and headlines; the device's own sans (`font-ui`) for prices,
  dates, labels, forms and short text; Source Serif 4 only in the body of itineraries and tips and
  on the slides. So a page outside the articles preloads one font file (87 kB) instead of two
  (311 kB); `web/test/fonts.test.ts` pins which page has which.
- **The destination photos are on the site.** The pipeline already had one Pixabay photo per
  destination for the slides. The build now writes it twice, `/img/destinos/<slug>.webp`
  (720 x 900) and `<slug>-mini.webp` (192 x 192, about 6 kB), at the hub's slug
  (`website.destination_image_paths`), and the contract names them:
  `destinations.json` `photo.images {large, small}`, an additive v1 field (the committed fixture
  was hand-edited for it, on its 8 destinations with a photo, with the values an export writes).
  `pipeline.web_photo` converts a photo once and keeps the result under `photos-web/` in the
  object store, named after its source and the crop; so only the first full path downloads the
  originals (about 160). A photo that is missing or unreadable never stops the build: the pages'
  own cobalt placeholder is written at its path and the build's report names it. A page credits
  its large photo, with a link (D5); a card or a row leads to a page that does.
- **What changed for the visitor.**
  - *Home page:* a cobalt top with the "De, Para" finder as its one control, the live promotions as
    photo cards (one alone takes the width, two share it: `PromotionGrid.astro`), the low prices per
    origin with thumbnails, the next pontes, itineraries and tips, and the expired promotions last.
  - *Promotion page:* the destination's photo instead of the slide carousel (it repeated the page's
    text as an image, and the slides stay as the page's OG image and for the posts), a price panel
    with the booking button on every screen (`[data-cta-early]`, D66's phone-only button), then the
    details. The button under the details repeats it on phones only.
  - *Route page and destination hub:* the answer first ("Mais barato agora", in a panel beside the
    photo), a jump list "Nesta página", a calendar of two months side by side whose lowest third is
    tinted (months with at least six priced days, `routes.LOW_THIRD_MIN_DAYS`), and a bar per month
    against the route's dearest typical low (`MonthRow.share`); the number is always beside it.
  - *Lists of places* (origin pages, prices by month, `/destinos/`): photo, name, price, in up to
    three columns, the whole row one link. The school holidays of an origin sit in a `<details>`.
  - *Explorer:* the filters two by two on a phone (half the height), the switches on one line.
  - *Articles:* the photo and the article's sections beside the text, in view while reading.
  - *Header:* slim, in view from `md` up; on phones one row that scrolls sideways, started where the
    page's own section shows (`Base.astro`'s script: it reads the page, stores nothing).
  - *Everywhere:* a line of dates breaks between the two dates, never inside one
    (`src/lib/trip-dates.ts`), and a price never parts from its "€".
- **What did not change.** Every rule about prices: `data-obs` / `data-deal` / `data-route`, the
  booking button only through `cta.ts` with its disclosure, low-price rows only through
  `low-prices.ts`, nothing said that the contract does not say. No URL, no copy rule, no cookie, no
  storage, no third-party request, no new dependency, no new font file.
- **The slides** take the new colours and keep D20's composition (double rules, square corners,
  serif prices): Instagram and Telegram stay paused (D46), so a redesign there waits. Slides already
  rendered keep their old look until their promotion is rendered again; only a shared link's
  preview image shows it.
- **Not chosen.** A webfont sans (Inter and the like): one more download for what the device already
  has. Photos of each slide's size on lists: 192 px is enough at 56 px on a 3x screen. A map: no
  third party (D34). A "Menu" button on phones: it hides six links behind a seventh.
- **Tests:** `web/test/calcada.test.ts`, `photos.test.ts` (views, credit, sizes, `trip-dates`),
  `pages.test.ts` (button on every screen, photo stand-ins of a fixture build),
  `routes.test.ts` (the bar), `fonts.test.ts`, `tokens.test.ts`; `tests/test_destination_photos.py`
  (converted once, taken from the store on a runner, missing and broken photos),
  `tests/test_actions.py` (a fresh runner builds the same photos), `tests/test_design_system.py`.

## D80: The photo of a destination can be chosen by hand (2026-12-21)

- **Why.** D79 puts the destination photos on the site, large and on every list. They were chosen by
  a search (D23), for the slides. All 160 were looked at, as the site cuts them (4:5 and 1:1): 67
  were weak. 22 showed another place or no recognisable one (Naples was a beach in Florida, Bucharest a
  bird), 11 were too dark, 9 had no colour or lost their subject in the crop, and 25 had one of
  these faults on destinations with dormant routes only, whose pages stay online. Six Azores
  islands showed the same photo of a seventh, São Jorge.
- **Why not better queries.** A better `photos.queries` entry alone changes nothing: a run fetches a
  photo only for a destination that has none. And a query does not stay put: Pixabay orders by
  popularity, so the query for Châlons-en-Champagne already returns another photo than in October.
  The search also sees vertical photos only, and most of the good ones are horizontal.
- **`photos.pins` (Miguel, 2026-12-21).** Destination code → the photo's Pixabay number. The run
  fetches exactly that photo and stores its credit when the stored photo is another one, at most
  `photos.max_per_run` a run, after the destinations that have no photo. It holds for destinations
  with dormant routes too. A pinned photo that Pixabay no longer has is reported and retried, and the
  photo there was stays: a pin never falls back to a search.
- **`null` = no photo.** Pixabay has no true photo of Saint-Étienne (the site showed Moscow),
  Brive, Rodez or Graciosa. They show the cobalt placeholder of D79: no picture is better than a
  picture of another place (the same rule as for prices: nothing invented).
- **The file carries the number** (`BCN-4940349.jpg`, once `BCN.jpg`), for every photo fetched from now
  on. Before, a swap overwrote the file while the credit sat in the database: a `photos fetch
  --force` on a PC replaced the picture in the bucket and left the published credit naming another
  photographer. Now the old file stays with the old credit until the new row is stored.
- **Compromises.** Dole (trees by the canal), Sal (houses in a village, not the beach: the prettier
  photos name no island), Eindhoven (a cyclist passes in front of the Blob), Billund (a Lego dragon
  in Legoland). A better photo is one number away.
- **Measured** on a copy of the production database of 2026-12-21: 63 photos fetched, 4 removed, the
  other 93 untouched, and a second run asked Pixabay nothing.
- **When it shows.** The first run after the merge fetches 20 photos and rebuilds the site (config
  is part of the run path); the next ones fetch the rest, 20 at a time, and the site takes them at
  its next rebuild, at most every `site.refresh_min_gap_minutes` (120) for data alone (D46).
- **What stays.** Slides already rendered keep their old photo until their promotion is rendered
  again, as in D79; the site's pages do not use the slides' photo.
- **Tests:** `tests/test_photo_pins.py`, `tests/test_photos.py`.

## D81: Ryanair by groups of airports, and the baggage of every Ryanair price (2026-12-25)

**Context.** Miguel, 2026-12-25: the prices must be right and say whether baggage is included,
and drops must be caught fast, so that visitors can still buy. Measured read-only that day on the
bucket's database (generation 3084) and the run archives:

- Each Ryanair (airport pair, month) was asked every 15.5 h at the median (p90 17 h). Of the last
  45 days' promotions, a Ryanair one lived 18.5 h at the median. In the 34 762 drops of 14 days,
  the trip had last been seen at its old price 16 h before (median).
- 42 % of the 13 440 requests brought no fare.
- Baggage was unknown on all 6 587 Ryanair offers of the last 24 h and on 1 543 of 1 568 of the
  cache's; on 153 of the 161 routes' cheapest cache offers.

**Decision.**

- **One request asks up to 24 airports** (`hotlist.Group`, `ryanair.fetch_group`):
  `roundTripFares` takes `arrivalAirportIataCodes`, a list. Pairs share a request when they leave
  from the same airport with the same nights range (D52), because the range is part of the
  question. Checked live on 2026-12-25 with the site's user-agent: the fares of a listed airport
  equal the ones of a request of its own (STN, CPH, AGP from OPO; STN, AGP from LIS), and an
  airport missing from the answer has no fare of its own either. Without a list the answer is cut
  at 18 airports (`nextPage`, read with `pageNumber`), so `fetch_group` reads every page and fails
  the task past `MAX_PAGES`: a short answer would read as fares that are gone.
- **D47's volume does not change:** 20 requests a run, one at a time, no retries, the first wall
  pauses the source. The rotation should take about 2 h instead of 15.5; the run log's "tasks in
  rotation" gives the real figure.
- **`answer_hours` 24 → 6** (D69): a fare the airline no longer answers leaves the site within
  6 hours, and two rotations may fail before a good price does.
- **Old days are thinned** (`db.thin_airline_history`, after each airline step): more visits store
  more prices of the same trip, and every run downloads and uploads the database (350 MB). Offers
  last seen more than `every_price_days` (14) ago keep one row per trip and found day, the
  cheapest, plus any row a deal or partner link points to. A day's low, which the typical low is
  made of, does not change. The payloads stay in the run archive. A backtest that replays runs
  older than 14 days sees each day's cheapest price only.
- **Baggage of Ryanair's own fares: none checked.** The fare finder prices the basic fare, and
  Ryanair's bag policy says "All our fares include one small personal bag" (40 x 30 x 20 cm, under
  the seat), the rest being paid options (`ryanair.BAG_POLICY`, read 2026-12-25). It is the seller's
  published rule, not a guess (D43). Schema v22 sets it on the rows stored before.
- **Words:** "só bagagem de mão" becomes "sem mala de porão": the partner's data says only
  whether a checked bag is included, and a visitor could read "bagagem de mão" as a cabin
  trolley. An airline's own fare adds "só uma mala pequena debaixo do banco".
- **The route page's "Mais barato agora" says its baggage.** The enrichment (D43) also asks about
  each route's cheapest offer when it is the cache's, after the candidates and the low prices, in
  the same budget; an offer without a match waits 24 h (meta `enrich.asked`).

- **A probe search that finds nothing keeps the page it stopped at** (`engine.Missed`, `missed` on
  the record: address, title, up to 8000 characters of text, number of rows). Google Flights gave a
  price in 1 of 200 searches on 2026-12-21 and 22 while Kayak answered all 200; 111 stopped at the
  return list, and the record did not say why. The text tells a changed page (fix the parser) from
  one Google did not serve (report a wall and pause, never a way around it). Needs the probe's image
  rebuilt.

**To watch.** More visits a day find lower daily lows, so typical lows and the new-low bar may move
down a little while the history mixes both rhythms: compare the promotions a week and their
survival (`escapadinha outcomes`) after two weeks. The other airlines still come from the cache
(Wizz Air and easyJet stay closed doors, D47).

**Tests:** `tests/test_hotlist.py`, `tests/test_ryanair.py`, `tests/test_airlines.py` (thinning),
`tests/test_enrich.py` (v22, the cheapest offer), `web/test/format.test.ts`.

## D84. Response coverage, expiry and the collection budget (2026-12-27)

The [audit on generation 3146](docs/research/2026-12-27-auditoria-ponto-nomada.md)
found witnessed prices conflated with requests. A deduplicated observation cannot record
that a route returned nothing. One metadata document per source now stores the last successful
run for each route-month (airport-month for Ryanair), including empty results, and the scopes
that failed on the latest pass. Old months roll off. No database migration or raw payloads
in metadata. The first run after upgrade starts with the existing observations.

- Validate amounts, currency, route, departure month, stops and booking journey at ingress.
  An entirely unreadable payload is a failure. The collector and the approval Function agree
  on the shared cache cases. Airport, stop and currency differences cannot refresh a legacy
  observation through a deduplication collision.
- Enrichment must match the priced journey, not just the two dates. A missing or
  ambiguous result leaves the detail unknown. Report usable comparisons per engine
  and per search, independently of the number of sellers. A series of at least ten
  empty searches is visible even if another engine still returns options.
- Check published deals too. A missing matching fare in a successful response can expire a
  deal. On a failure or rotation gap allow six hours from the last successful verification
  (or detection) before expiring, without inventing a verification or price. A standalone
  export uses the same expiry rules on a copy. No current fare departing today in Lisbon.
  Keep the latest comparison only at the same airport and within 24 hours. Probes remain
  comparison sources. D53 tolerance and D65 probe thresholds stand.
- Keep all 80 D45 routes. Add up to 60 active routes with at least seven discovery days in
  the preceding 30 days in the regular cache window. Rank by independent days, ties by route
  key. Excluding far-month evidence avoids self-selection. On this copy it costs 174 extra
  tasks on the daily pass, zero on regular runs. A pass with over 10% failed scopes is
  retried. Set `extra_deep_routes: 0` for the previous demand-only selection.
- D81 grouping uses airport pairs observed nonstop in both directions. Fit whole months in
  a 90-task rotation, between the configured near and far horizons. On this copy 18 groups
  fit five months. Extra pages and rechecks share the hard 20-request cap. Prioritize deals
  checked longest ago. Keep identification, sequential access, no retry and the 24-hour
  pause on a wall or 403/429. A partial page sequence is never authoritative.

## D85. A fall in an observed fare and the price tiers (2026-12-27)

Keep the D24 thresholds and D44 monthly low. Separate the question "did this flight get
cheaper?" from "is this cheap for this route and month?". `price_drops.find` compares the
calendar winner with the minimum observed on at least three distinct days in the seven days
before yesterday. Require identical airline product, airports, both departures, flight number,
nonstop legs and known baggage terms. Currently only the airline's own basic fare qualifies.
Require at least 5 euros and 10% off that minimum, rounded down in cents, a current price
no higher than the mature monthly typical low and a sighting in the past six hours. Suppress
rebounds after a cheaper sighting today or yesterday. Both prices and dates remain traceable.
This editorial signal never creates a deal or dispatches an alert.

Extending a calendar can produce a spurious new low on its first day. With
`review.auto_approve.require_airline_history` on, an airline deal needs independent history
of its own source, airport pair and departure month before the normal automatic approval.
Thin samples remain reviewable. The replay now includes airline run endpoints, excludes
comparison sources and treats an unchecked trip separately from an answered one. Missing
intermediate polls cannot be reconstructed from deduplication. The optional
`scripts/backtest_drops.py --archives` checks the reconstructed signals against original
responses, distinguishing missing fare, missed search and truncated follow-up. Use the
14-day study as a diagnostic and measure post-release outcomes independently.

## D86. Flight selection and reading on the same site (2026-12-27)

Keep D79's visual identity and the static Astro build. The home finder takes visitors to an
origin or to a real calendar month. Show drops only when measured and otherwise show calendar
fares under their own title. The explorer can search all observed date pairs as well as low
prices, persist filters in a shareable URL and link to the exact date pair. If it disappeared,
show that fact. Only a dated airline quote can carry its direct booking URL. A separate set
of checked domestic navigation links offers alternatives when coverage is thin.

The optional v1 fields include `routes[].drop`, calendar evidence and the two departure
clocks when supplied by the airline. Friday evening to Sunday requires two nights, departure
at or after 17:00 on Friday and return departure at or after 16:00 on Sunday. No inference
from UTC timestamps, flight duration, traveller location or month averages. The same predicate
powers the home selection and both search modes.

On hubs, promotions and guides, compare only full departure months after the current
Lisbon month. Guides and promotions need at least two comparable months per origin.
The historical chart on a route retains past months. A grouped promotion can mix direct
and partner dates. Show the arrival airport and seller per date, the direct disclosure
on the relevant row and a partner disclosure whenever any of those dates requires it.

The collection instant `meta.run.finished_at` is now part of the site-data digest (D35).
The warning for older data uses it and `meta.detector.max_unchecked_hours`, with D46's
throttle still applying. Run ids, export times and observation counts remain bookkeeping.
The general Atom feed and one per origin share the same approved-promotion filter.
Destination photos can carry a smaller `images.card`. Use AVIF artwork with WebP fallback,
the italic [title subset](docs/design/costa.md) and Source Serif 4 at optical size 18.

Reviewed articles support text and departure filters, trips of a similar length, a local
two-scenario budget, sharing and printing. Distinct share images are built statically using
the site's licensed fonts, illustrations and credited matching photos. Missing artwork falls
back to typography. `scripts/export_reading.py` prints only public, canonical, non-fixture
articles from a complete local build, with scripts and external requests disabled. Print
styles keep sources and the verification date, omitting interactive fares and ads. New
unreviewed articles stay outside production, search, sharing and PDFs.

## D87. Keep the Instagram drafts out while the channels are paused (2026-12-28)

D46's pause stands. The local studio, its drafts and the profile page wait on their own
branch, with the entries D97, D102 and D106: those numbers are taken. What ships here only
protects a later send (D88, D90). Deal templates describe direct airline fares and partner
offers separately, with the baggage terms and the disclosure of each.

## D88. Attach rechecks to the exact observation (2026-12-27)

Multiple tickets for the same route, dates and amount can have different baggage or find
times. A later search could move the public evidence without a recheck. Schema v23 adds
`deals.checked_observation_id`, a nullable foreign key. Scheduled and local checks record
the chosen stored quote alongside the verdict, including a rise that expires the deal.
An answered withdrawal clears the reference. A timeout preserves the last actual check.
History thinning protects both recheck and rendering evidence. Leave old ids null. Legacy
lookups are limited to matching evidence already fetched at the time of the check.

For live dates, `promotions[].latest` can now provide the whole offer in v1. The website
continues to read older price-only exports. D66's public page, carousel, caption and
additional dates must use the same checked quote. This changes D66's handling of the find
date, airline, baggage and airport. A new fare with unknown baggage cannot inherit a bag
from the ticket originally detected. A rise also suppresses the claim that the new price
is the lowest ever observed. Keep the original detection and baseline for the reviewer.
Only a lost bag withdraws a promotion whose price holds. The same flights with a bag
added are the same offer or better, and the page shows the new quote's own terms.

Only a copy in memory was migrated for the audit. Before release, retain the previous
snapshot and update all readers that enforce the schema version. An older binary refuses
v23. A rollback must account for any writes since the snapshot.

To go back without losing a run: revert the merge, then keep `SCHEMA_VERSION = 23`,
`MIGRATIONS[23]` and the three columns of `schema.sql`. The older code ignores the
columns (the independent review collected, rechecked, detected and exported with it on a
v23 database). A plain `git revert` stops every run with "newer than this code". The
daily backup is the other way back, and can be a day old.

When an expired legacy reason quotes a price without compatible evidence, keep the
internal decision and omit that amount from public copy. In the 27 December audit,
20 of 60 archived dates had no such evidence. Fractional-cent statistics use the same
conversion to integer cents for display, export and independent reconciliation.
The source amounts and the detection thresholds are unchanged.

## D89. Update build and image dependencies (2026-12-27)

The site stays static. Refresh the lockfile with the Node version used in CI and keep
the CSS selector overrides scoped to SVGO. Exercise SVG optimisation in the test suite.
The Python lock updates Pillow to 13.0.0, certifi to 2026.11.20 and opentelemetry-api
to the 1.45.2 patch release. This keeps the FastAPI telemetry imports compatible.
The remaining Pillow advisory
[GHSA-rr9w-vmjp-9cg9](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9)
applies to ImageMath operations that this project does not use. No fixed release was
available at audit time. Keep reporting it, follow the upstream release and retest the
image pipeline after updating. Do not suppress the advisory in tooling.

## D90. Keep the public cover and caption on the same fare (2026-12-27)

Use the price shown on the page to choose the promotion's lead. On expired pages
this is the detected amount. Ranking by the price that caused expiry had selected a
dearer date on two archived pages in the audit and broken one oldest-first tie.
If a changed legacy price cannot be traced, wait for a new recheck and withdraw its
booking link from the export. Keep the internal deal available for a new check.

When a render fails, omit the old images from the public item. Wait for a matching
render before sending. Give slides with a different observation id their own directory.
The existing JPEG check now waits for this exact version to reach the site.

A post belongs to its promotion. Its first date can be different from the one selected
as the cover. Only the selected date's verification counts. Save the pairs of deal and
observation ids in `posting_queue.quoted_fares` (nullable JSON in the same v23 upgrade)
as a real send starts. A retry reconciles that same subject, even if a different date
has become cheaper. Keep Telegram's original detection id for duplicate prevention
and record the shown id separately. Instagram checks for an earlier successful send
before refusing to reuse a caption whose dates or prices changed. A pending story
uses the original carousel's lead and is skipped if its quote has changed. Delivery
and retries are tested with mock providers. Both real channels stay paused.

## D91. Distinguish a missing check from a price change (2026-12-27)

D84's time limit can end a promotion even when the last price has never moved. Record
that case in `deals.confirmation_missing` in the same unreleased v23 migration.
Keep the actual time of the last successful check. Retire the expired row's internal
deduplication key without changing the deal id. A later successful response may create a
new candidate for the same product at the same or a lower price, subject to all the
normal checks. Expiry after an actual fare increase keeps the D53 churn protection.
This includes the first complete answer following a D47 pause. D47's pause after a
challenge and the existing request ceiling still apply.

A new observation id alone is insufficient to withdraw a queued caption that still
matches every fare. Compare identity, terms and cents for all the dates quoted. A new
date outside that set is harmless. Preserve the quotes referenced in the posting queue
during history thinning. A change to a live promotion's terms, or its disappearance,
must reach the site immediately. A newer timestamp alone still observes D46.

Ryanair's cursor now accounts for the requests actually attempted. When pagination
exhausts the budget in the middle of a group, try that group first next time unless
it alone exhausted the rotation budget. This avoids skipping the unattempted tail
and pinning the whole rotation to an oversized response.

D85's minimum includes confirmations of older rows inside the reference week. Require
three distinct discovery dates and three distinct collection dates for independent
observations inside it. A repeated quote can lower the minimum but cannot mature the
sample on its own. The optional `week` carries a receipt or a gap for each UTC day.
The two stored instants prove the first and last sightings only. Do not interpolate
between them. An individual bar links to its observation just like a price on a card.

## D92. Keep the traveller's choice visible (2026-12-27)

An obsolete date pair suppresses the default calendar suggestions and the cheapest
offer until a new explicit selection. Preserve the original query so a refresh keeps
the warning. An invalid, repeated, contradictory or retired explorer filter requires
correction or reset. Months, holiday windows and weekends link to actual dates. When
there is no low price, show a small set of calendar alternatives for that window
with an explicit link to the same filtered search. Omit empty month shortcuts.

Absolute observation times remain visible in static HTML. On an open page the relative
time and collection warning refresh together. Identify each fare as a price we found,
show how many days underpin the typical low and use the exact comparison dates on a
drop. The gadget in the hand luggage tip checks only personal items under the seat.
Compare the three sorted sides independently and check supplied weight only where
the operator gives a limit. Its results cannot modify the baggage field of a fare.

## D93. Get from the actual airport to the city (2026-12-27)

D66 also applies to the calendar, the explorer and guide recommendations. Expand the
exported label map only for unambiguous single-airport cities whose city and airport
codes agree. Add explicit names for other observed landings including Santos Dumont,
Haneda and JFK. The public Travelpayouts airports and cities catalogues were checked
on 27 December. Flag long approaches including Stansted, Luton and Malpensa. Eindhoven
serves the city itself here. Do not guess driving distances or connections.

The site builds transport advice from `web/src/lib/airport-transport.json`, checked
on the same date against each linked airport, operator, carrier or tourism authority.
Match both the arrival airport and the destination. Display the actual landing even if
the route catalogue lists only another airport. Missing evidence yields no shortcut.
An airport note appears once per page. Its local link follows the date selection.
Never load a third-party timetable on a page view. The crawler matches each calendar
control's price, dates, airport, transport fragment and booking target to the export.

## D94. Revisit the drops people can see (2026-12-27)

Persist the observation ids and times of the drops on the latest successful full
path in `site.drop_checks`. At the next airline passes, after promotions, consider
a check of the exact evidence the site displayed when it is between 90 minutes and
six hours old. Exclude departures today, newer results, withdrawn trips and failed
checks. A draft export never schedules checks.

Advance only group-months already in the ordinary rotation, up to a fifth of the
remaining task slots. Keep the 20-request ceiling including pagination, the D91
cursor and the D47 stop at the first wall. In a long rotation, skip recently completed
groups only if every airport has a fresh answer. A second request for the same group
would otherwise buy less coverage. The offline simulation in
`scripts/audit_flights.py --rotation` assumes one page per group and half-hourly
success. It compares times until the first request, without claiming that the fare
will still be there.

## D95. From a calendar date to a partner search (2026-12-27)

The Aviasales cache also supplies a search URL. The path encodes the departure and
return days and the two cities for one adult. Before using it for a calendar day,
check the configured HTTPS host, the exact days, the original search date, currency
and expected price. In the 27 December copy one Porto–Nantes result asked to open a
search with a different amount. Keep the observation and omit its link. A city
search may return another airport or a different fare.

Only an API-issued website Project link for that observation can be `partner_link`
in the optional calendar fields. It is mutually exclusive with `airline_link`.
Reuse the per-observation cache after the low-price links, including their successful
conversions. A separate cap of 50 new calendar links per collection run is part of
the existing shared 300, after destination and low-price links. Start with route
minima, then month minima. Record calendar attempts against the run even on failure.
A missing link may lead to the local, click-only search form, explicitly asking the
visitor to enter dates. A different airport of departure always requires an explicit
selection of a different route.

A seller change removes the old link and disclosure. Both the calendar and lead
offer use the partner's name and the affiliate disclosure with the search. Changing
the day may instead reveal an airline or a form. An obsolete choice clears all three.
The offline crawl checks the selected link against the export and the partner URL
against the stored conversion and original observation.

## D96. Recover dormant routes with separately checked airports (2026-12-27)

The cache can miss an entire direction for months. A dormant route would then
be excluded from the airline rotation even when both flights were on sale. Seven
isolated requests to the existing fare finder on 27 December returned 373 different
departure days across 23 such routes, 20 from Faro and three from Porto. Keep
the checked route and actual landing codes in config with the date of the evidence.
The samples never entered the public price database.

During the source's lookback window, fill only spare slots in existing groups with
the same origin and stay range. Require an exact route catalogue mapping, respect
exclusions and reject duplicates. The check is valid for planning only. Reactivate
a dormant route when a successful or partial run receives a fresh eligible return
fare for it. A blocked run never reactivates a route. The next rotation can use
the stored observations themselves. Without such evidence the extra directions
age out. On the audit copy this expands 115 to 138 pairs in the same 18 groups.

If the airline supplied fares over the last 30 days and the cache supplied none,
a complete successful check of every near month can stand for up to six hours
before asking the cache again. Never wait on a failed or missing answer, a new
month, an open deal, a day’s pass or a route on which the cache returned a price.
If all eligible routes would be deferred, run the pass. The airline rotation,
checks on currently priced routes, expiry rules and collection limits remain
independent of this spacing. Record the count in the plan summary.

## D98. Send a landscape cover to small screens (2026-12-27)

A mobile route header showed a wide slice from a 720 × 900 portrait. In the first
audit build, fetching the portraits for all 156 destinations took 15,369,546 bytes.
The landscape covers of the same scenes took 6,963,422. These are totals across
destinations. An individual reader downloads one of the two versions.

Keep the converted portrait as the source in `photos-web/`. Generate the 360 × 450
card, 720 × 360 landscape and 192 × 192 thumbnail alongside the portrait in the
site build. `website.images.focus_y` keeps the vertical focal points of shortlisted
photos with their image IDs. Forward the optional `photo.focus_y` and
`photo.images.wide` in site v1. The browser chooses the landscape image below
48 rem for article, promotion, route and destination headers. Older exports still
work. Loading a new photo under an old credit would misattribute it. Use the same
placeholder and missing-photo report as for an unreadable file on a mismatch.

## D99. Independent subscriptions for promotions and measured drops (2026-12-28)

Keep the existing national and per-airport promotion feeds intact. Give automatic
comparisons their own Atom feeds at `/alertas/descidas.xml` and
`/partidas/<origem>/descidas.xml`. Publish both addresses on `/alertas/` and
advertise the local feeds on origin pages. These are static documents. They
require no subscriber database, session, delivery service or third-party code.

Key a drop entry by the current observation, including in its local feed. A new
check of that observation updates it in place. The link carries both observations
and targets `#descida`. If either ID changes, goes missing or repeats in the
query, an enhanced route page explains what happened and offers a deliberate
way to see the current options. Without scripting, a vanished comparison still
has a destination, and the page explains how to check the present quote against
a saved one. A reader can keep an old entry after it leaves the feed.

The offline checker independently reads the assembled XML for every scope,
including empty feeds, and compares the entries, links, IDs, dates and amounts
against the same export. See `website/feeds.py` and `scripts/audit_site.py`.

## D100. Separate a stored response from a completed observation (2026-12-28)

An interrupted collection can have inserted observations before finishing the
run. Keep those rows available for diagnosis. Require a completed successful
or partial run for evidence used in detection, history, a recheck, the website,
a source comparison or a replay. A partial batch can supply evidence only for
what answered. Read the completion state in batches and check the first and
most recent sightings independently. An unfinished repeat gives the quote no
extra life. No inference about the days between the two sightings.

`collector.coverage.Receipts` resolves the latest response for each source and
route, month and airline airport where applicable. A completed empty answer is
evidence for that scope. A failure is an unknown. An incomplete list can confirm
a named flight without withdrawing an absent one. Keep this policy outside
`pipeline.py`. Let `recheck.scheduled_recheck` apply the confirmation deadline
even in an empty cycle. Keep the time of the successful observation on a
recheck. Raw archives and the historical data stay intact.

## D101. Preserve filters through a refresh (2026-12-28)

On a phone keep departure, budget, month and number of nights in sight. Open
advanced controls when the link uses them. A count takes the reader to the
results, with a way back to edit the search. Preserve the existing static list
and its explanation for readers without scripts. Treat a repeated known field
as ambiguous even if its first value is empty. Tracking parameters remain inert.

The build checks both airport and generation for each data file. A visitor can
also leave the explorer open during a deployment. Check the airport on the file
and the labels, and its generation against the open page. On a mismatch, clear
results and offer to refresh with the chosen filters. Discard failed requests
even if the user has just switched airports. Allow retry without reloading on a
network failure. Audit the six assembled files against the public low-price
rows, route paths and exact calendars, including times and arrival airports.

Found in the review of #127, before the merge:
- The explorer's script no longer imports any part of itself later. A release replaces the
  hashed files, so a tab opened before it asked for a file that was gone, again and again. All
  of the page's scripts travel in under 10 KB (`web/test/explorer-pages.test.ts`).
- A trip that leaves today, or left, is not a result (`Filters.after`): it no longer takes the
  place of the destination's next trip. The page searches again when the Lisbon day changes.
- A link with every price and the discount order keeps that order until the visitor settles
  which of the two to change.

## D103. Recheck dormant domestic routes in the daily pass (2026-12-28)

A dormant city can stay out of the cache plan indefinitely. A check of all
20 routes from Ponta Delgada and Terceira found a usable inter-island
date outside the active list. Carrier search links are useful to readers,
but are not evidence of a fare.

Use the existing Travelpayouts API with the same market, rate limit and
duration rules. Append only the near months of up to
`collector.domestic_recovery_routes` included dormant domestic routes
(default 0, configured 20, hard limit 20). Rotate in route-key order by
Lisbon day, without demand sorting. Preserve the active plan and the
regular half-hour schedule. The trial adds 54 requests once a day on this
sample. A reactivation also changes future regular plans.

Screen each returned option **before** storage. Require both airports, the
planned month, an actual source date, freshness, currency and compliance
with the route rules. Unusable options stay in the raw response only, even
beside a good one. As with the airline, only a new eligible observation
in a completed successful or partial run can reactivate the route. An
empty or failed response never does. Respect explicit route exclusions.

## D104. Check the prices in the rendered document (2026-12-28)

The JSON export can be correct while the wording or markup attaches the
wrong evidence to a price. Include the real site in the same trace check
used for fixtures. `npm run audit:prices -- <site-dir> <data-dir>` in
`web/` reads the build and its matching export offline, including metadata,
split text nodes and structured data. It complements the itinerary, feed
and database checks in `scripts/audit_site.py`.

Give chart dates, prices and optional times separate spoken labels. In an
expiry notice, only the observed increase belongs to the last quote.
The typical low belongs to the deal, even if the amounts coincide. Keep
the original explanation for review, but only publish amounts that can
be reconstructed from the same observation and historical reference.

## D105. Compare trip costs from the actual fares on the page (2026-12-28)

Reuse the same local calculator on guides and routes. A reader can send a
calendar choice, a recent low or the current side of a drop to option A or B.
Use its observation, both dates, the arrival airport when known and the full
round trip price. Never read a price from a query parameter. A missing date
clears the controls. Editing a fare or the stay removes its association with
the observation. Keep manually entered extras when changing a flight. The
form does not store, send or include its contents in the address.

Compare unrounded group totals in cents. Split the total only for the average
per person. If one side omits an expense entered on the other side, ask for
an explicit value before declaring a saving. Ignore accommodation for a
zero-night trip. The comparison shows both totals together and returns focus
to the selected departure. Keep a plain list of dates when scripts are off.

## D107. Offer a cheaper week without calling it a price drop (2026-12-28)

The calendar can answer a different question from D85. Would the same length
of stay cost less exactly one week earlier or later? Use only direct airline
quotes from one route with the same arrival airport, airline, known baggage
and both local departure times. Require both legs to move by seven calendar
days in the same direction. Do the arithmetic in whole cents and require both
a 10% and a 5 EUR difference. Pick the cheaper matching week. Prefer the
later one on a tie. Round the displayed percentage down.

Build the mapping once per route, including departures in a different month
or year. The calendar resolves the reference to another actual observation,
preserves both dates in the link and offers the two fares to D105 together.
The offline audit reconstructs the mapping and percentages independently.
This comparison creates no history, promotion, alert or booking link.

## D108. Keep expiry working through a cache outage (2026-12-28)

Share a request budget across collection workers. Stop starting requests at
12 minutes, after 16 consecutive timeouts or on a refusal. A skipped scope
counts as missing evidence and costs no request. Retry missed distant months
on regular passes. Preserve confirmed airline answers from a partial pass.
The airline step asks one request at a time, so it stops after 3 timeouts in a
row (90 seconds, not the 10 minutes of a whole pass) without a pause.
When degraded, recheck, expire and refresh the site before reporting failure.
Defer approvals and new posts. Run a full refresh on recovery.

## D109. Reassess a different flight on the same dates (2026-12-28)

After an unpublished cache fare disappears, another explicitly identified
carrier or arrival airport at the same or a lower price can enter as a new
candidate. Require a confirmation at or after withdrawal and all normal gates.
Keep sales, rejections and actual rises protected. After a timeout, allow a
fresh match of the same flights before baggage enrichment. Never copy old
bag terms. In Dubai searches, accept a Sharjah search only with matching SHJ
airport evidence. Preserve the actual landing airport on screen and on recheck.

## D110. Preserve what a visitor clicked (2026-12-28)

The homepage links to the exact drop receipt or dated calendar search. Show quote age on guides. Reveal invalid advanced filters, preserve
the cost comparison fragment, and retire expired booking and comparison
actions even when a visitor leaves a page open overnight.

## D111. Carry source refusals across checks and rotate retries (2026-12-28)

Apply the Ryanair pause to live checks as well as scheduled requests. A
Travelpayouts 429 pauses Python price requests for at least one rate window,
a 403 for one collection interval. Honour longer Retry-After instructions.
Keep each pause in metadata and never use it to withdraw a fare directly.

Open deals go first, then unanswered active scopes ordered by last success
and last attempt. A skipped scope has not had a turn. Keep dormant recovery
last. A refusal, an incomplete pass or fewer than nine answers out of ten
prevents both the daily marker and the release of new deals.

## D112. Measure re-entries, and give every Travelpayouts client the same manners (2026-12-28)

**The backtest follows a trip after it leaves.** It now replays every finished
cycle, including one where the cache failed, and rechecks its own open deals
before each detection. A withdrawn trip can return under the pipeline's rules
(D91, D109) and is counted as `returned`. On the 14 days to 26 December (672
cycles) the configured detector gives 29 candidates on 19 routes, as many as
before. Seven are the same dates as a deal of the previous seven days. A first
version gave 30. The copy keeps only a row's first and last sighting, and an
airline fare confirmed at every step in between read as six hours of silence.
Now those steps confirm it, and a near month without rows in a complete cache
collection is an answer, not a silence. Still outside: rejections, posts,
baggage enrichment, the re-evaluation of the queue (D40) and the probe's
expiry (D65). An empty airline answer cannot be told from a silence.

**A silence does not admit another carrier.** After a timeout only the same
flights can return. Another carrier on the same dates stays blocked for
`dedupe_days`. The alternative was built and measured. Sixty days gave 15 cache
candidates in 2,868 cycles. A silence of 7, 12 or 24 hours after each one (45
trials) brought the same fare back 13, 11 and 9 times and another carrier
never, with or without the extra rule. A silence says nothing about the first
flight, while an answer without it does. The rule was removed.

**One request loop.** `travelpayouts.request_json` serves the price client and
the GraphQL client. This amends D43, whose client waited and asked again after
a 429, up to three times per query, without a time limit. A 403 or 429 now
ends the GraphQL queries, 16 timeouts in a row or three minutes do too, and
the offers left are asked on a later run. The refusal pauses that API alone
(`collector.travelpayouts-graphql.blocked`), counted from the refusal, so the
special offers of the same run do not ask it again. The history has no refusal
in 3,189 of these steps and the longest took 61 seconds.

**A live check is one request.** The approvals run on the full path's 20-minute
clock (D35). With the collection's retries, five waiting deals and a server
error that asks for two minutes could use all of it before the site build. The
pipeline now asks once per deal, as the review Function does (D29), and the
next full path asks again.

**A wait the reader can use.** `Retry-After` counts up to a week. A longer one
is a timestamp or a mistake, and the pause is then the minimum: honouring a
timestamp for a week would leave the site without prices, and no command lifts
a pause. Only seconds and the RFC 9110 date are read, the same on both sides. A
rate-limited check says from what
Lisbon time to try again, and a paused source until when, in the pipeline and
in the review Function (shared `failures` cases). The Function also refuses an
offer that does not say where it leaves from, as the recheck does. None of
the 42,314 cache rows lacks it. An answer that is not JSON reads as a provider
error on both sides.

**Known limits.** The pause lives in the pipeline's database. The review
Function and a local copy on the PC do not read it. The partner links client
stops at its first error and has no pause. A 403 pause of 30 minutes usually
skips one scheduled collection. A source that hangs costs an approval 30
seconds for each waiting deal.

## D114. Publish four itineraries on Miguel's instruction (2026-12-28)

(D113 is taken by work that is not on `master` yet.)

`alicante-em-2-dias`, `breslavia-em-2-dias`, `catania-em-2-dias` and
`memmingen-em-2-dias` reached `master` as drafts with #127. An independent reader, who
had not written them, compared 75 statements with the official pages: 69 confirmed, none
wrong, 6 not confirmed. Those 6 were removed or reworded, and the 20 statements of the
new wording were read again: 18 confirmed, and the last 2, in Breslávia, took the
wording and the source the reader proposed.

Shown these numbers, Miguel chose "Os 4 roteiros". They have `reviewed: true` and
`last_checked: 2026-12-28`. The tips `escala-com-bilhetes-separados` and
`terminal-2-lisboa` stay drafts: 11 of their 12 statements rest on pages of ANA and the
Lisbon metro that refused the automated read. The instruction covers these four only.

## D115. Faster builds, tests and checks (2026-12-28)

Miguel asked for builds and tests ten times faster, less dead code, and a record of what was
learned. Each part was profiled first. The old and the new output were then compared.

| What | Before | After | Where |
|---|---|---|---|
| Python suite | 171 s | 19–31 s | PC |
| One web unit test file | 40 s | 1.9 s | PC |
| Web suite, a source changed | 67 s | 19–24 s | PC |
| Web suite, no source changed | 67 s | 8 s | PC |
| Fixture build | 17 s | 9 s | PC |
| `web.yml`, tests and Lighthouse | 8–10 min | 2–3 min | GitHub |
| `tests.yml` | 2.5–3 min | 1 min | GitHub |
| `site build` in a full path | 171 s | 50 s | production |
| Full path, the whole run (the `Run ok` line) | 363 s | 241 s | production |

The PC runs other heavy programs, and one of these runs of the Python suite took 46 s. In
production, the first full path converted every image once more (`site build` 83 s). The second
took 50 s, and 33 s of them were the downloads of 1,100 small images, 16 at a time. A runner
waits about half a second for each. So there are now 32 at a time: on the PC, 384 of these
files took 3.0–4.2 s with 16 threads, 1.8 s with 32 and 1.5–1.9 s with 64. Not 64: boto3's client
shares about 100 retries between its threads. In a test with a bucket that failed for two
seconds, 64 threads used them up and lost 52 of 63 jobs, and 32 lost none. `site build`
prints the seconds of each stage.

**Where the time was.**
- Python tests: half was SQLite's disk flush on each commit. The rest was one process, a new
  TLS context per HTTP client, `config.yaml` parsed in pure Python for each test, and real
  sleeps in two tests.
- Web tests: every run built two sites, also for a file that reads none. Each test parsed its
  pages again, and the price checker walked each page once per price.
- Fixture build: 10.4 of 11.8 s went to 360 stand-in images. There are only seven sizes.
- `web` check: Lighthouse took 7 of 9 minutes, three visits per page. In 234 reports the
  scores of a page never moved by more than 0.04, and the lowest was 0.95 for a limit of 0.90.
- Site build in production: 171 s of a 6 min run. Most of it converted the same 189 slides and
  156 photos again (60 s of CPU on the PC, more on a runner). The price history was also read twice, 21 s and 23 s.

**What changed.**
- `tests/conftest.py`: no disk flush, one TLS context, one parsed config, up to 8 processes.
  `yamlio.load` reads YAML with libyaml, in production too.
- `web/vitest.config.ts`: the projects `unit`, `site` and `browser`. `web/test/build-site.ts`
  builds three sites side by side and `web/test/site-cache.ts` keeps them under a hash of
  every file they read. The hash is taken again after the build: an edit in between would
  store a site under the wrong name, and a later run would call a broken page good.
- `web.yml`: the tests and Lighthouse are two jobs, and Lighthouse has four machines. One visit
  decides at 0.94, which is the limit plus the noise. Under it, `web/scripts/lhci.mjs` visits
  that page three times more, and the median must reach 0.90. The first two runs showed why. On a
  machine that just started, the home page got 0.82 and the explorer 0.89, with 695 and 412 ms
  of blocked time. Three visits a minute later gave the explorer 0.99 and 1, with 0 ms.
- `pipeline.promo_images` and `pipeline.photo_sizes` keep the conversions in the bucket
  (`promos-web/`, `photos-web/`). The name is a hash of the slides' MD5s and of the encoder's
  settings, so slides rendered again (D66) are converted again. The MD5s come from the
  bucket's listing, without a download. A bucket that refuses one leaves a line in the log:
  the site goes out, and the next run makes that image again.
- `site_data.RoutePrices`: the export of a full path uses the prices its decision just read.
  It reads them again if a run stored any since, on a new Lisbon day, or after 15 minutes.

**Removed.** The M2 visual directions (D20 chose one, D79 replaced it): package, command and
tests. The reader of the `data/*.json` state files from before D25: CI never had them, and the
database has held that state since. Functions that nothing or only a test used:
`guide_folder`, `deal_whatsapp_text`, `fetch_round_trips`, `read_archive`, `known_at`,
`slice_named`, `instagram_url`, `destination_article`, `record_review`,
`set_deal_promotion`, `site_data_digest`. The CSS class `field-big`. Git history has them all.
A search for near-copies among the 1,300 Python tests found six pairs, and each pair checks
two different rules. So only the tests of removed code went.

**Kept on purpose.** `scripts/register-task.ps1`: the README names it as the emergency path.
The migrations from v5: an old backup still needs them.

**Tried and dropped.** A faster reader of price rows: SQLite itself is half of the time, and
five variants gained nothing. Python's garbage collector off: 2 %. A cache of
`node_modules` in CI: `npm ci` takes 4 s there.

**Learned.**
- Profile before you change. The slow part of the Astro build was stand-in images, not Astro. The
  slow part of the site build was image conversion, not `npm ci`.
- A cache key must name everything the result is made from, the settings too. Then nothing
  has to delete an entry to stay right.
- Two Astro builds need two cache folders, and the second must start after the first writes
  its content.
- Parallel tests on Linux are not the same as here. `readline` in the main process gives the
  workers `COLUMNS=80`, and three tests of the CLI's text failed only on the runner. Chromium was
  installed by the first test that needed it, and without its cache another test looked for it
  too soon. Now a step of `tests.yml` installs it before the tests.
- `AGENTS.md` has the rest of the traps, for the next session.

**Known limits.** `output/` in the bucket is never pruned: about 2 MB for each rendered deal,
and `promos-web/` adds about 1 MB. The first full path after this change converts
everything once more. The collection (about 60 s, the API's rate limit) and the upload of the
365 MB database (17 s) stay as they were.
