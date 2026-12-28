"""The scheduled run as GitHub Actions runs it (D25): fast or full path, a fresh runner
with only the bucket, one route failing, the workflow file itself."""

import subprocess
import json
import shutil
from datetime import timedelta
from pathlib import Path

import httpx
import pytest
import respx
from PIL import Image
from typer.testing import CliRunner

from escapadinha import i18n_pt as pt
from escapadinha import cli, pipeline, renderer, routes, run_path
from escapadinha.collector.travelpayouts import API_URL
from escapadinha.config import Context
from escapadinha.models import Photo
from escapadinha.storage import db, sync
from escapadinha.storage.objects import LocalObjectStore
from escapadinha.website import astro, node
from escapadinha.website import deploy as site_deploy
from escapadinha import auto_review
from escapadinha.website import is_public
from project import dump, lay_out, repo_config
from test_pipeline import REPO, EMPTY, ctx, mock_api, mock_links, seed_history  # noqa: F401
from test_web_build import npm, web_package  # noqa: F401
from test_website import approved_deal

UNSET = ("CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID", "R2_ENDPOINT", "R2_ACCESS_KEY_ID",
         "R2_SECRET_ACCESS_KEY", "R2_BUCKET", "GITHUB_STEP_SUMMARY", "PIXABAY_API_KEY")


class FakeRenderer:
    """Stands in for Chromium (the browser boundary): writes small real PNG slides."""

    def __init__(self, assets_dir, brand):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def render_deal(self, view, photo_path, out_dir):
        out_dir.mkdir(parents=True, exist_ok=True)
        paths = [out_dir / f"slide_{n:02d}.png" for n in (1, 2, 3)]
        for p in paths:
            Image.new("RGB", (108, 135), (200, 80, 60)).save(p)
        return paths


@pytest.fixture
def home(ctx, monkeypatch, npm):
    """The CLI's project root is the test project with a web package (npm faked, D35);
    discovery already ran this month."""
    monkeypatch.setenv("ESCAPADINHA_HOME", str(ctx.root))
    for name in UNSET:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(pipeline, "SlideRenderer", FakeRenderer)
    web_package(ctx.root)
    conn = pipeline.open_db(ctx)
    db.set_meta(conn, pipeline.DISCOVERED_AT, db.utcnow().isoformat())
    conn.close()
    return ctx


def run_cli(*args, code=0):
    result = CliRunner().invoke(cli.app, ["run", *args])
    assert result.exit_code == code, result.output
    return result.output


@respx.mock
def test_routine_run_takes_the_fast_path_when_nothing_changed(home, collection_clock):
    mock_api()
    first = run_cli()
    assert "Path: full (first full path)" in first
    dist = node.dist_dir(home)
    assert (dist / "index.html").exists() and (dist / "_redirects").exists()
    shutil.rmtree(dist)

    second = run_cli()
    assert "Path: fast (nothing the site shows changed)" in second
    assert not dist.exists()                               # no render, export, build or deploy

    # Same offers a half hour later: the stale-price clock moved. Wait for the
    # two-hour throttle before rebuilding for that change alone.
    start = db.utcnow()
    collection_clock(start + timedelta(minutes=30))
    assert ("Path: fast (site data changed, rebuilt at most every 120 min (last full path 30 min ago))"
            in " ".join(run_cli().split()))
    assert not dist.exists()
    collection_clock(start + timedelta(hours=2))
    assert "Path: full (changed: site data)" in run_cli()
    assert (dist / "index.html").exists()

    forced = run_cli("--full")
    assert "Path: full (forced with --full)" in forced
    assert (dist / "index.html").exists()


