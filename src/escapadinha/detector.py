"""Deal detection. Pure functions: no I/O, no clock, so every rule is unit-testable.

Prices are measured against the route's *typical lowest price* for the same departure
month: the median of daily lows (for each day, the cheapest price travellers found for
that route and month). Each run yields two tiers (D24):

- **low prices**: fresh offers at least `low_threshold` below the typical low. Shown on
  the route pages automatically, never reviewed, so they need a mature baseline
  (`min_baseline_days` daily lows).
- **promotion candidates**: fresh offers at least `threshold` AND `min_saving_eur` below
  the typical low, one per route per run, deduplicated over `dedupe_days`. They become
  deals for human review, so they need a typical low mature for promotions
  (`min_baseline_days_promo` daily lows spanning `min_baseline_span_days`, D40). Until then
  only an explicit per-route `price_cap` can make a candidate.

Comparing against daily lows (not against all fares) matters: the cheapest dates of a
route are always far below the median of all fares, so that rule flags almost every
route on every run. Daily lows are keyed by the day a traveller found the price (from
the source cache), so a fresh install has about a week of baseline from its first run.
A day counts only if its offers have `min_dates_per_day` different departure dates: a
day with one searched date is three times as likely to be a high outlier (D40).

Days inside the freshness window (the last `max_offer_age_days`) are candidates, older
days form the baseline, so a candidate never pulls its own baseline down.

Each route has its own rules (direct only or a stop limit, nights range): offers outside
them count neither as candidates nor towards the baseline.

Three rules on top of the maturity gate (D44, measured by the backtest in `backtest.py`):

- **Confidence** in a typical low (`confidence`): `low` below the maturity gate, `high` with
  `confidence.high_days` daily lows whose coefficient of variation is at most
  `confidence.high_max_cv`, `medium` in between. Low prices need `low_confidence`; posts claim
  "−x %" only at medium or high confidence (`presentation.DealView.claimed_discount`).
- **New low** (`require_new_low`): a candidate must also be cheaper than every eligible offer in
  the baseline window, by `new_low_margin`. On a mature route a −30 % day is a one-in-ten day,
  not a promotion; a price nobody saw cheaper in 90 days is.
- **Lead time** (`baseline_min_lead_days`): the baseline takes only offers found at least that
  many days before departure. Fares found in the last week run about 14 % dearer than the month,
  so mixing them in inflates the typical low of the months about to depart.
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import TypeVar

from escapadinha import i18n_pt
from escapadinha.config import DetectorConfig
from escapadinha.models import Observation, RouteRules

Month = tuple[int, int]
T = TypeVar("T")

DIRECT = RouteRules()   # Europe default: nonstop both ways, 2-10 nights
EPS = 1e-9

# How much to trust a typical low (D44), weakest first. `low` is below the maturity gate (D40).
CONFIDENCE_LEVELS = ("low", "medium", "high")


@dataclass(frozen=True)
class Baseline:
    median: float | None      # median of daily lowest prices
    sample_size: int          # number of days with a low (days that count, D40)
    span_days: int            # first to last baseline day
    mean: float | None = None  # plain average of the same daily lows: context only (D27)
    lowest: Observation | None = None    # the cheapest daily low (shown to the reviewer, D40)
    highest: Observation | None = None   # the dearest daily low
    # D44: how spread the daily lows are, the floor a new low must beat, and how far ahead of
    # departure they were found.
    cv: float | None = None              # coefficient of variation of the daily lows (2+ days)
    min_low: Observation | None = None   # the cheapest eligible offer in the window, any day
    median_lead_days: int | None = None  # median lead time (found -> departure) of the daily lows


@dataclass(frozen=True)
class Decision:
    kind: str                    # deal | no_deal | insufficient_history
    rule: str | None             # median | price_cap (only for deals)
    discount_pct: float | None   # vs. the typical low, only for the median rule
    reason: str
    new_low: bool | None = None  # cheaper than everything seen in the window (D44); None: no window


@dataclass(frozen=True)
class Flag:
    """A promotion candidate: becomes a deal in status `new`."""

    observation: Observation
    decision: Decision
    baseline: Baseline


@dataclass(frozen=True)
class LowPrice:
    """A fresh offer at least `low_threshold` below its month's typical low."""

    observation: Observation
    baseline: Baseline
    discount_pct: float          # 0.2 = 20 % below the typical low


