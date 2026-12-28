"""`escapadinha` command line. Every step can run on its own; `run` chains them."""

from __future__ import annotations

import json
import os
import sqlite3
import time
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Annotated

import httpx
import typer
from rich.console import Console
from rich.markup import escape
from rich.table import Table

from escapadinha import i18n_pt as pt
from escapadinha import backtest, detector, outcomes, pipeline, posting, review_events, routes, run_path
from escapadinha.affiliate import AffiliateError
from escapadinha.collector.travelpayouts import TravelpayoutsError
from escapadinha.photos import PhotoSourceError
from escapadinha.review import CONFIDENCE_PT, DECISION_PT, STATUS_PT, ReviewError
from escapadinha.website import node
from escapadinha.website.node import BuildError
from escapadinha.website.deploy import DeployError
from escapadinha.config import ConfigError, Context
from escapadinha.storage import db, sync
from escapadinha.storage.objects import LockHeld
from escapadinha.storage.s3 import STORE_ERRORS

app =typer.Typer(help="Travel deals from Portugal: collect → detect → render → post (Instagram "
                       "via the Graph API, Telegram via the Bot API, once their secrets are set).",
                  no_args_is_help=True, pretty_exceptions_enable=False)
photos_app = typer.Typer(help="Destination photo cache (Pixabay).", no_args_is_help=True)
render_app = typer.Typer(help="Render Instagram slides + captions into ./output/<date>/.",
                         no_args_is_help=True)
site_app = typer.Typer(help="Public website (the Astro package in web/): build, preview, deploy "
                            "(Cloudflare Pages), crawl.",
                       no_args_is_help=True)
deal_app = typer.Typer(help="Approval queue actions (same rules as the review page).",
                       no_args_is_help=True)
routes_app = typer.Typer(help="Watched routes (stored in the database).", no_args_is_help=True)
app.add_typer(photos_app, name="photos")
app.add_typer(routes_app, name="routes")
app.add_typer(render_app, name="render")
app.add_typer(deal_app, name="deal")
app.add_typer(site_app, name="site")
design_app = typer.Typer(help="Design exploration pages built from real data (M2).",
                         no_args_is_help=True)
app.add_typer(design_app, name="design")
store_app = typer.Typer(help="Database sync with the R2 bucket (pull, push, status, check).",
                        no_args_is_help=True)
app.add_typer(store_app, name="store")
probe_app = typer.Typer(help="The browser probe on this PC (D48, D49): Google Flights and Kayak for the trips the "
                        "pipeline lists, written to the object store as a comparison source.",
                        no_args_is_help=True)
app.add_typer(probe_app, name="probe")
export_app = typer.Typer(help="Website data contract v1 (contract/site/v1): JSON for the Astro site.",
                         no_args_is_help=True)
app.add_typer(export_app, name="export")
queue_app = typer.Typer(help="Posting queue (D32): Instagram slots and Telegram posts after approval.",
                        no_args_is_help=True)
app.add_typer(queue_app, name="queue")
instagram_app = typer.Typer(help="Instagram publisher (D36): the refreshed token.",
                            no_args_is_help=True)
app.add_typer(instagram_app, name="instagram")

console = Console()


def _ctx():
    ctx = Context()
    return ctx, pipeline.open_db(ctx)


@app.command("init-db")
def init_db() -> None:
    """Create (or migrate) the SQLite database."""
    ctx, conn = _ctx()
    console.print(f"Database ready at [bold]{ctx.db_path}[/] (schema v{db.SCHEMA_VERSION})")


@app.command()
def collect() -> None:
    """Fetch round-trip prices for every active route and store them."""
    if _collect().status == "failed":
        raise typer.Exit(1)


def _collect():
    """Collect and report; a request that fails is listed and the others go on (D25)."""
    ctx, conn = _ctx()
    summary = pipeline.run_collect(ctx, conn)
    console.print(f"Run #{summary.run_id}: [bold]{summary.status}[/] · {summary.plan.describe()} · "
                  f"{summary.n_requests} requests · {summary.n_observations} offers "
                  f"({summary.n_new} new, {summary.n_repeated} seen before) · "
                  f"archive {summary.archive_key or '[red]missing[/]'}")
    if summary.reactivated:
        console.print(f"  Reactivated from domestic fares: {', '.join(summary.reactivated)}")
    for err in summary.errors:
        console.print(f"  [red]✗[/] {err}")
    dormant = pipeline.run_dormancy(ctx, conn, summary)
    if dormant:
        days = ctx.config.routes.dormant_after_days
        console.print(f"{len(dormant)} rotas adormecidas (sem preços há {days} dias): "
                      + ", ".join(r.key for r in dormant))
    return summary


@app.command()
def detect(run_id: Annotated[int | None, typer.Option(help="Run to evaluate (default: latest)")] = None) -> None:
    """Two tiers per route: low prices (counted; route pages list them) and promotion
    candidates (become deals for review)."""
    ctx, conn = _ctx()
    run_id, results = pipeline.run_detect(ctx, conn, run_id)
    if run_id is None:
        console.print("No completed collection run yet. Run [bold]escapadinha collect[/] first.")
        raise typer.Exit(1)
    table = Table(title=f"Detection for run #{run_id}")
    for col in ("Route", "Fresh", "Best offer", "Typical low", "Baseline", "Result", "Lows", "Deals"):
        table.add_column(col, no_wrap=True)
    for r in results:
        table.add_row(*_detection_row(ctx, r))
    console.print(table)
    console.print(f"{sum(r.low_prices for r in results)} low prices, "
                  f"{sum(len(r.deal_ids) for r in results)} new promotion candidates.")
    # The queue against today's typical lows (D40): a deal that would not be detected now expires.
    _print_expired(pipeline.run_reevaluate(ctx, conn), "[red]✗ expirado[/]")
    # The probe against the cache (D65): after the recheck and the probe's import, before the
    # full path's automatic approval, so a contradicted new deal never reaches the site.
    _probe_expiry(ctx, conn)


def _probe_expiry(ctx: Context, conn: sqlite3.Connection) -> None:
    """The probe rule's expiries (D65), or its red "failed" line: it never fails the run."""
    summary = pipeline.probe_expiry_step(ctx, conn)
    if isinstance(summary, pipeline.StepFailed):
        console.print(f"[red]{escape(summary.line())}[/]")
        return
    _print_expired(summary.expired, "[red]✗ desmentida pela sonda[/]")


_DETECTION_LABELS = {"deals": "[green]deal[/]", "no_deal": "no deal",
                     "insufficient_history": "[yellow]warming up[/]", "no_data": "[dim]no data[/]",
                     "no_fresh": "[dim]no fresh[/]"}


def _detection_row(ctx: Context, r: pipeline.RouteDetection) -> tuple[str, ...]:
    """One route's line of `detect`'s table."""
    need = ctx.config.detector.min_baseline_days_promo     # promotions' maturity (D40)
    best = "–" if r.best is None else f"{r.best.price:g} € ({r.best.departure_date:%d/%m})"
    low = "–" if r.baseline is None or r.baseline.median is None else f"{r.baseline.median:g} €"
    days = ("–" if r.baseline is None
            else f"{r.baseline.sample_size}/{need} days, span {r.baseline.span_days}, "
                 f"{detector.confidence(r.baseline, ctx.config.detector)}")
    return (r.route, str(r.fresh), best, low, days, _DETECTION_LABELS.get(r.status, r.status),
            str(r.low_prices or "–"), ", ".join(map(str, r.deal_ids)) or "–")