@respx.mock
def test_the_full_path_shares_one_deadline_between_build_and_deploy(home, npm, monkeypatch):
    """npm ci, astro build and wrangler each get what is left of one budget (D35), so the full
    path ends with time for the review snapshot and the database push inside the job."""
    from escapadinha.website import node
    mock_api()
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "cf")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "acc")
    deploys = []

    class Done:
        returncode, stderr, stdout = 0, "", "Deployment complete! https://abc.ondestaanocas.pages.dev"

    monkeypatch.setattr(site_deploy, "_wrangler",
                        lambda c, *args, cwd=None, until=None: deploys.append(until) or Done())
    before = node.deadline()
    run_cli("--full")
    after = node.deadline()
    budgets = {c["until"] for c in npm.calls} | set(deploys)
    assert len(budgets) == 1 and len(deploys) == 1 and npm.ran("run", "build") == 1
    [until] = budgets
    assert before <= until <= after


@respx.mock
def test_only_a_full_path_that_ran_npm_ci_asks_the_workflow_to_save_npms_cache(home, monkeypatch,
                                                                               tmp_path):
    """`npm_ci=true` in $GITHUB_OUTPUT: the workflow's save step runs on it (D35)."""
    output = tmp_path / "github_output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    mock_api()
    assert "Path: full" in run_cli()                      # npm ci ran (no node_modules yet)
    assert output.read_text("utf-8") == "npm_ci=true\n"
    output.write_text("", "utf-8")
    assert "Path: fast" in run_cli()
    assert run_cli("--full") and output.read_text("utf-8") == ""    # installed already


@respx.mock
def test_new_deals_and_review_decisions_take_the_full_path(home, collection_clock):
    conn = pipeline.open_db(home)
    seed_history(conn, days=25, price=100)
    conn.close()
    mock_api()
    mock_links()
    out = run_cli()
    assert "Path: full (first full path)" in out
    # Rendered on the full path, then approved by the rules in the same run (D46): the deploy
    # that follows publishes it; the run's report says so.
    assert ("✓ aprovado automaticamente (confiança alta, novo mínimo, voos diretos)"
            in " ".join(out.split()))                     # Rich wraps the line at 80 columns
    conn = pipeline.open_db(home)
    [(deal, _)] = db.deals_with_status(conn, "approved")
    assert deal.review_note == auto_review.NOTE and is_public(deal)
    # Live, its "verificado a" moves on every recheck: the site data changes each run, but the
    # site is rebuilt for that alone at most every refresh_min_gap_minutes (D46). The contract
    # keeps times to the second: a second run inside the same second as the first fetch would
    # see nothing changed (a 0 s run with the fake npm), so step into the next second first.
    collection_clock(db.utcnow() + timedelta(seconds=1))
    assert ("Path: fast (site data changed, rebuilt at most every 120 min (last full path 0 min ago))"
            in " ".join(run_cli().split()))
    now = db.utcnow()
    later = now + timedelta(hours=3)
    # Past the throttle the site data alone takes the full path; late in the evening three hours
    # cross the Lisbon midnight and the day component changes too.
    new_day = later.astimezone(pt.LISBON).date() != now.astimezone(pt.LISBON).date()
    assert run_path.decide(home, conn, now=later) == run_path.PathDecision(
        True, "changed: site data" + (", new day" if new_day else ""))

    pipeline.reject(home, conn, deal.id, "não", actor="test")   # Miguel's decision between runs
    conn.close()
    assert "Path: full (changed: promotions, site data)" in run_cli()
    assert "Path: fast (nothing the site shows changed)" in run_cli()


def api(failing: set[str], *, origin: str | None = None):
    """Every route answers with no offers, except `failing` destinations (an API error)."""
    def respond(request):
        if (request.url.params["destination"] in failing
                and (origin is None or request.url.params["origin"] == origin)):
            return httpx.Response(200, json={"success": False, "error": "boom"})
        return httpx.Response(200, json=EMPTY)
    respx.get(API_URL).mock(side_effect=respond)