@dataclass(frozen=True)
class Detection:
    low_prices: list[LowPrice]   # every low price, biggest discount first, one per trip dates
    candidates: list[Flag]       # promotion candidates, at most `max_deals`


def day_key(o: Observation) -> date:
    """The day a price was seen: found date from the source, else the day we fetched it."""
    return o.found_date or o.fetched_at.date()


def is_direct(o: Observation) -> bool:
    """Nonstop both ways. Unknown transfer counts are not assumed direct."""
    return o.transfers == 0 and o.return_transfers == 0


def eligible(observations: list[Observation], rules: RouteRules) -> list[Observation]:
    """Offers that may be deals or baseline: within the route's stop limit and nights range."""
    return [o for o in observations if rules.allows(o)]


def month_key(o: Observation) -> Month:
    return (o.departure_date.year, o.departure_date.month)


def fresh_since(cfg: DetectorConfig, now: datetime) -> date:
    """First day of the freshness window: newer prices are candidates, older ones baseline."""
    return now.date() - timedelta(days=cfg.max_offer_age_days)


def is_fresh(o: Observation, cfg: DetectorConfig, now: datetime) -> bool:
    # Departure dates are local calendar days. There is no reliable departure
    # instant on every source, so never suggest a same-day flight that may have left.
    return (o.departure_date > now.astimezone(i18n_pt.LISBON).date()
            and fresh_since(cfg, now) <= day_key(o) <= now.date())


def cheapest_fresh(offers: list[Observation], cfg: DetectorConfig, now: datetime,
                   rules: RouteRules) -> Observation | None:
    """A route's "Mais barato agora": the cheapest fresh offer within its rules (ties: the
    earlier departure, then the lower id)."""
    return min((o for o in eligible(offers, rules) if is_fresh(o, cfg, now)),
               key=lambda o: (o.price, o.departure_date, o.id), default=None)


def lead_days(o: Observation) -> int:
    """Days between the day a traveller found the price and the departure."""
    return (o.departure_date - day_key(o)).days


def _cv(prices: list[float]) -> float | None:
    """Coefficient of variation (sample standard deviation over the mean) of 2+ prices."""
    if len(prices) < 2:
        return None
    mean = statistics.fmean(prices)
    return statistics.stdev(prices) / mean if mean > 0 else None


def baseline(history: list[Observation], *, since: date, before: date,
             min_dates: int = 1, min_lead_days: int = 0) -> Baseline:
    """Median of daily lows over days in [since, before). A day counts only when its offers
    have at least `min_dates` different departure dates (D40). Offers found less than
    `min_lead_days` before departure are left out altogether (D44): last-week fares run dearer
    than the month and would inflate the typical low of a month about to depart."""
    by_day: dict[date, list[Observation]] = defaultdict(list)
    for o in history:
        if since <= day_key(o) < before and lead_days(o) >= min_lead_days:
            by_day[day_key(o)].append(o)
    lows = {day: min(offers, key=lambda o: (o.price, o.departure_date, o.id or 0))
            for day, offers in sorted(by_day.items())
            if len({o.departure_date for o in offers}) >= min_dates}
    if not lows:
        return Baseline(median=None, sample_size=0, span_days=0)
    prices = [o.price for o in lows.values()]
    every_offer = (o for offers in by_day.values() for o in offers)
    return Baseline(median=statistics.median(prices), sample_size=len(lows),
                    span_days=(max(lows) - min(lows)).days, mean=statistics.fmean(prices),
                    lowest=min(lows.values(), key=lambda o: o.price),
                    highest=max(lows.values(), key=lambda o: o.price),
                    cv=_cv(prices),
                    min_low=min(every_offer, key=lambda o: (o.price, o.departure_date, o.id or 0)),
                    median_lead_days=round(statistics.median(lead_days(o) for o in lows.values())))


