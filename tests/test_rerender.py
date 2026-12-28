"""The slides show the price the page shows (D66): a recheck that holds a small rise within the
tolerance (D53) moves the page to its own observation, and the full path renders the slides
again from that observation; an expiry moves both back to the price it was a promotion at."""

import json
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import respx
from PIL import Image

from escapadinha import i18n_pt as pt
from escapadinha import pipeline, site_data
from escapadinha.models import Post
from escapadinha.storage import db
from test_pipeline import ctx  # noqa: F401
from test_review import price_api
from test_website import approved_deal


LATER = date(2026, 12, 30)      # a found day no fixture observation has


class CapturingRenderer:
    """Stands in for Chromium: writes small real PNGs and keeps each view (and its price)."""
    prices: list[str] = []
    views: list = []

    def __init__(self, assets_dir, brand):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def render_deal(self, view, photo_path, out_dir: Path):
        CapturingRenderer.prices.append(view.price)
        CapturingRenderer.views.append(view)
        out_dir.mkdir(parents=True, exist_ok=True)
        for n in (1, 2, 3):
            Image.new("RGB", (108, 135), (200, 80, 60)).save(out_dir / f"slide_{n:02d}.png")


def site_deals(ctx, conn):
    return site_data.exported_deals(ctx, conn, db.utcnow())


def page_price(conn, deal_id) -> tuple[int, float]:
    """(obs, price) the page shows: promotions.json's `latest` while live, else the offer."""
    deal, obs = db.get_deal(conn, deal_id)
    shown = pipeline.shown_observation(conn, deal, obs)
    return shown.id, shown.price


@respx.mock
def test_a_held_rise_renders_the_slides_again_at_the_pages_price(ctx, monkeypatch):
    monkeypatch.setattr(pipeline, "SlideRenderer", CapturingRenderer)
    CapturingRenderer.prices, CapturingRenderer.views = [], []
    conn = pipeline.open_db(ctx)
    deal_id = approved_deal(ctx, conn)                     # 58 €, rendered from its observation
    assert pipeline.stale_renders(conn, site_deals(ctx, conn)) == []

    price_api(59)                                          # +1 €: held within the tolerance (D53)
    run_id = pipeline.run_collect(ctx, conn).run_id
    pipeline.run_recheck(ctx, conn, run_id)
    deal, obs = db.get_deal(conn, deal_id)
    assert deal.status == "approved" and deal.last_seen_price == 59
    latest_obs, latest_price = page_price(conn, deal_id)
    assert latest_obs != obs.id and latest_price == 59
    # The recheck's row was found a day later and has no baggage answer; the detected one has.
    conn.execute("UPDATE price_observations SET found_date = ?, with_baggage = NULL WHERE id = ?",
                 (LATER.isoformat(), latest_obs))
    conn.execute("UPDATE price_observations SET with_baggage = 0 WHERE id = ?", (obs.id,))
    conn.commit()
    # The mismatch the walk-through saw: slides of 58 € beside a page of 59 €.
    assert [d.id for d, _ in pipeline.stale_renders(conn, site_deals(ctx, conn))] == [deal_id]

    [(folder, _)] = pipeline.run_rerender_stale(ctx, conn, site_deals(ctx, conn))
    deal, _ = db.get_deal(conn, deal_id)
    assert deal.status == "approved"                       # a render never moves a status
    assert deal.rendered_observation_id == latest_obs and deal.output_path == str(folder)
    from escapadinha.website import deal_image_paths, deal_jpeg_paths
    version = f"/img/promos/{deal_id}/obs-{latest_obs}/"
    slides, thumb, social = deal_image_paths(ctx, deal)
    assert all(url.startswith(version) for url in [*slides, thumb, social, *deal_jpeg_paths(ctx, deal)])
    assert CapturingRenderer.prices == [pt.eur(59)]
    meta = json.loads((folder / "meta.json").read_text("utf-8"))
    assert (meta["observation_id"], meta["price"]) == (latest_obs, 59)
    assert pipeline.stale_renders(conn, site_deals(ctx, conn)) == []
    assert pipeline.run_rerender_stale(ctx, conn, site_deals(ctx, conn)) == []   # once only

    # D88: the newly verified fare does not inherit the original's baggage or find date.
    view = CapturingRenderer.views[-1]
    assert (view.observation_id, view.price) == (latest_obs, pt.eur(59))
    assert view.found_on == pt.numeric_date(LATER) != pt.numeric_date(obs.found_date)
    assert view.baggage_line is None and not view.new_low
    assert deal.checked_observation_id == latest_obs
    text = pipeline.text_view(ctx, conn, deal, obs)
    assert (text.observation_id, text.price, text.found_on, text.baggage_line) == (
        latest_obs, view.price, view.found_on, None)
    assert meta["detected_observation_id"] == obs.id

    # Expired, the page shows the price it was a promotion at again: so do the slides.
    db.record_recheck(conn, deal_id, valid=False, latest_price=80, reason="subiu", kind="gone")
    expired_obs, _ = page_price(conn, deal_id)
    assert expired_obs == obs.id
    [(_, again)] = pipeline.run_rerender_stale(ctx, conn, site_deals(ctx, conn))
    assert db.get_deal(conn, again.id)[0].rendered_observation_id == obs.id
    assert CapturingRenderer.prices[-1] == pt.eur(58)


