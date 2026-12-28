"""Audit the assembled site and the references behind its individual fares offline."""

import json
from datetime import date
from urllib.parse import urlsplit

from escapadinha import pipeline, price_drops, site_data
from escapadinha.storage import db
from escapadinha.website.verify import SiteAudit, _week_choice, audit
from test_price_drops import CURRENT, PRIOR

BASE = "https://example.test"
STAMP = "2026-12-27T00:19:21Z"


def test_check_an_assembled_site_with_two_fares_and_a_real_sales_link(project, tmp_path):
    conn = pipeline.open_db(project)
    run = db.start_run(conn, CURRENT.source)
    db.insert_observations(conn, run, [CURRENT, PRIOR[1]])
    now, previous = sorted(db.observations_seen_since(conn, run), key=lambda o: o.price)
    drop = site_data._price_drop(price_drops.Drop(now, previous, 3))
    day = site_data._calendar_day(now, True)
    site, data = tmp_path / "dist", tmp_path / "export"
    (site / "voos").mkdir(parents=True)
    data.mkdir()
    home = (f'<h1>Partidas</h1><a href="/voos/?q=1#datas">Datas</a>'
            f'<p data-collected-at="{STAMP}">Recolha</p>')
    (site / "index.html").write_text(home, "utf-8")
    (site / "voos/index.html").write_text('<h1 id="datas">Calendário</h1><a href="../">Início</a>', "utf-8")
    meta = {"files": {"routes": "routes.json", "promotions": "promos.json", "low_prices": {}},
            "base_url": BASE, "run": {"finished_at": STAMP}, "detector": {"max_unchecked_hours": 6}}
    (data / "meta.json").write_text(json.dumps(meta))
    (data / "promos.json").write_text('{"promotions":[]}')
    route = {"key": now.route_key, "path": "/voos/", "calendar": [day], "drop": drop}

    def check():
        (data / "routes.json").write_text(json.dumps({"routes": [route]}))
        return audit(site, data, conn)

    result = check()
    assert result["issues"] == []
    # The pages carry the collection time exactly when the export says how long a price stays current.
    for hours, stamp, issues in [(6, "", ["collection_mismatch"]), (None, "", [])]:
        (site / "index.html").write_text(f'<h1>Partidas</h1><a href="/voos/#datas">Datas</a>{stamp}', "utf-8")
        (data / "meta.json").write_text(json.dumps({**meta, "detector": {"max_unchecked_hours": hours}}))
        assert [issue[0] for issue in check()["issues"]] == issues
    (site / "index.html").write_text(home, "utf-8")
    (data / "meta.json").write_text(json.dumps(meta))
    assert result["stats"]["checked_references"] == result["stats"]["fare_references"] == 3
    assert result["stats"]["anchors"] == 1
    assert result["stats"]["direct_links"] == 2

    # A tag can still contain a valid observation id while showing the wrong
    # fare, time, baggage or link. Check each of these independently.
    day["price"] += 0.01
    day["baggage"] = True
    day["times"] = ["00:00", "00:00"]
    day["airline_link"] += "&originIata=XXX"
    drop["percent"] += 1
    assert {issue[0] for issue in check()["issues"]} == {
        "fare_mismatch", "booking_mismatch", "fare_details", "clocks_mismatch", "invalid_drop"}


def test_explorer_files_keep_the_same_origin_version_and_exact_calendar(tmp_path):
    day = {"dep": "2027-01-03", "ret": "2027-01-07", "obs": 7, "price": 59.98, "stops": 0,
           "times": ["10:00", "15:45"], "arrival_airport": "BVA"}
    route = {"key": "OPO-PAR", "path": "/voos/porto-paris/", "city": "Paris"}
    routes = [{**route, "status": "active", "origin": "OPO", "calendar": [{**day, "baggage": False}]}]
    prices = {"origin": "OPO", "generated_at": STAMP, "rows": [[7, "PAR", 59.98]]}
    file = tmp_path / "explorar/dados/OPO.json"
    file.parent.mkdir(parents=True)

    def run():
        check = SiteAudit(tmp_path, BASE)
        check.explorer("OPO", STAMP, prices, routes)
        return check

    assert run().issues == [["explorer_unreadable", "OPO"]]
    file.write_text("[]")
    assert run().issues == [["explorer_invalid", "OPO"]]
    output = {**prices, "places": {"origin": "OPO"}, "calendar": [{**route, "days": [day]}]}
    file.write_text(json.dumps(output))
    assert not run().issues and run().stats["explorer_dates"] == 1
    for changed, issue in [
        ({"places": {"origin": "LIS"}}, "explorer_origin"),
        ({"generated_at": "2026-12-27T00:21:55Z"}, "explorer_generation"),
        ({"rows": []}, "explorer_prices"),
        ({"calendar": []}, "explorer_routes"),
    ]:
        file.write_text(json.dumps({**output, **changed}))
        assert run().issues == [[issue, "OPO"]]
    for change in ({"arrival_airport": "CDG"}, {"price": 59.99}, {"times": None}, {"obs": 8}):
        wrong = {**route, "days": [{**day, **change}]}
        file.write_text(json.dumps({**output, "calendar": [wrong]}))
        assert run().issues == [["explorer_calendar", "OPO-PAR"]]