def _print_expired(expired: list[tuple[pipeline.Deal, pipeline.Observation, str]], verdict: str) -> None:
    """Each deal a detect step expired, with `verdict` and the pt-PT reason."""
    for deal, obs, reason in expired:
        console.print(f"  deal {deal.id} {obs.route_key} {obs.departure_date:%d/%m}–"
                      f"{obs.return_date:%d/%m} @ {obs.price:g} €: {verdict} "
                      f"({escape(reason)})")


def _step(run: Callable[[Context, sqlite3.Connection], pipeline.StepSummary], *,
          command: bool = False) -> str:
    """One of the run's steps that never fail it (D63: the airlines, the probe's import and
    list, the enrichment, the special offers): its one report line, printed with its errors
    under it. A step that raised prints its "failed" line in red; as a command, it exits 1."""
    ctx, conn = _ctx()
    summary = run(ctx, conn)
    line = summary.line()
    failed = isinstance(summary, pipeline.StepFailed)
    console.print(f"[red]{escape(line)}[/]" if failed else line)
    for err in summary.errors:
        console.print(f"  [red]✗[/] {escape(err)}")
    if failed and command:
        raise typer.Exit(1)
    return line


# The run's steps that never fail it, by name (the run's order is `_pipeline_steps`; tests
# stub them one by one).

def _airlines() -> str:
    return _step(pipeline.run_airlines)


def _probe_import() -> str:
    return _step(pipeline.run_probe_import)


def _probe_wanted() -> str:
    return _step(pipeline.run_probe_wanted)


def _enrich() -> str:
    return _step(pipeline.run_enrich)


def _special_offers() -> str:
    return _step(pipeline.run_special_offers)


@app.command("airlines")
def airlines() -> None:
    """The airlines' own fare finders for the hot list (D47): Ryanair's cheapest round trips
    per departure day on the open promotions' months and the next pairs of the rotation."""
    _step(pipeline.run_airlines, command=True)


def _probe_profile(ctx: Context) -> Path:
    custom = ctx.config.probe.profile_dir
    return Path(custom).expanduser() if custom else Path.home() / ".pontonomada" / "probe-chrome"


class _ProbeSession:
    """`probe run`'s browser: one Chrome window (the probe's profile), the configured engines
    bound over it in config order (D49: Google Flights, then Kayak, on every trip)."""

    def __init__(self, profile: Path, *, headless: bool, engine_names: list[str]):
        from escapadinha import probe
        from escapadinha.probe.browser import ChromeSession
        from escapadinha.probe.engine import Bound
        from escapadinha.probe.google_flights import ChromeFlights
        from escapadinha.probe.kayak import ChromeKayak
        self.session = ChromeSession(profile, headless=headless)
        adapters = {"google_flights": ChromeFlights, "kayak": ChromeKayak}
        self.engines = [Bound(probe.ENGINES[name], adapters[name](self.session)) for name in engine_names]

    def close(self) -> None:
        self.session.close()


@probe_app.command("setup")
def probe_setup() -> None:
    """First run on this PC: open Chrome with the probe's own profile on Google Flights and on
    Kayak and decline each consent page (the most privacy-preserving answer), once. Then
    `probe run`."""
    from escapadinha.probe.browser import ChromeSession
    from escapadinha.probe.google_flights import ChromeFlights
    from escapadinha.probe.kayak import ChromeKayak
    ctx, _ = _ctx()
    profile = _probe_profile(ctx)
    console.print(f"Perfil do Chrome da sonda: {profile}")
    session = ChromeSession(profile, headless=False)
    try:
        for name in ctx.config.probe.engines:
            adapter = ChromeFlights(session) if name == "google_flights" else ChromeKayak(session)
            console.print(adapter.decline_consent())
    finally:
        session.close()


@probe_app.command("run")
def probe_run(limit: Annotated[int | None, typer.Option(help="Trips this run (default: probe.max_trips)")] = None) -> None:
    """One run: read probe/wanted.json, search each trip on every engine (Google Flights, then
    Kayak) in Chrome at a human pace, write one results file to the object store; a wall ends
    the run for that engine and pauses it."""
    from escapadinha.probe import runner
    ctx, _ = _ctx()
    cfg = ctx.config.probe
    profile = _probe_profile(ctx)
    summary = runner.run(
        ctx.object_store,
        lambda: _ProbeSession(profile, headless=cfg.headless, engine_names=list(cfg.engines)),
        now=db.utcnow(), limit=cfg.max_trips if limit is None else limit,
        pause=(cfg.pause_seconds_min, cfg.pause_seconds_max), paused_hours=cfg.paused_hours,
        enabled=cfg.enabled, engine_names=tuple(cfg.engines), clock=db.utcnow)
    console.print(summary.describe())
    if summary.status == "wall":
        raise typer.Exit(2)


@probe_app.command("status")
def probe_status() -> None:
    """The probe's state in the object store: last run, pause, results waiting for the pipeline."""
    from escapadinha.probe import results as probe_results, runner
    ctx, _ = _ctx()
    state = runner.read_state(ctx.object_store)
    if not state:
        console.print("Sem estado ainda: a sonda nunca correu.")
    for key in ("last_run_at", "last_trips", "last_searched", "last_results", "paused_until", "reason"):
        if key in state:
            console.print(f"{key}: {state[key]}")
    for name, entry in (state.get("engines") or {}).items():
        line = f"{name}: {entry.get('last_searched', 0)} searched, {entry.get('last_priced', 0)} priced"
        if entry.get("paused_until"):
            line += f", paused until {entry['paused_until']} ({entry.get('reason')})"
        console.print(line)
    waiting = ctx.object_store.list(probe_results.RESULTS_PREFIX)
    console.print(f"Ficheiros de resultados à espera do pipeline: {len(waiting)}")
    try:
        wanted = json.loads(ctx.object_store.get("probe/wanted.json").decode("utf-8"))
        console.print(f"Lista a pesquisar: {len(wanted.get('trips', []))} viagens (gerada a {wanted.get('generated_at')})")
    except KeyError:
        console.print("Lista a pesquisar: ainda não foi escrita pelo pipeline.")


@app.command("special-offers")
def special_offers() -> None:
    """Ask Aviasales' special-offers list about every open deal (D46): their own discount shows
    on the review pages as a second opinion, never as a price. The run does this after enrichment."""
    _step(pipeline.run_special_offers, command=True)


def _auto_approve() -> list[str]:
    """The run's automatic approvals (D46) and their report lines."""
    ctx, conn = _ctx()
    results = pipeline.run_auto_approve(ctx, conn)
    lines = []
    for r in results:
        if r.approved:
            console.print(f"  deal {r.deal_id} {r.route}: [green]✓ aprovado automaticamente[/] "
                          f"({escape(r.reason)})")
            lines.append(f"Auto-approved: deal {r.deal_id} {r.route} ({r.reason})")
        else:
            console.print(f"  deal {r.deal_id} {r.route}: [dim]fica para rever[/] ({escape(r.reason)})")
    if results and not any(r.approved for r in results):
        lines.append(f"Auto-approval: none of {len(results)} rendered candidates qualified")
    return lines