@pytest.mark.parametrize(("origin", "failures", "code"), [("LIS", 3, 0), (None, 6, 1)])
@respx.mock
def test_partial_run_reports_failures_and_degrades_below_ninety_percent(
        home, monkeypatch, tmp_path, origin, failures, code):
    summary = tmp_path / "step_summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    api(failing={"LON"}, origin=origin)
    out = run_cli(code=code)
    assert "LIS-LON" in out and "boom" in out
    text = summary.read_text("utf-8")
    assert text.startswith("### Escapadinha run: " + ("failed" if code else "ok"))
    assert ("checking expiry and airline prices only" in text) == bool(code)
    assert ("- Collection: partial, daily pass: months 1–3 of 10 routes, 30 requests, 0 offers "
            f"(0 new), {failures} failed") in text
    assert "- Path: full (first full path)" in text and "- Duration: " in text


@respx.mock
def test_a_run_more_than_three_hours_after_the_previous_one_warns_in_its_log(home, monkeypatch,
                                                                             tmp_path):
    """D41: the scheduler missed a run; the run log and its summary say so, the run goes on."""
    mock_api()
    assert "Warning:" not in run_cli()                       # the first run: nothing before it
    assert "Warning:" not in run_cli()                       # right after: on time
    conn = pipeline.open_db(home)
    run_id = db.latest_collection_start(conn)[0]
    five_hours_ago = (db.utcnow() - timedelta(hours=5, minutes=2)).isoformat()
    conn.execute("UPDATE fetch_runs SET started_at = ? WHERE id = ?", (five_hours_ago, run_id))
    conn.commit()
    conn.close()
    summary = tmp_path / "step_summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    out = run_cli()
    assert f"Warning: the previous run (#{run_id}) started 5 h 0" in out
    assert "half-hourly schedule missed runs" in out and "Run ok in" in out
    assert f"- Warning: the previous run (#{run_id}) started 5 h 0" in summary.read_text("utf-8")


@respx.mock
def test_a_collection_where_every_request_failed_fails_the_job(home, monkeypatch, tmp_path):
    summary = tmp_path / "step_summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    conn = pipeline.open_db(home)
    every = {r.destination for r in routes.active_routes(conn, home.config.routes)}
    conn.close()
    api(failing=every)
    out = run_cli(code=1)
    assert "Run failed in" in out
    text = summary.read_text("utf-8")
    assert text.startswith("### Escapadinha run: failed") and "Collection: failed" in text
    assert "Review snapshot:" in out                        # still exported (D26)
    assert json.loads(home.object_store.get("review/snapshot.json"))["version"] == 1


@respx.mock
def test_cache_outage_still_checks_the_airline_and_publishes_the_expiry(
        home, monkeypatch, deployments, collection_clock):
    from test_airlines import cache_offer, mock_ryanair
    from escapadinha import site_data

    conn = pipeline.open_db(home)
    deal_id = approved_deal(home, conn)
    checked = db.get_deal(conn, deal_id)[0].last_checked_at
    cache_offer(conn, 100)
    run_path.record_full_path(home, conn, site_data.build_export(home, conn, new_links=False))
    conn.close()
    collection_clock(db.utcnow() + timedelta(hours=6, minutes=1))
    airline = mock_ryanair()
    respx.get(API_URL).mock(return_value=httpx.Response(200, json={"success": False}))
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "test")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "test")
    # A price outage must not start approvals or publication on social channels.
    with monkeypatch.context() as isolated:
        for name in ("_auto_approve", "publish_due", "_enrich", "_special_offers"):
            isolated.setattr(cli, name, lambda: pytest.fail("unexpected partner or publishing step"))
        out = run_cli(code=1)
    assert airline["calls"] and "Path: full" in out and "Run failed" in out
    assert len(deployments) == 1
    conn = pipeline.open_db(home)
    expired, _ = db.get_deal(conn, deal_id)
    assert expired.status == "expired" and expired.last_checked_at == checked
    assert "sem confirmação" in expired.expired_reason
    files = site_data.default_dir(home)
    [promo] = json.loads((files / "promotions.json").read_text("utf-8"))["promotions"]
    assert not promo["live"] and promo["booking_link"] is None
    london = next(r for r in json.loads((files / "routes.json").read_text("utf-8"))["routes"]
                  if r["key"] == "LIS-LON")
    assert any(p.get("airline_link") for p in london["calendar"])
    assert not run_path.decide(home, conn, degraded=True).full
    assert run_path.decide(home, conn).full