def test_missing_targets_anchors_and_mixed_builds_do_not_pass(tmp_path):
    (tmp_path / "index.html").write_text(
        '<h1 id="x">A</h1><h1 id="x">B</h1>'
        '<img src="/missing.webp"><a href="#y">Calendário</a>'
        '<div hidden><a data-week-link>Ver no calendário</a></div>'
        '<a href="http://example.test/" target="_blank">Mais</a>'
        '<img alt="" srcset="/a.webp 1x, /b.webp 2x">'
        '<p data-collected-at="2026-12-26T10:00:00Z">Outro dia</p>'
        '<a href="https://elsewhere.test/">Fora</a>', "utf-8")
    check = SiteAudit(tmp_path, BASE)
    check.pages(STAMP)
    assert check.stats["outbound_links"] == 1
    assert {issue[0] for issue in check.issues} == {
        "duplicate_id", "missing_alt", "missing_href", "headings", "new_window", "unsafe_scheme",
        "collection_mismatch", "missing_target", "missing_fragment"}
    assert {i[-1] for i in check.issues if i[0] == "missing_target"} == {
        "/missing.webp", "/a.webp", "/b.webp"}


def test_missing_transport_is_listed_for_research_without_suggesting_a_wrong_airport(tmp_path):
    check = SiteAudit(tmp_path, BASE)
    for obs in (1, 2):
        day = {"obs": obs, "dep": "2027-01-03", "ret": "2027-01-05", "price": 28,
               "arrival_airport": "SDU"}
        cell = {"data-dep": day["dep"], "data-ret": day["ret"], "data-value": "28 €",
                "data-fare": "28", "data-arrival": "SDU", "data-more": "SDU", "aria-label": "SDU"}
        check.selections["/voos/lisboa-rio/", str(obs)] = cell
        check.selection("/voos/lisboa-rio/", day, {})
    assert check.transfer_gaps == {("/voos/lisboa-rio/", "SDU"): 2}
    assert check.issues == []


def test_calendar_audit_checks_the_airport_not_just_a_valid_fragment(tmp_path):
    day = {"obs": 91, "dep": "2027-01-03", "ret": "2027-01-05", "price": 28.5,
           "arrival_airport": "STN", "airline_link": "https://example.test/flight"}
    label = "Stansted (STN) · longe do centro"
    airports = {"STN": {"name": "Stansted", "remote": True}}
    page = (
        '<h1>London</h1><p id="chegar-STN" data-transport="STN"></p><p id="chegar-LTN"></p>'
        '<input type="radio" data-id="91" data-dep="2027-01-03" data-ret="2027-01-05" '
        'data-fare="28.5" data-arrival="STN" '
        f'data-value="28,50&nbsp;€" aria-label="{label}" data-more="Chegada a {label}" '
        'data-transfer-ref="#chegar-STN" data-airline-link="https://example.test/flight">'
    )

    def report(html):
        (tmp_path / "index.html").write_text(html, "utf-8")
        check = SiteAudit(tmp_path, BASE)
        check.pages(None)
        check.selection("/", day, airports)
        return check

    ok = report(page)
    assert ok.issues == []
    assert ok.stats["budget_prices"] == 1
    assert report(page.replace('data-fare="28.5"', 'data-fare="28.5" data-week-id="8"')).issues == [
        ["selection_week", "/", 91]]
    for changed in [page.replace('data-arrival="STN"', 'data-arrival="LTN"'),
                    page.replace('data-fare="28.5"', 'data-fare="280.5"'),
                    page.replace('data-fare="28.5"', '')]:
        assert report(changed).issues == [["selection_budget", "/", 91]]
    assert ok.stats["remote_arrivals"] == ok.stats["named_arrivals"] == ok.stats["transport_links"] == 1
    broken = report(page.replace("#chegar-STN", "#chegar-LTN").replace("Stansted", "Luton")
                    .replace("01-05", "01-06").replace("28,50", "27,50").replace("/flight", "/other"))
    assert {problem[0] for problem in broken.issues} == {
        "selection_airport", "selection_transport", "selection_price", "selection_dates", "selection_seller"}
    assert report(page.replace('data-id="91"', 'data-id="92"')).issues == [["selection_missing", "/", 91]]