@app.command("auto-approve")
def auto_approve() -> None:
    """Approve for the website, by the rules in config `review.auto_approve` (D46), the rendered
    candidates that pass them and a live price check. The run does this after rendering."""
    ctx, _ = _ctx()
    if not ctx.config.review.auto_approve.enabled:
        console.print("Automatic approval is off (review.auto_approve.enabled).")
        raise typer.Exit(0)
    if not _auto_approve():
        console.print("No rendered candidates.")


@app.command()
def enrich(run_id: Annotated[int | None, typer.Option(help="Run to enrich (default: latest)")] = None) -> None:
    """Baggage, selling agency and exact found time for the run's low prices and promotion
    candidates, from the Aviasales GraphQL API (D43). Fields stay unknown without a match."""
    _step(lambda ctx, conn: pipeline.run_enrich(ctx, conn, run_id), command=True)


@app.command("recheck")
def recheck_cmd() -> None:
    """Re-verify open deals against the latest run; expire those whose price moved."""
    ctx, conn = _ctx()
    results = pipeline.run_recheck(ctx, conn)
    if not results:
        console.print("No open deals to recheck against a newer run.")
        return
    for deal, obs, r in results:
        mark = "[green]✓ válido[/]" if r.valid else "[red]✗ expirado[/]"
        console.print(f"  deal {deal.id} {obs.route_key} {obs.departure_date:%d/%m}–"
                      f"{obs.return_date:%d/%m} @ {obs.price:g} €: {mark} ({r.reason})")


@app.command()
def stats(route: Annotated[str, typer.Argument(help="e.g. LIS-LON")]) -> None:
    """Price history summary for one route."""
    ctx, conn = _ctx()
    r = pipeline.route_for(ctx, conn, route)
    row = db.route_stats(conn, r.origin, r.destination)
    if not row["n"]:
        console.print(f"No observations for {r.key} yet.")
        return
    console.print(f"{r.key}: {row['n']} distinct offers, seen {row['sightings']} times in total "
                  f"(most repeated: {row['max_seen']} runs), "
                  f"{row['min_price']:g}–{row['max_price']:g} €")
    det = ctx.config.detector
    console.print(f"Typical low per departure month (median of daily lows; a day counts with "
                  f"{det.min_dates_per_day}+ departure dates; low prices need "
                  f"{det.min_baseline_days} days, promotions {det.min_baseline_days_promo} "
                  f"spanning {det.min_baseline_span_days}):")
    for (year, month), base in sorted(pipeline.current_baselines(ctx, conn, r).items()):
        low = "–" if base.median is None else f"{base.median:g} €"
        spread = (f", daily lows {base.lowest.price:g}–{base.highest.price:g} €"
                  f"{'' if base.cv is None else f', CV {base.cv:.2f}'}, "
                  f"{detector.confidence(base, det)} confidence"
                  if base.lowest and base.highest else "")
        console.print(f"  {year}-{month:02d}: {low} from {base.sample_size} days "
                      f"(span {base.span_days}){spread}")


@app.command("outcomes")
def outcomes_report(
        days: Annotated[int, typer.Option(min=1, help="Deals detected in the last N days")] = 14,
        json_out: Annotated[Path | None, typer.Option("--json", help="Also write it as JSON")] = None,
        db_path: Annotated[Path | None, typer.Option(
            "--db", help="A database copy (default: the local database)")] = None) -> None:
    """How long promotions stayed bookable (D56): share gone within 2/6/24/48 h of detection and
    of approval, by source, confidence, approver, lead time, found age, route kind and date
    breadth. Read-only: the database is copied into memory (and upgraded there)."""
    ctx = Context()
    path = db_path or ctx.db_path
    if not path.is_file():
        console.print(f"[red]✗[/] {escape(str(path))}: not a database file (`store pull` first?)")
        raise typer.Exit(1)
    conn = backtest.open_copy(path)
    now = db.utcnow()
    since = now - timedelta(days=days)
    report = outcomes.report(pipeline.deal_outcomes(ctx, conn, since), since=since, now=now)
    console.print(outcomes.markdown(report), markup=False, highlight=False, soft_wrap=True)
    if json_out:
        json_out.write_text(json.dumps(outcomes.to_json(report), ensure_ascii=False, indent=2),
                            "utf-8")


@routes_app.command("list")
def routes_list() -> None:
    """Every route with its kind, effective rules, status and last observation (pt-PT)."""
    ctx, conn = _ctx()
    cfg = ctx.config.routes
    table = Table(title="Rotas")
    for col in ("Rota", "Destino", "Tipo", "Escalas", "Noites", "Estado", "Última observação"):
        table.add_column(col, no_wrap=True)
    all_routes = routes.all_routes(conn, cfg)
    for r in all_routes:
        status = pt.ROUTE_STATUS[r.status]
        if cfg.excluded(r.origin, r.destination):
            status += " (excluída)"
        seen = pt.lisbon_timestamp(r.last_observed_at) if r.last_observed_at else "nunca"
        table.add_row(f"{r.origin} → {r.destination}", r.city_pt, pt.ROUTE_KIND[r.kind],
                      pt.stops_rule(r.rules.direct_only, r.rules.max_transfers),
                      pt.nights_range(r.rules.min_nights, r.rules.max_nights), status, seen)
    console.print(table)
    counts = routes.per_origin(all_routes, cfg)
    by_origin = Table(title="Rotas por origem")
    for col in ("Origem", "Ativas", "Adormecidas", "Excluídas", "Total"):
        by_origin.add_column(col, no_wrap=True)
    for origin, c in counts.items():
        by_origin.add_row(f"{origin} ({ctx.config.origin_name(origin)})", str(c["active"]),
                          str(c["dormant"]), str(c["excluded"]), str(sum(c.values())))
    console.print(by_origin)
    active = len(routes.active_routes(conn, cfg))
    dormant = sum(c["dormant"] for c in counts.values())
    last = pipeline.last_discovery(conn)
    console.print(f"{len(all_routes)} rotas, {active} ativas, {dormant} adormecidas. "
                  f"Última descoberta: {pt.lisbon_timestamp(last) if last else 'nunca'}.")


@routes_app.command("discover")
def routes_discover(
    photos: Annotated[bool, typer.Option("--photos/--no-photos",
                                         help="Fetch Pixabay photos for destinations without one")] = True,
    dry_run: Annotated[bool, typer.Option("--dry-run", help="Show what would change, store nothing")] = False,
) -> None:
    """Discover direct routes from the configured origins (provider catalogues) and store them."""
    ctx, conn = _ctx()
    _print_discovery(ctx, pipeline.run_discover(ctx, conn, photos=photos, dry_run=dry_run), dry_run)