@respx.mock
def test_a_later_observation_at_the_same_price_does_not_change_the_last_check(ctx, collection_clock):
    conn = pipeline.open_db(ctx)
    deal_id = approved_deal(ctx, conn)
    price_api(59)
    run = pipeline.run_collect(ctx, conn).run_id
    results = pipeline.run_recheck(ctx, conn, run)
    result = next(r for d, _, r in results if d.id == deal_id)
    deal, detected = db.get_deal(conn, deal_id)
    assert result.valid and result.observation_id == deal.checked_observation_id
    checked = db.get_observation(conn, result.observation_id)
    assert checked.price == 59 and checked.id != detected.id
    # A new lookup finds a ticket with the same price and dates. It has not
    # been used to check the deal, so it cannot change the site or caption.
    collection_clock(db.utcnow() + timedelta(minutes=3))
    run = db.start_run(conn, detected.source, scope="live_check")
    db.insert_observations(conn, run, [
        replace(checked, flight_number="9999", with_baggage=True, fetched_at=db.utcnow()),
    ])
    db.finish_run(conn, run, status="ok", n_requests=1, n_observations=1, error=None)
    [later] = db.observations_seen_since(conn, run)
    assert later.id != checked.id
    assert db.trip_observation_at(conn, detected, 59, checked_id=checked.id).id == checked.id
    assert pipeline.shown_observation(conn, deal, detected).id == checked.id
    assert pipeline.text_view(ctx, conn, deal, detected).observation_id == checked.id
    post = Post(1, deal.id, "instagram", db.utcnow(), "queued", db.utcnow())
    message = pipeline._message(ctx, conn, post, deal, detected)
    assert message.observation.id == checked.id
    assert message.price == pt.eur(checked.price)
    exported = site_data.build_export(ctx, conn, db.utcnow(), new_links=False)
    item = next(p for p in exported.files["promotions.json"]["promotions"] if p["id"] == deal_id)
    assert item["latest"] == site_data._offer(checked)
    # An old database only has the recheck time. Do not select a later ticket.
    assert pipeline.latest_seen(conn, replace(deal, checked_observation_id=None), detected).id == checked.id
    # A check that actually withdraws the trip must also clear the old receipt.
    db.record_recheck(conn, deal_id, valid=False, latest_price=None, reason="retirado", kind="gone")
    assert db.get_deal(conn, deal_id)[0].checked_observation_id is None


def test_a_deal_rendered_before_v21_counts_as_rendered_from_its_own_observation(ctx):
    """No `rendered_observation_id` (rendered before the column): its own observation, so a
    deal without a recheck price is not rendered again."""
    from test_review import rendered_deal
    import test_pipeline
    with respx.mock:
        conn = pipeline.open_db(ctx)
        deal_id = rendered_deal(ctx, conn)
        test_pipeline.mock_links()
    deal, obs = db.get_deal(conn, deal_id)
    assert deal.rendered_observation_id is None
    assert pipeline.stale_renders(conn, [(deal, obs)]) == []