def test_weekly_comparison_does_not_discount_a_different_product(tmp_path):
    a = {"obs": 4, "price": 82.40, "dep": "2027-01-03", "ret": "2027-01-06", "airline": "FR",
         "arrival_airport": "BVA", "baggage": False, "times": ["14:00", "09:30"], "stops": 0,
         "airline_link": "https://example.test/flight"}
    before = {**a, "obs": 7, "price": 61.99, "dep": "2026-12-27", "ret": "2026-12-30"}
    after = {**a, "obs": 3, "price": 61.99, "dep": "2027-01-10", "ret": "2027-01-13"}
    def pick(*options):
        return _week_choice(a, {date.fromisoformat(d["dep"]): d for d in options})
    assert pick(before, after) == ("3", "24")  # equal price, prefer the later week
    assert pick(before, {**after, "price": 62}) == ("7", "24")
    for changed in ({"ret": "2027-01-14"}, {"stops": 1}, {"times": ["14:01", "09:30"]},
                    {"baggage": None}, {"arrival_airport": "ORY"}, {"price": 74.17}):
        assert pick({**after, **changed}) == (None, None)

    check = SiteAudit(tmp_path, BASE)
    cell = {"data-dep": a["dep"], "data-ret": a["ret"], "data-value": "82,40 €",
            "data-fare": "82.4", "data-arrival": "BVA", "data-airline-link": a["airline_link"],
            "aria-label": "BVA", "data-more": "BVA", "data-week-id": "3", "data-week-percent": "24"}
    for diff in ({}, {"data-week-percent": "25"}, {"data-week-id": "7"}):
        check.selections["/", "4"] = {**cell, **diff}
        check.selection("/", a, {}, alternative=pick(before, after))
    assert check.stats["alternative_weeks"] == 1
    assert check.issues == [["selection_week", "/", 4]] * 2


def test_anchor_alone_does_not_prove_a_calendar_link_points_to_the_right_flights(tmp_path):
    check = SiteAudit(tmp_path, BASE)
    path = "/voos/lisboa-londres/"
    for query in ("ida=2027-01-03&volta=2027-01-05#mes-2027-01",
                  "ida=2027-01-03&volta=2027-01-06#mes-2027-01",
                  "ida=2027-01-03&volta=2027-01-05#mes-2027-02",
                  "ida=2027-01-03&ida=2027-01-04&volta=2027-01-05#mes-2027-01", "volta=2027-01-05"):
        check.link("/", path + "?" + query)
    check.ids[path] = {"mes-2027-01", "mes-2027-02"}
    check.routes([{"key": "LIS-LON", "path": path, "calendar": [
        {"dep": "2027-01-03", "ret": "2027-01-05", "price": 42, "obs": 56}]}])
    assert check.stats["dated_links"] == 5
    assert [i[0] for i in check.issues] == ["trip_mismatch"] * 4


def test_reference_chart_checks_dates_timestamps_prices_and_the_minimum(project, tmp_path):
    from dataclasses import replace
    from test_price_drops import NOW, find
    conn = pipeline.open_db(project)
    run = db.start_run(conn, CURRENT.source)
    db.insert_observations(conn, run, [CURRENT, *PRIOR])
    quotes = sorted(db.observations_seen_since(conn, run), key=lambda o: o.price)
    current, *past = quotes
    [hit] = find(past, current=replace(current, found_date=NOW.date()))
    item = site_data._price_drop(hit)
    check = SiteAudit(tmp_path, BASE, conn)
    check.reference_week("LIS-LON", item, current, NOW)
    assert check.issues == []
    assert check.stats["daily_quotes"] == 3 and check.stats["days_without_quote"] == 4
    item["week"][0]["quote"]["seen_at"] = item["seen_at"]
    item["week"][0]["quote"]["price"] = 1
    check.reference_week("LIS-LON", item, current, NOW)
    assert {i[0] for i in check.issues} == {"reference_sighting", "reference_week", "fare_mismatch"}


def test_a_link_to_another_host_or_with_the_return_missing_fails_without_a_db(tmp_path):
    check = SiteAudit(tmp_path, BASE)
    day = site_data._calendar_day(CURRENT, True)
    link = day["airline_link"]
    check.fare(CURRENT.route_key, day, link)
    assert not check.issues
    check.fare(CURRENT.route_key, day, link.replace(urlsplit(link).netloc, "example.test"))
    check.fare(CURRENT.route_key, day, link.replace("dateIn=", "other="))
    check.promotions([{"id": 8, "route": CURRENT.route_key, "live": False,
                       "offer": site_data._offer(CURRENT), "booking_link": link}])
    assert [i[0] for i in check.issues] == ["booking_mismatch", "booking_mismatch", "expired_link"]