def _print_discovery(ctx, result: pipeline.Discovery, dry_run: bool = False) -> None:
    applied = result.applied
    origins = ctx.config.routes.origins
    found = {o: sum(1 for f in applied.found if f.origin == o) for o in origins}
    console.print(("[yellow]Simulação, nada foi guardado.[/] " if dry_run else "")
                  + "Rotas encontradas: " + " · ".join(f"{o} {n}" for o, n in found.items())
                  + f" (total {len(applied.found)})")
    for label, items in (("novas", applied.added), ("reativadas", applied.reactivated),
                         ("excluídas na config", applied.excluded)):
        if items:
            console.print(f"  {len(items)} {label}: "
                          + ", ".join(f"{f.key} {f.city_pt}" for f in items))
    for err in result.errors:
        console.print(f"  [yellow]![/] {err}")
    if result.demand is not None:
        d = result.demand
        top = ", ".join(f"{key} {pt.integer(round(pax))}" for key, pax in d.top)
        console.print(f"  Procura (Eurostat {pipeline.demand.DATASET}, dados até "
                      f"{d.period or 'nenhum mês'}): {d.with_figure} de {d.routes} rotas com "
                      f"passageiros por mês, {d.seasonal} sazonais; mais procuradas: {top or 'nenhuma'}")
    for key, outcome in result.photos:
        console.print(f"  foto {key}: {outcome}")
    if result.photos_missing:
        console.print(f"  [dim]{result.photos_missing} destinos com foto ainda por buscar "
                      f"(cada recolha busca até {ctx.config.photos.max_per_run}).[/]")


@photos_app.command("fetch")
def photos_fetch(
    dest: Annotated[str | None, typer.Option(help="Only this destination key, e.g. LON")] = None,
    force: Annotated[bool, typer.Option(help="Replace an already cached photo")] = False,
    pick: Annotated[int, typer.Option(help="Use the N-th search result (0 = first); "
                                             "a photo pinned in config wins")] = 0,
) -> None:
    """Download and cache one photo per destination with its photographer credit."""
    ctx, conn = _ctx()
    for key, result in pipeline.run_fetch_photos(ctx, conn, dest, force, pick):
        console.print(f"  {key}: {result}")


@render_app.command("deals")
def render_deals(
    status: Annotated[str, typer.Option(help="Render deals with this status")] = "new",
    deal_id: Annotated[int | None, typer.Option(help="Render one deal by id")] = None,
) -> None:
    """Render deal carousels (3 slides) + caption.txt + meta.json."""
    ctx, conn = _ctx()
    rendered = pipeline.run_render_deals(ctx, conn, status, deal_id)
    if not rendered:
        console.print(f"No deals with status '{status}'.")
    for folder, deal in rendered:
        if deal.affiliate_url:
            console.print(f"  [green]✓[/] {folder}  [dim]{deal.affiliate_url}[/]")
        else:
            console.print(f"  [yellow]![/] {folder}  [yellow]no affiliate link: "
                          f"{deal.affiliate_error}[/] (retried on next render)")


@render_app.command("guide")
def render_guide(slug: Annotated[str, typer.Argument(help="File name in content/guides/ without .yaml")]) -> None:
    """Render a 'guia rápido' carousel from hand-written YAML content."""
    ctx, conn = _ctx()
    out_dir, reviewed = pipeline.run_render_guide(ctx, conn, slug)
    console.print(f"  [green]✓[/] {out_dir}")
    if not reviewed:
        console.print("  [yellow]![/] Guide is not marked reviewed: check the facts, then set "
                      "`reviewed: true` in the YAML.")


@app.command()
def review(
    port: Annotated[int, typer.Option(help="Local port")] = 8765,
    open_browser: Annotated[bool, typer.Option("--open/--no-open", help="Open the page")] = True,
) -> None:
    """Open the local approval queue (http://127.0.0.1:PORT). Ctrl+C to stop."""
    import threading
    import webbrowser

    import uvicorn

    from escapadinha.web import create_app

    url = f"http://127.0.0.1:{port}"
    console.print(f"Fila de aprovação em [bold]{url}[/] (Ctrl+C para parar)")
    if open_browser:
        threading.Timer(1.0, webbrowser.open, args=[url]).start()
    uvicorn.run(create_app(Context()), host="127.0.0.1", port=port, log_level="warning")


def _print_check(deal, valid: bool, reason: str) -> None:
    if valid:
        mark = "[green]✓ preço confirmado[/]"
    elif deal.status == "expired":
        mark = "[red]✗ expirado[/]"
    else:                                   # R2: report only, the run's recheck expires it (D26)
        mark = "[red]✗ o preço mudou[/]"
    console.print(f"  deal {deal.id}: {mark} ({reason}) → status {deal.status}")
    if not valid and deal.status != "expired":
        console.print("  Não guardado: a próxima recolha expira o deal (`escapadinha run`).")


def _print_expiry(conn, deal) -> None:
    """When and why the deal expired (#77); a time the v19 backfill wrote is approximate."""
    if deal.expired_at is None:
        return
    notes = [outcomes.EXPIRY_KIND_PT[deal.expired_kind]] if deal.expired_kind else []
    if outcomes.approximate(deal.expired_at, db.expiries_backfilled_before(conn)):
        notes.append("hora aproximada")
    console.print(f"  expirou a {pt.lisbon_timestamp(deal.expired_at)}"
                  + (f" ({', '.join(notes)})" if notes else ""))


@deal_app.command("check")
def deal_check(deal_id: int) -> None:
    """Fetch this deal's prices now and recheck it (with R2 keys: report only, the next run's
    recheck expires a deal whose price moved). An expired deal is not fetched again: it says
    when and why it expired (#77)."""
    ctx, conn = _ctx()
    deal, _ = pipeline.find_deal(conn, deal_id)
    if deal.status == "expired":
        _print_check(deal, False, deal.expired_reason)
    else:
        deal, check = pipeline.live_check(ctx, conn, deal_id)
        _print_check(deal, check.valid, check.reason)
    _print_expiry(conn, deal)
    _print_baseline(deal)
    _print_posts(conn, deal_id)


def _print_baseline(deal) -> None:
    """The typical low the deal was judged against, how much it was trusted and whether the
    price was a new low (D44); older deals have neither."""
    if deal.baseline_median is None:
        return
    trust = (f", confiança {CONFIDENCE_PT[deal.confidence]}" if deal.confidence else "")
    new_low = {True: ", novo mínimo", False: ", não é novo mínimo", None: ""}[deal.new_low]
    console.print(f"  preço habitual {pt.eur(deal.baseline_median)} ({deal.sample_size} dias"
                  f"{trust}{new_low})")


def _print_decision(ctx, conn, decision: pipeline.ReviewResult) -> None:
    """What happened to the event just written, then every decision still pending (D26)."""
    o, deal = decision.outcome, decision.deal
    if o is None:
        console.print(f"  Decisão registada ({DECISION_PT[decision.event.type]}): aplicada na "
                      "próxima execução (`escapadinha run`).")
    elif o.applied:
        console.print(f"  deal {deal.id}: {STATUS_PT[deal.status]}")
    else:
        console.print(f"  [red]Decisão recusada:[/] {o.reason}")
    waiting = pipeline.pending_decisions(ctx, conn)
    if not waiting:
        console.print("Nenhuma decisão pendente.")
        return
    pending = pt.count(len(waiting), "decisão pendente", "decisões pendentes")
    console.print(f"{pending}: " + "; ".join(
        f"deal {e.deal_id}: {DECISION_PT[e.type]} ({e.actor}, {pt.lisbon_timestamp(e.created_at)})"
        for e in waiting))