def month_baselines(history: list[Observation], cfg: DetectorConfig, now: datetime,
                    rules: RouteRules = DIRECT) -> dict[Month, Baseline]:
    by_month: dict[Month, list[Observation]] = defaultdict(list)
    for o in eligible(history, rules):
        by_month[month_key(o)].append(o)
    since = now.date() - timedelta(days=cfg.lookback_days)
    before = fresh_since(cfg, now)
    return {m: baseline(obs, since=since, before=before, min_dates=cfg.min_dates_per_day,
                        min_lead_days=cfg.baseline_min_lead_days)
            for m, obs in by_month.items()}


def is_mature(base: Baseline, cfg: DetectorConfig) -> bool:
    """Enough daily lows to trust the typical low: low prices and the site's typical lows."""
    return base.median is not None and base.sample_size >= cfg.min_baseline_days


def is_mature_for_promotions(base: Baseline, cfg: DetectorConfig) -> bool:
    """Enough daily lows, spread over enough days, to propose a promotion (D40)."""
    return (base.median is not None and base.sample_size >= cfg.min_baseline_days_promo
            and base.span_days >= cfg.min_baseline_span_days)


def confidence(base: Baseline, cfg: DetectorConfig) -> str:
    """How much to trust the typical low (D44): `low` below the maturity gate (D40), `high`
    with at least `confidence.high_days` daily lows spread by at most `confidence.high_max_cv`
    (coefficient of variation), `medium` in between. One of `CONFIDENCE_LEVELS`."""
    if not is_mature(base, cfg):
        return "low"
    c = cfg.confidence
    if base.sample_size >= c.high_days and base.cv is not None and base.cv <= c.high_max_cv:
        return "high"
    return "medium"


def at_least(level: str, required: str) -> bool:
    """`level` is `required` or stronger (both from `CONFIDENCE_LEVELS`)."""
    return CONFIDENCE_LEVELS.index(level) >= CONFIDENCE_LEVELS.index(required)


def new_low_floor(base: Baseline, cfg: DetectorConfig) -> float | None:
    """The price a new low must not exceed: the cheapest eligible offer of the baseline window
    minus `new_low_margin` (D44). None without a window."""
    if base.min_low is None:
        return None
    return base.min_low.price * (1 - cfg.new_low_margin)


def is_new_low(candidate: Observation, base: Baseline, cfg: DetectorConfig) -> bool | None:
    """Cheaper than everything seen for the route-month in the window, by the margin; None
    when there is nothing to compare with."""
    floor = new_low_floor(base, cfg)
    return None if floor is None else candidate.price <= floor + EPS


def evaluate(candidate: Observation, base: Baseline, cfg: DetectorConfig,
             price_cap: float | None) -> Decision:
    """Promotion candidate or not: `threshold` and `min_saving_eur` below a typical low that
    is mature for promotions and, with `require_new_low`, a new low (D44)."""
    new_low = is_new_low(candidate, base, cfg)
    if not is_mature_for_promotions(base, cfg):
        why = (f"baseline {base.sample_size}/{cfg.min_baseline_days_promo} days, "
               f"span {base.span_days}/{cfg.min_baseline_span_days} days")
        if price_cap is not None and candidate.price <= price_cap:
            return Decision("deal", "price_cap", None, f"{why}; price <= cap {price_cap:g}",
                            new_low)
        return Decision("insufficient_history", None, None, why, new_low)

    limit = base.median * (1 - cfg.threshold)
    saving = base.median - candidate.price
    discount = 1 - candidate.price / base.median
    if candidate.price > limit + EPS:
        return Decision("no_deal", None, None,
                        f"{candidate.price:g} vs limit {limit:.2f} (typical low {base.median:g})",
                        new_low)
    if saving < cfg.min_saving_eur - EPS:
        return Decision("no_deal", None, None,
                        f"{candidate.price:g} is {discount:.0%} below typical low {base.median:g} "
                        f"but saves only {saving:.2f} (< {cfg.min_saving_eur:g})", new_low)
    if cfg.require_new_low and new_low is False:      # None: nothing seen to compare with
        return Decision("no_deal", None, None,
                        f"{candidate.price:g} is {discount:.0%} below typical low {base.median:g} "
                        f"but not a new low: {base.min_low.price:g} was seen (needs <= "
                        f"{new_low_floor(base, cfg):.2f})", new_low)
    return Decision("deal", "median", discount,
                    f"{candidate.price:g} is {discount:.0%} below typical low {base.median:g}",
                    new_low)