@respx.mock
def test_a_run_long_after_the_last_daily_pass_warns_in_its_log(home, monkeypatch, tmp_path):
    """D42: the day's pass went missing (here every request of this run failed, so it recorded
    none); the run log and its summary say so."""
    mock_api()
    assert "Warning: the last daily pass" not in run_cli()   # the first run is the pass
    conn = pipeline.open_db(home)
    run_id = json.loads(db.get_meta(conn, pipeline.DAILY_PASS))["run"]
    two_days_ago = db.utcnow() - timedelta(days=2)
    conn.execute("UPDATE fetch_runs SET started_at = ? WHERE id = ?",
                 (two_days_ago.isoformat(), run_id))
    day = two_days_ago.astimezone(pipeline.i18n_pt.LISBON).date().isoformat()
    db.set_meta(conn, pipeline.DAILY_PASS, json.dumps({"day": day, "run": run_id}))
    every = {r.destination for r in routes.active_routes(conn, home.config.routes)}
    conn.close()
    summary = tmp_path / "step_summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    api(failing=every)
    out = run_cli(code=1)
    assert f"Warning: the last daily pass (#{run_id}, {day}) started 48 h" in out
    assert f"- Warning: the last daily pass (#{run_id}, {day})" in summary.read_text("utf-8")


class PhotoUploadFails(LocalObjectStore):
    """A bucket whose first photo upload fails (an R2 hiccup); everything else works."""

    failed = False

    def put(self, key, data):
        if key.startswith("photos/") and not self.failed:
            from botocore.exceptions import EndpointConnectionError
            self.failed = True
            raise EndpointConnectionError(endpoint_url="https://r2.example/photos")
        super().put(key, data)


@respx.mock
def test_an_object_store_error_in_route_upkeep_never_stops_the_collection(home, monkeypatch,
                                                                          tmp_path):
    from escapadinha.photos import SEARCH_URL
    store = PhotoUploadFails(tmp_path / "bucket")
    monkeypatch.setattr(Context, "remote_store", property(lambda self: True))
    monkeypatch.setattr(Context, "object_store", property(lambda self: store))
    monkeypatch.setenv("PIXABAY_API_KEY", "pixabay-test")
    hit = {"id": 1, "pageURL": "https://pixabay.com/photos/x-1/", "user": "ana", "user_id": 42,
           "largeImageURL": "https://pixabay.com/get/x_1280.jpg"}
    respx.get(SEARCH_URL).mock(return_value=httpx.Response(200, json={"hits": [hit]}))
    respx.get(hit["largeImageURL"]).mock(return_value=httpx.Response(200, content=b"jpeg"))
    mock_api()
    out = run_cli()                                           # exit 0
    assert "a recolha continua" in out and "r2.example" in out
    assert "Run #" in out and "Path: full" in out             # collected, detected, built
    assert store.list("db/")                                  # and the database was pushed


def test_the_review_snapshot_never_hides_the_runs_own_failure(monkeypatch):
    def broken(*a, **k):
        raise RuntimeError("detect broke")

    def snapshot_broken():
        raise OSError("store down")

    monkeypatch.setattr(cli, "apply_review_events", lambda: None)
    monkeypatch.setattr(cli, "_pipeline_steps", broken)
    monkeypatch.setattr(cli, "export_review_snapshot", snapshot_broken)
    report = []
    with pytest.raises(RuntimeError, match="detect broke"):
        cli._run_steps(render=True, full=False, report=report)
    assert report == ["Review snapshot failed: OSError"]