@deal_app.command("approve")
def deal_approve(deal_id: int, note: Annotated[str | None, typer.Option()] = None) -> None:
    """Live price check, then an approval event (refused, writing nothing, if the price moved)."""
    ctx, conn = _ctx()
    decision = pipeline.approve(ctx, conn, deal_id, note, actor=review_events.local_actor("cli"))
    console.print(f"  deal {deal_id}: [green]✓ preço confirmado[/] ({decision.check.reason})")
    _print_decision(ctx, conn, decision)


@deal_app.command("reject")
def deal_reject(deal_id: int, note: Annotated[str | None, typer.Option()] = None) -> None:
    """Reject a deal (final): writes a reject event."""
    ctx, conn = _ctx()
    _print_decision(ctx, conn, pipeline.reject(ctx, conn, deal_id, note,
                                               actor=review_events.local_actor("cli")))


@deal_app.command("published")
def deal_published(deal_id: int, url: Annotated[str | None, typer.Option(help="Post URL")] = None) -> None:
    """Mark an approved deal as published: writes a published event."""
    ctx, conn = _ctx()
    _print_decision(ctx, conn, pipeline.mark_published(ctx, conn, deal_id, url,
                                                       actor=review_events.local_actor("cli")))


@site_app.command("build")
def site_build() -> None:
    """Build the website (web/dist) from the exported data: npm ci when needed, astro build,
    promotion images, _redirects and _headers. Run `export site-data` first."""
    _site_build(until=None)


def _site_build(until: float | None):
    """`site build` within the deadline `until` (the full path's, D35; None: a budget of its own).
    Returns the `astro.BuildSummary`."""
    from escapadinha.website import astro

    ctx, conn = _ctx()
    summary = astro.build(ctx, conn, until=until)
    pages = ", ".join(f"{n} {kind}" for kind, n in sorted(summary.pages.items()))
    console.print(f"Site built in [bold]{node.dist_dir(ctx)}[/] in {summary.seconds} s"
                  + (" (npm ci ran)" if summary.installed else "") + f": {pages}; "
                  f"{summary.images} promotion images, {summary.photos} destination photos, "
                  f"{summary.redirects} redirects, "
                  f"{summary.size_bytes / 1_000_000:.1f} MB")
    console.print("  " + ", ".join(f"{stage} {s} s" for stage, s in summary.stages.items()))
    for skipped in summary.skipped_redirects:
        console.print(f"  [yellow]![/] redirect left out: {escape(skipped)}")
    for warning in summary.warnings:
        console.print(f"  [yellow]![/] {escape(warning)}")
    for path in summary.missing_images:
        console.print(f"  [yellow]![/] image missing (slides or photo not made or stored): {path}")
    site = ctx.config.site
    if not site.on_final_domain:
        console.print(f"  [dim]Served at {site.base_url}; final domain {site.domain} not "
                      f"connected yet (docs/runbooks/brand-switch.md)[/]")
    return summary


@export_app.command("site-data")
def export_site_data(
    out: Annotated[Path | None, typer.Option(help="Directory (default: site.data_dir)")] = None,
    new_links: Annotated[bool, typer.Option(help="Create missing partner links (API)")] = True,
) -> None:
    """Write the website's JSON data (origins, routes, promotions, low prices per origin, ...)."""
    _export_site_data(out, new_links)


def _export_site_data(out: Path | None, new_links: bool, prices=None):
    """`export site-data`; returns the `site_data.Export` written (the full path records it).
    `prices`: the `site_data.RoutePrices` the path decision read."""
    from escapadinha import site_data

    ctx, conn = _ctx()
    out = out or site_data.default_dir(ctx)
    export = site_data.export_site_data(ctx, conn, out, new_links=new_links, prices=prices)
    counts = export.counts
    console.print(f"Site data written to [bold]{out}[/]: {counts['routes']} routes, "
                  f"{counts['origins']} origins, {counts['destinations']} destinations, "
                  f"{counts['promotions_live']} live + {counts['promotions_expired']} expired "
                  f"promotions, {counts['low_prices']} low prices, "
                  f"{len(export.files['affiliates.json']['links'])} affiliate block links")
    return export


@export_app.command("fixtures")
def export_fixtures(
    db_file: Annotated[Path | None, typer.Option("--db", help="Database to read (read-only)")] = None,
    out: Annotated[Path | None, typer.Option(help="Default: contract/site/v1/fixtures")] = None,
) -> None:
    """Regenerate the committed fixtures: a few routes of the real data, anonymous, no API calls."""
    from escapadinha import site_data

    ctx = Context()
    out = out or site_data.fixtures_dir(ctx)
    counts = site_data.generate_fixtures(ctx, db_file or ctx.db_path, out).counts
    console.print(f"Fixtures written to [bold]{out}[/]: {counts['routes']} routes, "
                  f"{counts['origins']} origins, {counts['promotions_live']} live + "
                  f"{counts['promotions_expired']} expired promotions, "
                  f"{counts['low_prices']} low prices")


@site_app.command("preview")
def site_preview(port: Annotated[int, typer.Option()] = 8766) -> None:
    """Serve the built site (web/dist) locally (http://127.0.0.1:PORT); _redirects not applied."""
    import functools
    import http.server

    ctx = Context()
    handler = functools.partial(http.server.SimpleHTTPRequestHandler,
                                directory=str(node.dist_dir(ctx)))
    console.print(f"Site preview at [bold]http://127.0.0.1:{port}[/] (Ctrl+C to stop)")
    http.server.ThreadingHTTPServer(("127.0.0.1", port), handler).serve_forever()


@site_app.command("crawl")
def site_crawl(
    sitemap: Annotated[str, typer.Option(help="Old sitemap: URL or file "
                                              "(e.g. docs/cutover/jinja-sitemap-2026-10-14.xml)")],
    base: Annotated[str | None, typer.Option(help="Crawl this host instead of the sitemap's "
                                                  "(e.g. a preview deployment)")] = None,
    dist: Annotated[Path | None, typer.Option(help="Check a local build (its _redirects) "
                                                   "instead of the live site")] = None,
    pause: Annotated[float, typer.Option(help="Seconds between live requests")] = 0.2,
) -> None:
    """Every URL of a sitemap must answer 200, or 301 to a page that answers 200 (D35). Exits 1
    and lists the others."""
    from escapadinha.website import crawl

    with httpx.Client(timeout=30, headers={"User-Agent": "escapadinha-crawl"}) as client:
        urls = crawl.sitemap_urls(sitemap, client)
        results = (crawl.check_build(urls, dist) if dist
                   else crawl.check_live(urls, client, base=base, pause=pause))
    bad = [r for r in results if not r.ok]
    redirected = sum(r.ok and r.status == 301 for r in results)
    console.print(f"{len(results)} URLs: {len(results) - len(bad)} ok "
                  f"({redirected} by a 301), {len(bad)} broken")
    for r in bad:
        console.print(f"  [red]✗[/] {escape(r.path)} {r.status} {escape(r.detail)}")
    if bad:
        raise typer.Exit(1)


@site_app.command("setup")
def site_setup() -> None:
    """One-time: create the Cloudflare Pages project."""
    from escapadinha.website.deploy import create_project

    console.print(create_project(Context()))


@site_app.command("deploy")
def site_deploy(force: Annotated[bool, typer.Option(help="Deploy even if unchanged")] = False) -> None:
    """Upload web/dist and the review Function to Cloudflare Pages if they changed since the
    last deploy (a fixture build is refused)."""
    _site_deploy(force=force, until=None)