def low_discount(o: Observation, base: Baseline, cfg: DetectorConfig) -> float | None:
    """Discount vs the typical low when `o` is a low price (a typical low of at least
    `low_confidence`, D44), else None."""
    if (not at_least(confidence(base, cfg), cfg.low_confidence)
            or o.price > base.median * (1 - cfg.low_threshold) + EPS):
        return None
    return 1 - o.price / base.median


@dataclass(frozen=True)
class MissingFares:
    """A cache may return just one fare per date pair. A different carrier or
    arrival can replace an unavailable fare, but never confirm that fare."""

    missing_at: Mapping[int, datetime]
    finished_at: Mapping[int, datetime]

    def replaced(self, old: Observation, candidate: Observation) -> bool:
        absent = self.missing_at.get(old.id)
        confirmed = self.finished_at.get(candidate.last_run_id or candidate.run_id)
        # A fetch can start before the very recheck that closed the first deal.
        # Compare completed runs, not the timestamp of the individual request.
        if not absent or not confirmed or confirmed < absent:
            return False
        if (old.source != candidate.source or old.route_key != candidate.route_key
                or old.currency.upper() != candidate.currency.upper()
                or old.origin_airport != candidate.origin_airport):
            return False
        return any(a and b and a != b for a, b in (
            (old.airline, candidate.airline), (old.destination_airport, candidate.destination_airport)))


def _after_timeout(candidate: Observation, previous: Observation, deadline: datetime) -> bool:
    if (candidate.last_seen_at or candidate.fetched_at) <= deadline:
        return False
    if candidate.same_product(previous):
        return True
    # Cache enrichment follows detection. This exception only admits a new
    # candidate for review. It never restores baggage data, a post or an approval.
    return (candidate.source == "travelpayouts" and candidate.with_baggage is None
            and candidate.baggage_code is None and candidate.same_flights(previous))


def _already_flagged(candidate: Observation, recent: list[Observation],
                     cfg: DetectorConfig | None = None,
                     deadlines: Mapping[int, datetime] | None = None,
                     missing: MissingFares | None = None) -> bool:
    """Same trip already flagged (its deal open or expired, D53) unless the candidate is at least
    `reflag_margin_pct` and `reflag_margin_eur` cheaper than every earlier deal of the trip: a
    fare that bounces by a euro or two is one promotion, not a new deal every bounce.
    After a timeout, the same product at the same or a better price may be considered
    anew on a later answer. A different airline or arrival can replace a missing
    cache fare. Neither exception applies to a rejection, a post or a price rise."""
    pct = cfg.reflag_margin_pct if cfg else 0.0
    eur = cfg.reflag_margin_eur if cfg else 0.0
    for r in recent:
        if (r.departure_date, r.return_date) != (candidate.departure_date, candidate.return_date):
            continue
        if candidate.price <= r.price + EPS:
            if deadlines and r.id in deadlines and _after_timeout(candidate, r, deadlines[r.id]):
                continue
            if missing and missing.replaced(r, candidate):
                continue
        if (candidate.price >= r.price - EPS
                or candidate.price > min(r.price * (1 - pct), r.price - eur) + EPS):
            return True
    return False