def test_chromium_is_installed_on_a_runner_only_when_slides_are_rendered(monkeypatch):
    calls = []
    monkeypatch.setattr(renderer, "_installed", False)
    monkeypatch.delenv(renderer.INSTALL_ENV, raising=False)
    assert renderer.ensure_browser(run=lambda cmd, check: calls.append(cmd)) is False   # the PC
    monkeypatch.setenv(renderer.INSTALL_ENV, "1")
    assert renderer.ensure_browser(run=lambda cmd, check: calls.append(cmd)) is True
    assert renderer.ensure_browser(run=lambda cmd, check: calls.append(cmd)) is False   # once
    assert [c[1:] for c in calls] == [["-m", "playwright", "install", "--with-deps", "chromium"]]


def test_chromium_is_installed_without_apt_when_the_system_packages_fail(monkeypatch):
    """D64: on 2026-11-11 Ubuntu's mirrors did not resolve for two hours and `--with-deps` (nine
    font packages the slides never use) failed four full paths. The browser alone is enough:
    the runner image has Chromium's libraries. A browser that cannot be had still fails."""
    calls = []

    def apt_is_down(cmd, check):
        calls.append(cmd[1:])
        if "--with-deps" in cmd:
            raise subprocess.CalledProcessError(1, cmd)

    monkeypatch.setattr(renderer, "_installed", False)
    monkeypatch.setenv(renderer.INSTALL_ENV, "1")
    assert renderer.ensure_browser(run=apt_is_down) is True
    assert calls == [["-m", "playwright", "install", "--with-deps", "chromium"],
                     ["-m", "playwright", "install", "chromium"]]
    assert renderer.ensure_browser(run=apt_is_down) is False             # once

    def nothing_downloads(cmd, check):
        raise subprocess.CalledProcessError(1, cmd)

    monkeypatch.setattr(renderer, "_installed", False)
    with pytest.raises(subprocess.CalledProcessError):
        renderer.ensure_browser(run=nothing_downloads)
    assert renderer._installed is False                                  # the next render retries


class NoBrowser(FakeRenderer):
    def __enter__(self):
        raise RuntimeError("Chromium did not start\nCall log: ...")


@respx.mock
def test_a_failed_render_still_publishes_the_site_and_the_next_run_renders(home, monkeypatch):
    """D64: the slides are one input of a new promotion, not of the site. A render that fails
    leaves the new deal unrendered (so not approved, not public) while the export, the build and
    the deploy go on: expiries and prices still reach the site. The run fails at its end and
    records no full path, so the next run takes the full path again and renders."""
    conn = pipeline.open_db(home)
    seed_history(conn, days=25, price=100)
    conn.close()
    mock_api()
    mock_links()
    monkeypatch.setattr(pipeline, "SlideRenderer", NoBrowser)
    out = " ".join(run_cli(code=1).split())
    assert "Render: failed (RuntimeError: Chromium did not start)" in out
    assert "Run failed" in out
    assert (node.dist_dir(home) / "index.html").exists()             # exported and built
    conn = pipeline.open_db(home)
    assert len(db.deals_with_status(conn, "new")) == 1               # waits for a render
    conn.close()

    monkeypatch.setattr(pipeline, "SlideRenderer", FakeRenderer)
    out = " ".join(run_cli().split())
    assert "Path: full" in out and "✓ aprovado automaticamente" in out
    conn = pipeline.open_db(home)
    assert len(db.deals_with_status(conn, "approved")) == 1


# --- a fresh runner has only the bucket (D21, D25) -------------------------------------------

NOW = db.utcnow()
GUIDE = "voos-baratos-dicas"


def project(root: Path) -> Context:
    """A checkout: config (with a website Project), assets without photos, a reviewed guide."""
    config = repo_config()
    config["routes"]["long_haul"] = []
    config["affiliate"]["projects"]["website"] = 700001
    config["site"]["search_widget"] = None   # the real widget carries the real Project
    ctx = lay_out(root, dump(config))
    guide = root / "content" / "guides" / f"{GUIDE}.yaml"
    guide.write_text(guide.read_text("utf-8").replace("reviewed: false", "reviewed: true"), "utf-8")
    return ctx