def _site_deploy(force: bool, until: float | None) -> None:
    from escapadinha.website.deploy import deploy

    ctx, conn = _ctx()
    deployed, message = deploy(ctx, conn, force=force, until=until)
    console.print(("[green]Deployed:[/] " if deployed else "") + message)


@design_app.command("directions")
def design_directions(
    deal_id: Annotated[int | None, typer.Option(help="Promotion shown on the promotion pages")] = None,
) -> None:
    """Three visual directions (home + promotion page each) into ./output/directions/."""
    import sqlite3

    from escapadinha.design_directions import build_directions

    ctx = Context()
    if not ctx.db_path.exists():
        console.print(f"No database at {ctx.db_path}. Run [bold]escapadinha collect[/] first.")
        raise typer.Exit(1)
    pipeline.open_db(ctx).close()             # migrate + sync routes first, then read only
    conn = sqlite3.connect(f"{ctx.db_path.resolve().as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    summary = build_directions(ctx, conn, deal_id=deal_id)
    console.print(f"{len(summary['pages'])} pages, {summary['promos']} promotions, "
                  f"{summary['lows']} low prices, {summary['photos']} photos")
    console.print(f"Open [bold]{summary['index']}[/]")


def routes_upkeep() -> None:
    """Monthly discovery when due, else photos for destinations still without one or whose photo
    is not the one pinned in config (D80).
    A failure here (an API, or the object store a new photo is mirrored to) is reported and
    never stops the collection."""
    ctx, conn = _ctx()
    try:
        result = pipeline.run_discover_if_due(ctx, conn)
        if result is not None:
            _print_discovery(ctx, result)
            return
        done, missing = pipeline.run_missing_photos(ctx, conn)
        for key, outcome in done:
            console.print(f"  foto {key}: {outcome}")
        if done and missing:
            console.print(f"  [dim]{missing} destinos com foto ainda por buscar.[/]")
    except (TravelpayoutsError, PhotoSourceError, httpx.HTTPError, ValueError,
            *STORE_ERRORS) as exc:
        console.print(f"[yellow]Descoberta de rotas falhou, a recolha continua:[/] {exc}")


def _site_configured(ctx: Context) -> bool:
    return bool(ctx.secrets.cloudflare_api_token and ctx.secrets.cloudflare_account_id)


def _remote(ctx: Context) -> None:
    if not ctx.remote_store:
        console.print("R2 keys not set in .env: the database stays at "
                      f"[bold]{ctx.db_path}[/] and objects under data/objects/ (nothing to sync).")
        raise typer.Exit(1)


@store_app.command("status")
def store_status() -> None:
    """Bucket database generation, lock, backups and whether the local copy changed."""
    ctx = Context()
    if not ctx.remote_store:
        console.print(f"Local store only (no R2 keys in .env): database at [bold]{ctx.db_path}[/].")
        return
    s = sync.status(ctx.object_store, ctx.db_path, ctx.sync_state_path)
    console.print(f"Bucket [bold]{ctx.secrets.r2_bucket}[/]")
    remote, lock, backups, state = s["remote"], s["lock"], s["backups"], s["state"]
    database = f"{remote.describe()}, {remote.size / 1e6:.2f} MB" if remote else "none yet"
    console.print(f"  database: {database}")
    if lock:
        until = pt.lisbon_timestamp(datetime.fromisoformat(lock["expires_at"]))
        console.print(f"  lock: held by {lock.get('owner')} until {until}")
    else:
        console.print("  lock: free")
    span = f", {backups[0]} … {backups[-1]}" if backups else ""
    console.print(f"  daily backups: {len(backups)}{span}")
    if not s["local_exists"]:
        local = "none (run `escapadinha store pull`)"
    elif state is None:
        local = "never synced"
    else:
        changed = "changed since" if s["local_changed"] else "unchanged"
        local = f"from generation {state.generation}, {changed}"
    console.print(f"Local [bold]{ctx.db_path}[/]: {local}")
    if remote and state and remote.generation > state.generation:
        console.print("  [yellow]![/] the bucket is newer: `escapadinha store pull`")


@store_app.command("pull")
def store_pull(force: Annotated[bool, typer.Option(help="Discard local changes (a copy is kept)")] = False) -> None:
    """Download the bucket's database over the local one."""
    ctx = Context()
    _remote(ctx)
    try:
        lock = json.loads(ctx.object_store.get(f"locks/{sync.LOCK}"))
        console.print(f"[yellow]![/] A run is in progress ({lock.get('owner')}): this copy will be "
                      "outdated when it finishes.")
    except KeyError:
        pass
    try:
        sync.pull(ctx.object_store, ctx.db_path, ctx.sync_state_path, force=force, log=console.print)
    except sync.SyncError as exc:
        console.print(f"[red]Not pulled:[/] {exc}")
        raise typer.Exit(1) from None


@store_app.command("push")
def store_push(force: Annotated[bool, typer.Option(help="Overwrite a newer bucket database")] = False) -> None:
    """Upload the local database (takes the run lock; refuses while a run holds it)."""
    ctx = Context()
    _remote(ctx)
    owner = sync.owner_id("store-push")
    try:
        with ctx.object_store.lock(sync.LOCK, owner=owner, ttl=sync.LOCK_TTL):
            sync.push(ctx.object_store, ctx.db_path, ctx.sync_state_path, owner=owner,
                      force=force, log=console.print)
    except LockHeld as exc:
        console.print(f"[red]Not pushed:[/] a run is in progress ({exc}). Try again when it ends.")
        raise typer.Exit(1) from None
    except sync.SyncError as exc:
        console.print(f"[red]Not pushed:[/] {exc}")
        raise typer.Exit(1) from None


@store_app.command("restore")
def store_restore(day: Annotated[str, typer.Argument(help="Backup date, YYYY-MM-DD (see `store status`)")]) -> None:
    """Replace the local database with a daily backup (then `store push` to put it live)."""
    ctx = Context()
    _remote(ctx)
    try:
        sync.restore(ctx.object_store, ctx.db_path, ctx.sync_state_path, day, log=console.print)
    except KeyError:
        console.print(f"[red]No backup for {day}.[/] Available: "
                      f"{', '.join(sync.status(ctx.object_store, ctx.db_path, ctx.sync_state_path)['backups']) or 'none'}")
        raise typer.Exit(1) from None


@store_app.command("upload-archives")
def store_upload_archives() -> None:
    """One-off: copy raw archives from data/objects/ that the bucket does not have yet."""
    from escapadinha.storage.objects import LocalObjectStore

    ctx = Context()
    _remote(ctx)
    copied = sync.upload_missing(LocalObjectStore(ctx.local_objects_dir), ctx.object_store)
    console.print(f"{len(copied)} archive objects uploaded"
                  + (f" ({copied[0]} … {copied[-1]})" if copied else "") + ".")


@store_app.command("check")
def store_check() -> None:
    """Round trip on the real bucket (throwaway keys): read/write/list/delete and the lock."""
    ctx = Context()
    _remote(ctx)
    results = sync.check(ctx.object_store)
    for name, ok in results:
        console.print(f"  {'[green]✓[/]' if ok else '[red]✗[/]'} {name}")
    if not all(ok for _, ok in results):
        raise typer.Exit(1)
    console.print(f"Bucket [bold]{ctx.secrets.r2_bucket}[/] OK.")


def apply_review_events() -> None:
    """Pending review decisions (CLI, review page, review Function) applied to the database."""
    ctx, conn = _ctx()
    for o in pipeline.apply_review_events(ctx, conn):
        what = f"{DECISION_PT.get(o.type, '?')} deal {o.deal_id}" if o.type else o.event_id
        console.print(f"  decisão {what}: " + ("[green]aplicada[/]" if o.applied
                                               else f"[yellow]recusada[/] ({o.reason})"))


def export_review_snapshot() -> None:
    ctx, conn = _ctx()
    snap = pipeline.export_review_snapshot(ctx, conn)
    console.print(f"Review snapshot: {len(snap['queue'])} por rever, {len(snap['approved'])} "
                  f"aprovados, {len(snap['pending_events'])} decisões pendentes.")


def _post_state(post) -> str:
    """A queue row in pt-PT: status, publisher, why it waits or was cancelled, the story, the
    post's link."""
    state = posting.STATUS_PT_POST[post.status]
    if post.publisher:
        state += f" ({post.publisher})"
    if post.status == "cancelled":
        state += f": {post.reason}"
    elif post.status == "queued" and post.last_error:
        state += f": {post.last_error}"
    if post.story_status:                    # Instagram (D36): the story after the carousel
        story = {"pending": "por publicar", "published": "publicada",
                 "skipped": "não sai"}[post.story_status]
        state += f" · story {story}" + (f": {post.story_note}" if post.story_note
                                        and post.story_status != "published" else "")
    if post.result_url:
        state += f" · {post.result_url}"
    return state


def _other_links(conn, post) -> str:
    """The links of the promotion's posts already out on its other channels."""
    return "".join(f" · {posting.CHANNEL_PT[p.channel]}: {p.result_url}"
                   for p in db.deal_posts(conn, post.deal_id) if p.id != post.id and p.result_url)


def _print_posts(conn, deal_id: int) -> None:
    """A promotion's posts (D32): when each goes out, or how it went, with its link."""
    for post in db.deal_posts(conn, deal_id):
        state = (f"agendada para {pt.lisbon_timestamp(post.due_at)}"
                 + (f": {post.last_error}" if post.last_error else "")
                 if post.status == "queued" else _post_state(post))
        console.print(f"  {posting.CHANNEL_PT[post.channel]}: {escape(state)}")


@queue_app.command("list")
def queue_list(show_all: Annotated[bool, typer.Option("--all", help="Also published and cancelled posts")] = False) -> None:
    """Upcoming posts (Lisbon time), and why a due one waits."""
    ctx, conn = _ctx()
    # Instagram's token; Telegram's channel or token refused, sends to confirm (D36, D38).
    for notice in pipeline.publisher_notices(ctx, conn):
        console.print(f"[yellow]![/] {escape(notice)}")
    queued = db.posts(conn, "queued")
    shown = db.posts(conn) if show_all else queued
    if not queued:
        console.print("Nenhuma publicação agendada.")
    else:
        console.print(pt.count(len(queued), "publicação agendada", "publicações agendadas") + ":")
    for post in shown:
        deal, obs = db.get_deal(conn, post.deal_id)
        view = pipeline.text_view(ctx, conn, deal, obs)
        state = escape(_post_state(post) + _other_links(conn, post))
        console.print(f"  {posting.CHANNEL_PT[post.channel]:<9} deal {post.deal_id} "
                      f"{view.origin_city} → {view.destination_headline} {view.price} "
                      f"{pt.lisbon_timestamp(post.due_at)} · {state}")


@queue_app.command("retry")
def queue_retry(deal_id: int, channel: Annotated[str, typer.Argument(help="telegram")]) -> None:
    """Put back a Telegram post cancelled because Telegram's answer was lost (D38), once you
    checked the channel and the message isn't there."""
    from escapadinha import telegram

    ctx, conn = _ctx()
    try:
        console.print(pipeline.retry_post(ctx, conn, deal_id, channel))
    except telegram.RetryRefused as exc:
        console.print(f"[red]Não reposta:[/] {escape(str(exc))}")
        raise typer.Exit(1) from None


@instagram_app.command("token")
def instagram_token() -> None:
    """Print the Instagram token the pipeline refreshed (D36), to copy into the
    INSTAGRAM_ACCESS_TOKEN secret (GitHub) and .env. On this PC only: refused on CI, where
    the log would keep it."""
    from escapadinha import instagram

    if os.environ.get("CI") or os.environ.get("GITHUB_ACTIONS"):
        console.print("[red]Recusado:[/] o token só é mostrado no teu PC, nunca no CI.")
        raise typer.Exit(1)
    ctx = Context()
    stored = instagram.stored_token(ctx.object_store)
    if stored is None:
        where = "no bucket" if ctx.remote_store else "em data/objects/"
        console.print(f"Nenhum token renovado {where}: o secret INSTAGRAM_ACCESS_TOKEN é o atual.")
        raise typer.Exit(1)
    expires = datetime.fromisoformat(stored["expires_at"])
    current = instagram.fingerprint(ctx.secrets.instagram_access_token.strip()) == stored["fingerprint"]
    console.print(f"Token renovado a {pt.lisbon_timestamp(datetime.fromisoformat(stored['refreshed_at']))}, "
                  f"válido até {pt.lisbon_timestamp(expires)}"
                  + (" (o .env já o tem)." if current else ": copia-o para o secret "
                     "INSTAGRAM_ACCESS_TOKEN no GitHub e para o .env (README §Instagram)."))
    console.print(stored["token"], markup=False, highlight=False, soft_wrap=True)


def publish_due() -> None:
    """Due posts of approved promotions, after re-verifying them (D32)."""
    ctx, conn = _ctx()

    def log(line: str) -> None:                  # publisher output is text, not Rich markup
        console.print(line, markup=False, highlight=False)

    Did = posting.PostAction
    for r in pipeline.run_publish(ctx, conn, log=log):
        what = f"publicação {posting.CHANNEL_PT[r.post.channel]} deal {r.post.deal_id}"
        match r.action:
            case Did.PUBLISHED:
                console.print(f"  {what}: [green]publicada[/] ({r.post.publisher})")
            case Did.CANCELLED:
                console.print(f"  {what}: [yellow]cancelada[/] ({escape(r.reason)})")
            case Did.FAILED:
                console.print(f"  {what}: [red]falhou[/] ({escape(r.reason)}), nova tentativa na "
                              "próxima execução")
            case Did.WAITING:
                console.print(f"  {what}: à espera ({escape(r.reason)})")


def _run_steps(render: bool, full: bool, report: list[str]) -> None:
    apply_review_events()                       # first: the run sees the reviewer's decisions
    try:
        _pipeline_steps(render, full, report)
    except BaseException:                       # failed collection (Exit 1) or an error
        try:                                    # the reviewer still sees the applied decisions
            export_review_snapshot()
        except Exception as exc:                # never hides the run's own failure
            console.print(f"[red]Review snapshot failed:[/] {exc}")
            report.append(f"Review snapshot failed: {type(exc).__name__}")
        raise
    export_review_snapshot()                    # last, on the fast and the full path (D26)


def _warn(warning: str | None, report: list[str]) -> None:
    """A warning in the run log and the run's summary."""
    if warning:
        console.print(f"[yellow]Warning:[/] {escape(warning)}")
        report.append(f"Warning: {warning}")


def _warn_if_late(report: list[str]) -> None:
    """The previous run more than 2 h before this one: the schedule missed runs (D41, D46)."""
    _, conn = _ctx()
    _warn(pipeline.late_run_warning(conn, db.utcnow()), report)


def _warn_if_daily_pass_missed(report: list[str]) -> None:
    """The last recorded daily pass more than 30 h ago (D42); after this run's collection."""
    ctx, conn = _ctx()
    _warn(pipeline.missed_daily_pass_warning(ctx, conn, db.utcnow()), report)


def _error(exc: Exception) -> str:
    """An error as one report line: its type and the first line of its message."""
    first_line = next(iter(str(exc).splitlines()), "")
    return f"{type(exc).__name__}: {first_line[:300]}"


def _rerender_stale() -> str | None:
    """D66: the slides of the site's deals whose page shows another observation than they do
    (a recheck's held rise, an expiry) rendered again; the report line, or None."""
    from escapadinha import site_data
    ctx, conn = _ctx()
    again = pipeline.run_rerender_stale(ctx, conn,
                                        site_data.exported_deals(ctx, conn, db.utcnow()))
    if not again:
        return None
    return (f"Render: {len(again)} rendered again at their page's price "
            f"(deals {', '.join(str(d.id) for _, d in again)})")


def _render(report: list[str], *, new_deals: bool = True) -> bool:
    """The full path's render of the new deals, then of the site's deals whose slides show
    another price than their page (D66). A render that raised (no browser on the runner, D64)
    is one red line in the report and False: the deals stay unrendered (so not approved and not
    public) or keep their old slides, and the site is still exported, built and deployed."""
    try:
        if new_deals:
            render_deals()
        again = _rerender_stale()
        if again:
            console.print(again)
            report.append(again)
    except Exception as exc:
        line = pipeline.StepFailed("Render", _error(exc)).line()
        console.print(f"[red]{escape(line)}[/]")
        report.append(line)
        return False
    return True


def _pipeline_steps(render: bool, full: bool, report: list[str]) -> None:
    _warn_if_late(report)                    # before this run's collection adds its own row
    routes_upkeep()
    summary = _collect()
    report.append(f"Collection: {summary.status}, {summary.plan.describe()}, "
                  f"{summary.n_requests} requests, "
                  f"{summary.n_observations} offers ({summary.n_new} new)"
                  + (f", {len(summary.errors)} failed" if summary.errors else ""))
    _warn_if_daily_pass_missed(report)
    degraded = summary.degraded
    if degraded:
        report.append("Cache unavailable or interrupted: checking expiry and airline prices only")
    report.append(_airlines())               # the airlines' own fares (D47): never fails the run
    report.append(_probe_import())           # the PC probe's results (D48): never fails the run
    recheck_cmd()
    # Even during a complete outage an airline can return real prices. The failed
    # run id is a lower bound, never evidence, including on the very first run.
    detect(run_id=summary.run_id)
    report.append(_probe_wanted())           # what the PC probe searches next (D48): never fails the run
    if not degraded:
        report.append(_enrich())             # baggage and agency (D43): never fails the run
        report.append(_special_offers())     # Aviasales' second opinion (D46): never fails the run
        publish_due()                        # no dependency on the site's full path (D32)
    ctx, conn = _ctx()
    decision = run_path.decide(ctx, conn, force=full, degraded=degraded)
    console.print(f"Path: {decision.name} ({decision.reason})")
    report.append(f"Path: {decision.name} ({decision.reason})")
    if not decision.full:
        if degraded:
            raise typer.Exit(1)
        return
    until = node.deadline()                  # one budget for the full path's Node commands (D35)
    uploaded = pipeline.mirror_local_files(ctx, conn)     # what a runner lacks (D25)
    if uploaded:
        console.print(f"{len(uploaded)} local files uploaded to the object store.")
    rendered = not render or _render(report, new_deals=not degraded)
    if not degraded:
        report.extend(_auto_approve())       # D46: what passes the rules goes live in this deploy
    export = _export_site_data(None, new_links=not degraded, prices=decision.prices)
    if _site_build(until).installed:             # the Astro site → web/dist (D35)
        _github_output("npm_ci", "true")         # the workflow saves npm's cache (D35)
    if _site_configured(ctx):
        _site_deploy(force=False, until=until)
    else:
        console.print("[dim]Site not deployed: Cloudflare keys not set in .env[/]")
    if not rendered:                         # the run fails and records no full path: the next
        raise typer.Exit(1)                  # run takes it again and renders (D64)
    run_path.record_full_path(ctx, conn, export, degraded=degraded)
    if degraded:                            # still a failed job, after the safety update
        raise typer.Exit(1)


def _duration(seconds: float) -> str:
    minutes, secs = divmod(round(seconds), 60)
    return f"{minutes} min {secs} s" if minutes else f"{secs} s"


def _github_output(name: str, value: str) -> None:
    """A step output for the workflow (only when Actions sets the file)."""
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"{name}={value}\n")