def _one_per_trip(items: list[T], obs: Callable[[T], Observation]) -> list[T]:
    """Keep the first item per (departure, return) dates; `items` are sorted best first."""
    chosen, seen = [], set()
    for item in items:
        trip = (obs(item).departure_date, obs(item).return_date)
        if trip not in seen:
            seen.add(trip)
            chosen.append(item)
    return chosen


def low_prices(offers: list[Observation], history: list[Observation], cfg: DetectorConfig,
               now: datetime, rules: RouteRules = DIRECT,
               baselines: dict[Month, Baseline] | None = None) -> list[LowPrice]:
    """One route's low prices among `offers`: fresh, within the rules, at least
    `low_threshold` below a typical low of at least `low_confidence` (D44). Biggest discount
    first, one per trip dates (the cheapest). Offers that already are deals still count: a low
    price is not a post. There is no price-cap path: without a mature baseline there is nothing
    to be low against.
    """
    baselines = month_baselines(history, cfg, now, rules) if baselines is None else baselines
    empty = Baseline(None, 0, 0)
    lows = []
    for o in eligible(offers, rules):
        if not is_fresh(o, cfg, now):
            continue
        base = baselines.get(month_key(o), empty)
        discount = low_discount(o, base, cfg)
        if discount is not None:
            lows.append(LowPrice(o, base, discount))
    lows.sort(key=lambda lp: (-lp.discount_pct, lp.observation.price,
                              lp.observation.departure_date, lp.observation.id or 0))
    return _one_per_trip(lows, lambda lp: lp.observation)


def detect_route(candidates: list[Observation], history: list[Observation],
                 recently_flagged: list[Observation], cfg: DetectorConfig,
                 price_cap: float | None, now: datetime, max_deals: int,
                 rules: RouteRules = DIRECT,
                 baselines: dict[Month, Baseline] | None = None, *,
                 deadlines: Mapping[int, datetime] | None = None,
                 missing: MissingFares | None = None) -> list[Flag]:
    """Promotion candidates among one route's offers, biggest discount first, at most
    `max_deals`.

    `history` may include the candidates' own run: only days before the freshness
    window count towards the baseline.
    """
    baselines = month_baselines(history, cfg, now, rules) if baselines is None else baselines
    dedupe_start = now - timedelta(days=cfg.dedupe_days)
    recent = [r for r in recently_flagged if r.fetched_at >= dedupe_start]
    empty = Baseline(None, 0, 0)

    flags = []
    for candidate in eligible(candidates, rules):
        if not is_fresh(candidate, cfg, now) or _already_flagged(candidate, recent, cfg, deadlines, missing):
            continue
        base = baselines.get(month_key(candidate), empty)
        decision = evaluate(candidate, base, cfg, price_cap)
        if decision.kind == "deal":
            flags.append(Flag(candidate, decision, base))

    # Median-rule deals by discount, then cap deals by price; one deal per trip dates.
    flags.sort(key=lambda f: (f.decision.rule != "median", -(f.decision.discount_pct or 0),
                              f.observation.price))
    return _one_per_trip(flags, lambda f: f.observation)[:max_deals]


def detect(offers: list[Observation], history: list[Observation],
           recently_flagged: list[Observation], cfg: DetectorConfig, price_cap: float | None,
           now: datetime, max_deals: int, rules: RouteRules = DIRECT,
           taken: Collection[int] = (), *,
           baselines: dict[Month, Baseline] | None = None,
           deadlines: Mapping[int, datetime] | None = None,
           missing: MissingFares | None = None) -> Detection:
    """Both tiers for one route's offers in a run.

    `taken`: ids of observations that already are deals (any status). They can still be
    low prices but never become a second deal.
    """
    baselines = month_baselines(history, cfg, now, rules) if baselines is None else baselines
    lows = low_prices(offers, history, cfg, now, rules, baselines)
    open_offers = [o for o in offers if o.id is None or o.id not in taken]
    candidates = detect_route(open_offers, history, recently_flagged, cfg, price_cap, now,
                              max_deals, rules, baselines, deadlines=deadlines, missing=missing)
    return Detection(lows, candidates)