def slide(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (108, 135), (40, 90, 160)).save(path)


@pytest.fixture
def bucket(tmp_path, monkeypatch):
    """R2 'configured' for every Context, the bucket being a local directory."""
    store = LocalObjectStore(tmp_path / "bucket")
    monkeypatch.setattr(Context, "remote_store", property(lambda self: True))
    monkeypatch.setattr(Context, "object_store", property(lambda self: store))
    monkeypatch.setenv("TRAVELPAYOUTS_TOKEN", "test-token")
    monkeypatch.setenv("TRAVELPAYOUTS_MARKER", "424242")
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "cf")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "acc")
    return store


@pytest.fixture
def deployments(monkeypatch):
    calls = []

    class Done:
        returncode, stderr, stdout = 0, "", "Deployment complete! https://abc.ondestaanocas.pages.dev"

    monkeypatch.setattr(site_deploy, "_wrangler",
                        lambda c, *args, cwd=None, until=None: calls.append(args) or Done())
    return calls


@respx.mock
def test_a_fresh_runner_builds_the_same_site_as_the_pc(tmp_path, bucket, deployments, npm):
    """Export + Astro build (D35) on the PC, then on a runner that only has the bucket: the same
    site (redirect history, cached links, slides), no partner link made twice, no new deploy."""
    from escapadinha import site_data

    pc = project(tmp_path / "pc")
    web_package(pc.root)
    conn = pipeline.open_db(pc)
    deal_id = approved_deal(pc, conn)
    pipeline.save_site_paths(conn, {f"deal:{deal_id}": [f"/promos/{deal_id}-lisboa-londres-antigo/"]})
    db.set_meta(conn, pipeline.SITE_LINKS, json.dumps(
        {"700001": {str(deal_id): {"url": f"https://aviasales.tpo.lu/site-old-{deal_id}",
                                   "error": None}}}))
    # What only the PC has: slides, a photo, a rendered guide.
    (pc.photos_dir).mkdir(parents=True)
    Image.new("RGB", (900, 1200), "#336699").save(pc.photos_dir / "LON.jpg", "JPEG")
    london = (pc.photos_dir / "LON.jpg").read_bytes()
    db.upsert_photo(conn, Photo("LON", "LON.jpg", "pixabay", "https://pixabay.com/p-1/", "Ana",
                                "https://pixabay.com/users/ana-1/", "Pixabay", NOW))
    slide(pc.output_dir / "2026-10-01" / f"guia-{GUIDE}" / "slide_01.png")

    uploaded = pipeline.mirror_local_files(pc, conn)
    assert len(uploaded) == 1 + 3 + 1 + 1     # photo, deal slides, deal caption, guide slide
    site_data.export_site_data(pc, conn, site_data.default_dir(pc), now=NOW)
    astro.build(pc, conn)
    assert site_deploy.deploy(pc, conn)[0]
    links_made = len(respx.calls)
    conn.close()
    sync.push(bucket, pc.db_path, pc.sync_state_path, owner="pc", log=lambda _: None)

    runner = project(tmp_path / "runner")
    web_package(runner.root)
    sync.pull(bucket, runner.db_path, runner.sync_state_path, log=lambda _: None)
    conn = pipeline.open_db(runner)
    export = site_data.export_site_data(runner, conn, site_data.default_dir(runner), now=NOW)
    astro.build(runner, conn)

    pc_dist, runner_dist = node.dist_dir(pc), node.dist_dir(runner)
    assert site_deploy.content_hash(runner_dist) == site_deploy.content_hash(pc_dist)
    redirects = (runner_dist / "_redirects").read_text("utf-8")
    assert (f"/promos/{deal_id}-lisboa-londres-antigo/ /promos/{deal_id}-lisboa-londres/ 301"
            in redirects)                                           # redirect history kept
    [promo] = export.files["promotions.json"]["promotions"]
    assert promo["booking_link"] == f"https://aviasales.tpo.lu/site-old-{deal_id}"  # cached link
    assert len(respx.calls) == links_made                           # no duplicate partner link
    assert (runner_dist / "img" / "promos" / str(deal_id) / "slide_01.webp").is_file()
    assert (runner_dist / "img" / "destinos" / "londres.webp").is_file()    # D79, by the hash the PC's
    assert not (runner.photos_dir / "LON.jpg").exists()             # its 720 x 900 version was enough
    assert site_deploy.deploy(runner, conn) == (False, "site unchanged since last deploy, skipped")
    assert len(deployments) == 1

    deal, obs = db.get_deal(conn, deal_id)
    _, photo = pipeline.deal_view(runner, conn, deal, obs)          # rendering a slide needs it
    assert photo.read_bytes() == london