def _step_summary(status: str, took: str, report: list[str]) -> None:
    """The run's outcome on the GitHub Actions run page (only when Actions sets the file)."""
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not path:
        return
    lines = [f"### Escapadinha run: {status}", "", f"- Duration: {took}",
             *(f"- {line}" for line in report)]
    with open(path, "a", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


@app.command()
def run(render: Annotated[bool, typer.Option(help="Also render new deals")] = True,
        full: Annotated[bool, typer.Option(
            "--full", help="Render, build and deploy even if nothing the site shows changed")] = False,
        ) -> None:
    """Review events → (monthly route discovery) → collect → recheck open deals → detect →
    enrich low prices and candidates (baggage, agency: D43) → publish due posts (D32), then the full path (render new deals → export the site data →
    build the Astro site → deploy) only when something it shows changed → review snapshot. What the scheduler runs (GitHub Actions, D25).

    With R2 keys in .env: lock → pull the database → daily backup → steps → push → unlock.
    Another run holding the lock makes this one exit 0 without touching anything.
    """
    started, report, status = time.monotonic(), [], "failed"
    try:
        ctx = Context()
        if not ctx.remote_store:
            _run_steps(render, full, report)
        else:
            try:
                with sync.run_session(ctx.object_store, ctx.db_path, ctx.sync_state_path,
                                      owner=sync.owner_id("run"), log=console.print):
                    _run_steps(render, full, report)
            except LockHeld as exc:
                console.print(f"Another run is in progress ({exc}): nothing done.")
                status = "skipped (another run holds the lock)"
                raise typer.Exit(0) from None
        status = "ok"
    except typer.Exit:                    # status already says why (lock held or collection failed)
        raise
    except Exception as exc:
        report.append(f"Error: {_error(exc)}")
        raise
    finally:
        took = _duration(time.monotonic() - started)
        console.print(f"Run {status} in {took}.")
        _step_summary(status, took, report)


def main() -> None:
    try:
        app()
    except (TravelpayoutsError, PhotoSourceError, AffiliateError, ReviewError, DeployError,
            BuildError, ConfigError, sync.SyncError, FileNotFoundError, KeyError) as exc:
        console.print(f"[red]Error:[/] {exc}")
        raise SystemExit(2) from None


if __name__ == "__main__":
    main()
