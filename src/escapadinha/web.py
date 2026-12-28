"""Local approval queue: `escapadinha review` serves this on 127.0.0.1 only.

Thin HTTP layer over pipeline.live_check / approve / reject / mark_published; every rule
lives in review.py and pipeline.py so the CLI and the page behave the same. Decisions are
written as review events (D26): applied at once with a local database, else listed as pending
until the next run applies them.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import timedelta

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from jinja2 import Environment, PackageLoader
from pydantic import BaseModel

from escapadinha import i18n_pt as pt
from escapadinha import outcomes, pipeline, review_events, review_snapshot
from escapadinha.presentation import seller_label
from escapadinha.config import Context
from escapadinha.models import Deal, Observation
from escapadinha.presentation import PhotoCredit, build_deal_view
from escapadinha.review import CONFIDENCE_PT, DECISION_PT, STATUS_PT, TABS, ReviewError, UnknownDeal
from escapadinha.storage import db

SLIDE_NAME = re.compile(r"^slide_\d{2}\.png$")


class Note(BaseModel):
    note: str | None = None


class Published(BaseModel):
    post_url: str | None = None


def pending_json(event: review_events.Event) -> dict:
    return {"id": event.id, "type": event.type, "type_pt": DECISION_PT[event.type],
            "actor": event.actor, "note": event.note, "post_url": event.post_url,
            "created_at": pt.lisbon_timestamp(event.created_at)}


def _rendered(ctx: Context, deal: Deal) -> tuple[str | None, list[str]]:
    """The caption and slide names of the deal's rendered folder (downloaded when a runner
    rendered it, D25)."""
    folder = pipeline.deal_folder(ctx, deal)
    if not folder or not folder.exists():
        return None, []
    caption = folder / "caption.txt"
    return (caption.read_text("utf-8") if caption.exists() else None,
            sorted(p.name for p in folder.glob("slide_*.png")))


def _seen_pt(deal: Deal, obs: Observation, source_label: str, survival: dict | None) -> dict:
    """The "Preço visto", "Aviasales" and "Histórico" rows in pt-PT: the exact found time
    (GraphQL, D43) with its age, Aviasales' second opinion (D46) and how often promotions like
    this queue item were gone within 24 h (D56)."""
    now = db.utcnow()
    found = obs.found_at
    return {
        "found_at_pt": pt.lisbon_timestamp(found) if found else None,
        "found_ago": pt.time_ago(found, now) if found else None,
        "found_fresh": bool(found) and now - found < timedelta(hours=2),
        "partner_offer_pt": (None if deal.partner_discount_pct is None else
                             f"oferta especial do Aviasales: −{round(deal.partner_discount_pct)}% "
                             f"face à média deles (visto a "
                             f"{pt.lisbon_timestamp(deal.partner_offer_at)})"),
        "survival_pt": survival and pt.survival_line(
            source_label, CONFIDENCE_PT.get(deal.confidence), survival["gone_24h_pct"],
            survival["days"], survival["n"]),
    }


def deal_json(ctx: Context, conn: sqlite3.Connection, deal: Deal, obs: Observation,
              pending: list[review_events.Event] = (),
              marks: dict[tuple[str, str | None], outcomes.Horizon] | None = None) -> dict:
    route = pipeline.route_for(ctx, conn, obs.route_key)
    view = build_deal_view(deal, obs, origin_city=ctx.config.origin_name(obs.origin),
                           destination_city=route.city_pt, photo=PhotoCredit.from_photo(None, None))
    caption, slides = _rendered(ctx, deal)
    baseline = review_snapshot.baseline_json(pipeline.baseline_range(conn, deal))
    survival = review_snapshot.survival_json(ctx, marks or {}, deal, obs)
    return {
        "id": deal.id,
        "status": deal.status,
        "status_pt": STATUS_PT.get(deal.status, deal.status),
        "headline": f"{view.origin_city} → {view.destination_headline}",
        "price": view.price,
        "dates": view.dates,
        "nights": view.nights,
        "airline": view.airline,
        "direct": view.direct,
        "arrival_airport": view.arrival_airport,
        "baggage": view.baggage_line,            # D43: null when unknown (no row)
        "gate": view.gate,
        # D47: the source the price (and the link) comes from, and other sources' newest price
        # of the same trip, in pt-PT, for the "Também visto" row.
        "source_label": view.source_label,
        "also_seen_pt": [f"{seller_label(a)} {pt.eur(a.price)}"
                         for a in pipeline.also_seen(conn, obs, db.utcnow())],
        "rule": deal.rule,
        "discount_pct": view.discount_pct,
        "typical_low": None if deal.baseline_median is None else pt.eur(deal.baseline_median),
        "baseline_days": deal.sample_size,
        # How solid the typical low is (D40): the snapshot's shape, plus its prices in pt-PT (the
        # page puts each on its observation's `data-obs`).
        "baseline": baseline and {**baseline, "lowest": pt.eur(baseline["lowest_eur"]),
                                  "highest": pt.eur(baseline["highest_eur"])},
        "confidence": deal.confidence,           # D44, with its pt-PT word for the card
        "confidence_pt": CONFIDENCE_PT.get(deal.confidence),
        "new_low": deal.new_low,
        "found_on": view.found_on,
        **_seen_pt(deal, obs, view.source_label, survival),
        "checked_at": view.checked_at,
        "last_checked_at": pt.lisbon_timestamp(deal.last_checked_at) if deal.last_checked_at else None,
        "last_seen_price": None if deal.last_seen_price is None else pt.eur(deal.last_seen_price),
        "expired_reason": deal.expired_reason,
        "review_note": deal.review_note,
        "affiliate_url": deal.affiliate_url,
        "affiliate_error": deal.affiliate_error,
        "caption": caption,
        "whatsapp_text": pipeline.whatsapp_for(deal, view),      # approved / published (D32)
        "slides": [f"/deals/{deal.id}/slides/{name}" for name in slides],
        "output_path": deal.output_path,
        "post_url": deal.post_url,
        "published_at": pt.lisbon_timestamp(deal.published_at) if deal.published_at else None,
        "pending": [pending_json(e) for e in pending if e.deal_id == deal.id],
    }


def create_app(ctx: Context, conn_factory=None) -> FastAPI:
    """`conn_factory` returns a fresh connection per request (SQLite objects are per-thread)."""
    connect = conn_factory or (lambda: pipeline.open_db(ctx))
    app = FastAPI(title="Escapadinha: fila de aprovação", docs_url=None, redoc_url=None)
    page = Environment(loader=PackageLoader("escapadinha", "templates"), autoescape=True)

    def with_conn(fn):
        conn: sqlite3.Connection = connect()
        try:
            return fn(conn)
        except UnknownDeal as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ReviewError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Deal não encontrado") from exc
        finally:
            conn.close()

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return page.get_template("review.html.j2").render(brand=ctx.config.brand)

    @app.get("/api/deals")
    def list_deals(tab: str = "queue") -> dict:
        if tab not in TABS:
            raise HTTPException(status_code=400, detail="Separador desconhecido")

        def run(conn):
            counts = {t: len(db.deals_with_status(conn, *s)) for t, s in TABS.items()}
            pending = pipeline.pending_decisions(ctx, conn)
            marks = pipeline.review_survival(ctx, conn, db.utcnow())
            deals = [deal_json(ctx, conn, d, o, pending, marks)
                     for d, o in db.deals_with_status(conn, *TABS[tab])]
            return {"tab": tab, "counts": counts, "deals": deals}
        return with_conn(run)

    @app.get("/deals/{deal_id}/slides/{name}")
    def slide(deal_id: int, name: str) -> FileResponse:
        if not SLIDE_NAME.match(name):
            raise HTTPException(status_code=404)
        deal, _ = with_conn(lambda conn: db.get_deal(conn, deal_id))
        folder = pipeline.deal_folder(ctx, deal)
        path = folder / name if folder else None
        if path is None or not path.is_file():
            raise HTTPException(status_code=404)
        return FileResponse(path, media_type="image/png")

    actor = review_events.local_actor("review-page")

    def action_result(conn, deal: Deal, check=None, decision: pipeline.ReviewResult | None = None) -> dict:
        _, obs = db.get_deal(conn, deal.id)
        out = {"deal": deal_json(ctx, conn, deal, obs, pipeline.pending_decisions(ctx, conn),
                                 pipeline.review_survival(ctx, conn, db.utcnow()))}
        if check is not None:
            out["check"] = {"valid": check.valid, "reason": check.reason,
                            "latest_price": None if check.latest_price is None
                            else pt.eur(check.latest_price)}
        if decision is not None:
            o = decision.outcome
            out["decision"] = {"event_id": decision.event.id,
                               "outcome": "pending" if o is None else o.outcome,
                               "reason": None if o is None else o.reason}
        return out

    def decided(conn, decision: pipeline.ReviewResult) -> dict:
        return action_result(conn, decision.deal, decision.check, decision)

    @app.post("/api/deals/{deal_id}/check")
    def check(deal_id: int) -> dict:
        return with_conn(lambda conn: action_result(conn, *pipeline.live_check(ctx, conn, deal_id)))

    @app.post("/api/deals/{deal_id}/approve")
    def approve(deal_id: int, body: Note) -> dict:
        return with_conn(lambda conn: decided(
            conn, pipeline.approve(ctx, conn, deal_id, body.note, actor=actor)))

    @app.post("/api/deals/{deal_id}/reject")
    def reject(deal_id: int, body: Note) -> dict:
        return with_conn(lambda conn: decided(
            conn, pipeline.reject(ctx, conn, deal_id, body.note, actor=actor)))

    @app.post("/api/deals/{deal_id}/published")
    def published(deal_id: int, body: Published) -> dict:
        return with_conn(lambda conn: decided(
            conn, pipeline.mark_published(ctx, conn, deal_id, body.post_url, actor=actor)))

    return app