@respx.mock
def test_a_fresh_runners_site_data_lists_the_slides_only_the_bucket_has(tmp_path, bucket):
    """The export runs before the site build on a runner without output/ (D25, D27)."""
    from escapadinha import site_data

    pc = project(tmp_path / "pc")
    conn = pipeline.open_db(pc)
    deal_id = approved_deal(pc, conn)
    pipeline.mirror_local_files(pc, conn)
    conn.close()
    sync.push(bucket, pc.db_path, pc.sync_state_path, owner="pc", log=lambda _: None)
    shutil.rmtree(pc.output_dir)          # the stored output_path points at another machine

    runner = project(tmp_path / "runner")
    sync.pull(bucket, runner.db_path, runner.sync_state_path, log=lambda _: None)
    conn = pipeline.open_db(runner)
    assert not runner.output_dir.exists()
    export = site_data.export_site_data(runner, conn, tmp_path / "data", now=NOW, new_links=False)
    [promo] = export.files["promotions.json"]["promotions"]
    assert promo["id"] == deal_id and promo["images"] is not None
    assert len(promo["images"]["slides"]) == 3 and promo["images"]["thumb"]


@respx.mock
def test_a_fresh_runners_full_path_downloads_each_slide_once_and_nothing_else(tmp_path, bucket):
    """Export then the build's promotion images on a runner without output/ (D25 budget): the
    export reads the slide names from the listing, the build downloads each slide PNG once, and
    never the caption or meta.json it does not show."""
    from collections import Counter
    from escapadinha import site_data
    from escapadinha.website import astro

    pc = project(tmp_path / "pc")
    conn = pipeline.open_db(pc)
    deal_id = approved_deal(pc, conn)
    pipeline.mirror_local_files(pc, conn)
    conn.close()
    sync.push(bucket, pc.db_path, pc.sync_state_path, owner="pc", log=lambda _: None)
    shutil.rmtree(pc.output_dir)

    runner = project(tmp_path / "runner")
    sync.pull(bucket, runner.db_path, runner.sync_state_path, log=lambda _: None)
    conn = pipeline.open_db(runner)
    gets = Counter()
    real_get = bucket.get
    bucket.get = lambda key: gets.update([key]) or real_get(key)
    export = site_data.export_site_data(runner, conn, tmp_path / "data", now=NOW, new_links=False)
    assert not [k for k in gets if k.startswith("output/")]          # names from the listing
    dist = tmp_path / "dist"
    written, missing = astro._promotion_images(runner, conn, tmp_path / "data", dist)
    assert written and missing == []
    downloaded = {k: n for k, n in gets.items() if k.startswith("output/")}
    assert sorted(k.rsplit("/", 1)[1] for k in downloaded) == \
        ["slide_01.png", "slide_02.png", "slide_03.png"]
    assert set(downloaded.values()) == {1}
    [promo] = export.files["promotions.json"]["promotions"]
    for path in [*promo["images"]["slides"], promo["images"]["thumb"], promo["images"]["og"]]:
        assert (dist / path.lstrip("/")).is_file(), path
    assert promo["id"] == deal_id


