"""An Aviasales day can open a fresh search only through the partner links API."""
import json
from dataclasses import replace
from datetime import timedelta

import httpx
import pytest
import respx

from escapadinha import pipeline, site_data
from escapadinha.affiliate import API_URL
from escapadinha.collector.travelpayouts import DEFAULT_BOOKING_BASE, calendar_search_matches
from escapadinha.storage import db
from test_pipeline import ctx, mock_links  # noqa: F401
from test_traceability import offer, store_run


def ticket(dest="LON", amount=56, offset=10):
    o = offer("LIS", dest, amount, dep=db.utcnow().date() + timedelta(days=offset), found_ago=0)
    return replace(o, deep_link=(
        f"{DEFAULT_BOOKING_BASE}/search/LIS{o.departure_date:%d%m}{dest}{o.return_date:%d%m}1"
        f"?search_date={o.found_date:%d%m%Y}&expected_price_currency=eur&expected_price={amount}"
    ))


@pytest.mark.parametrize(("old", "new"), [
    ("LIS", "OPO"), ("LON", "PAR"), ("1?", "2?"), ("https:", "http:"),
    ("aviasales.pt", "example.org"), ("price=56", "price=55"), ("=eur", "=GBP"),
    ("price=56", "price=56&expected_price=56"), ("price=56", "price=NaN"),
    ("price=56", "price=56#other"), ("search_date=", "unknown="),
])
def test_mismatching_market_trip_party_or_amount(old, new):
    o = ticket()
    assert calendar_search_matches(o, DEFAULT_BOOKING_BASE)
    assert not calendar_search_matches(replace(o, deep_link=o.deep_link.replace(old, new)), DEFAULT_BOOKING_BASE)


def test_search_for_an_alternative_airport_requires_a_known_route_and_the_same_arrival():
    original = ticket("DXB")
    shj = replace(original, destination_airport="SHJ", deep_link=original.deep_link.replace("DXB", "SHJ"))
    assert calendar_search_matches(shj, DEFAULT_BOOKING_BASE)
    for wrong in (replace(shj, destination_airport="DXB"), replace(shj, destination="LON"),
                  replace(shj, destination_airport="CDG", deep_link=shj.deep_link.replace("SHJ", "CDG"))):
        assert not calendar_search_matches(wrong, DEFAULT_BOOKING_BASE)


def test_missing_or_different_sources_and_dates():
    o = ticket()
    for change in (dict(departure_date=o.departure_date + timedelta(days=1)),
                   dict(return_date=o.return_date + timedelta(days=1)),
                   dict(deep_link=None), dict(found_date=None), dict(currency="GBP"),
                   dict(source="ryanair"), dict(found_date=o.found_date - timedelta(days=370))):
        assert not calendar_search_matches(replace(o, **change), DEFAULT_BOOKING_BASE)


@respx.mock
def test_existing_links_first_then_route_minima_and_total_budget(ctx):  # noqa: F811
    links = mock_links()
    conn = pipeline.open_db(ctx)
    ctx.config.site.max_new_links_per_build = 4
    ctx.config.site.max_new_calendar_links_per_run = 2
    run = store_run(conn, [ticket(), ticket(amount=57, offset=11), ticket("BCN", 120), ticket("ROM", 100)])
    offers = db.observations_seen_since(conn, run)
    ids = {o.price: o.id for o in offers}
    project = ctx.config.affiliate.project_for("website")
    stored = "https://aviasales.tpo.lu/previous"
    db.save_partner_links(conn, project, {ids[120]: (stored, None)})

    def convert(create=True):
        return pipeline.calendar_partner_links(ctx, conn, offers, set(), db.utcnow(), create=create)

    assert convert(False) == {ids[120]: stored}
    assert not links.called
    got = convert()
    assert set(got) == {ids[120], ids[56], ids[100]}
    assert got[ids[56]].endswith(f"site-calendar-{ids[56]}")
    assert got[ids[120]] == stored
    assert pipeline.link_budget(ctx, conn) == 2
    pipeline._spend_link_budget(conn, 1)
    assert convert() == got and links.call_count == 1
    assert pipeline.link_budget(ctx, conn) == 1
    store_run(conn, offers)
    pipeline._spend_link_budget(conn, 4)
    assert convert() == got
    store_run(conn, offers)
    assert set(convert()) == set(ids.values()) and links.call_count == 2


@respx.mock
def test_failure_spends_budget_once_and_low_price_never_retried_here(ctx):  # noqa: F811
    response = respx.post(API_URL).mock(return_value=httpx.Response(502, text="gateway"))
    conn = pipeline.open_db(ctx)
    run = store_run(conn, [ticket(), ticket("BCN", 70)])
    offers = list(db.observations_seen_since(conn, run))
    before = pipeline.link_budget(ctx, conn)
    for _ in range(2):
        assert pipeline.calendar_partner_links(ctx, conn, offers, {offers[1].id}, db.utcnow(), create=True) == {}
    assert response.call_count == 1
    assert len(json.loads(response.calls[0].request.content)["links"]) == 1
    assert pipeline.link_budget(ctx, conn) == before - 1


@respx.mock
def test_only_the_matching_observation_is_exported_and_fixture_is_anonymous(ctx):  # noqa: F811
    links = mock_links()
    conn = pipeline.open_db(ctx)
    broken = replace(ticket(amount=57, offset=11), price=58)
    store_run(conn, [ticket(), broken])
    export = site_data.build_export(ctx, conn, new_links=True)
    assert links.call_count == 1

    def days(output):
        return next(r for r in output.files["routes.json"]["routes"] if r["key"] == "LIS-LON")["calendar"]

    good, bad = days(export)
    assert good["partner_link"].endswith(f"site-calendar-{good['obs']}")
    assert "partner_link" not in bad and "airline_link" not in good
    assert days(site_data.build_export(ctx, conn, new_links=False)) == [good, bad]
    assert links.call_count == 1
    assert days(site_data.anonymize(export))[0]["partner_link"].startswith(site_data.FIXTURE_LINK)