@respx.mock
def test_the_next_runner_converts_no_slide_until_one_is_rendered_again(tmp_path, bucket, monkeypatch):
    """D115: the first build stores the converted images. The next empty runner downloads those,
    never a slide. New slides in the same folder (D66) and new settings are other images."""
    from escapadinha import site_data
    from escapadinha.website import astro, images

    pc = project(tmp_path / "pc")
    conn = pipeline.open_db(pc)
    deal, _ = db.get_deal(conn, approved_deal(pc, conn))
    pipeline.mirror_local_files(pc, conn)
    data = tmp_path / "data"
    site_data.export_site_data(pc, conn, data, now=NOW, new_links=False)
    first, _ = astro._promotion_images(pc, conn, data, tmp_path / "first")
    shutil.rmtree(pc.output_dir)

    def files(dist):
        return {p.relative_to(dist).as_posix(): p.read_bytes() for p in dist.rglob("*.*")}

    def build(name):
        """An empty machine: only the bucket has the slides and the images."""
        shutil.rmtree(pc.web_promos_dir)
        written, missing = astro._promotion_images(pc, conn, data, tmp_path / name)
        assert (written, missing) == (first, [])
        return files(tmp_path / name)

    convert, converted = images.write_promo_images, []
    monkeypatch.setattr(images, "write_promo_images", lambda *a: converted.append(a) or convert(*a))
    assert build("second") == files(tmp_path / "first") and not converted
    assert not pc.output_dir.exists()                   # and no slide came down

    rel = f"output/{pipeline.deal_rel(deal.output_path)}"
    Image.new("RGB", (1080, 1350), "#993366").save(tmp_path / "again.png")
    bucket.put(f"{rel}/slide_02.png", (tmp_path / "again.png").read_bytes())
    again = build("third")
    assert len(converted) == 1
    changed = {name.rsplit("/", 1)[1] for name, data in again.items() if data != files(tmp_path / "first")[name]}
    assert changed == {"slide_02.webp", "slide_02.jpg"}
    monkeypatch.setattr(images, "PROMO_ENCODING", (*images.PROMO_ENCODING, "another quality"))
    build("fourth")
    assert len(converted) == 2


@respx.mock
def test_a_download_that_was_cut_short_is_neither_uploaded_nor_published(tmp_path, bucket):
    """A killed run leaves `.<name>.part` behind (D115). It is no photo, no slide and no page."""
    from escapadinha import site_data
    from escapadinha.website import astro

    pc = project(tmp_path / "pc")
    conn = pipeline.open_db(pc)
    deal, _ = db.get_deal(conn, approved_deal(pc, conn))
    data, dist = tmp_path / "data", tmp_path / "dist"
    site_data.export_site_data(pc, conn, data, now=NOW, new_links=False)
    made = pipeline.promo_images(pc, deal)
    pc.photos_dir.mkdir(parents=True, exist_ok=True)
    for folder in (pc.photos_dir, Path(deal.output_path), made):
        (folder / ".half.jpg.part").write_bytes(b"half")
    pipeline.mirror_local_files(pc, conn)
    written, _ = astro._promotion_images(pc, conn, data, dist)
    assert written == len(list(made.glob("[!.]*")))
    assert not [name for name in (*bucket.list(""), *map(str, dist.rglob("*"))) if ".part" in name]


@respx.mock
def test_the_pcs_full_path_uploads_what_a_runner_will_need(home, bucket, monkeypatch):
    for name in ("CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID"):
        monkeypatch.delenv(name)
    home.photos_dir.mkdir(parents=True)
    (home.photos_dir / "LON.jpg").write_bytes(b"jpeg")
    mock_api()
    out = run_cli()
    assert "Path: full" in out and "1 local files uploaded" in out
    assert bucket.get("photos/LON.jpg") == b"jpeg" and bucket.list("db/")
