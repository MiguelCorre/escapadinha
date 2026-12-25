from datetime import date

from escapadinha.collector import hotlist
from escapadinha.models import Route, RouteRules

NOV, DEC, JAN = date(2026, 11, 1), date(2026, 12, 1), date(2027, 1, 1)


def route(origin, destination, *, status="active", pax=None):
    return Route(origin, destination, destination, "europe", RouteRules(), status=status,
                 demand_pax_month=pax, demand_period="2026-06" if pax else None)


ROUTES = [route("LIS", "LON", pax=50_000), route("OPO", "PAR", pax=80_000), route("LIS", "MIL"),
          route("LIS", "BER", status="dormant")]
SEEN = [("LIS", "LON", "STN", 78), ("OPO", "PAR", "BVA", 151), ("LIS", "MIL", "BGY", 61),
        ("LIS", "MIL", "MXP", 9), ("LIS", "BER", "BER", 83), ("LIS", "LON", None, 5),
        ("LIS", "XXX", "XXX", 99)]


def test_pairs_are_active_routes_only_busiest_first():
    got = hotlist.pairs(ROUTES, SEEN)
    # demand rank first (OPO-PAR 80k, LIS-LON 50k), routes without a figure after, by offers seen
    assert [p.key for p in got] == [("OPO", "PAR", "BVA"), ("LIS", "LON", "STN"),
                                     ("LIS", "MIL", "BGY"), ("LIS", "MIL", "MXP")]
    assert all(p.route.status == "active" for p in got)   # the dormant route and the unknown one left


def shown(tasks):
    return [(g.origin, g.airports, m) for g, m in tasks]


def test_groups_share_an_origin_and_a_nights_range_up_to_the_size():
    short = RouteRules(min_nights=2, max_nights=4)
    extra = [Route("LIS", "ROM", "ROM", "europe", short), Route("LIS", "PSA", "PSA", "europe", short)]
    known = hotlist.pairs(ROUTES + extra, SEEN + [("LIS", "ROM", "CIA", 5), ("LIS", "PSA", "PSA", 500)])
    got = hotlist.groups(known, 2)
    assert [(g.origin, g.airports, g.rules.max_nights) for g in got] == [
        ("LIS", ("PSA", "CIA"), 4), ("LIS", ("STN", "BGY"), 10), ("LIS", ("MXP",), 10),
        ("OPO", ("BVA",), 10)]
    assert hotlist.groups(list(reversed(known)), 2) == got       # stable: the cursor keeps its meaning


def test_plan_asks_open_promotions_first_then_rotates_within_the_limit():
    known = hotlist.pairs(ROUTES, SEEN)
    months = (NOV, DEC, JAN)
    first = hotlist.plan(known, months=months, deal_trips=[("LIS", "MIL", "BGY", JAN)],
                         cursor=0, limit=3, size=2)
    # LIS has three pairs: LON/STN + MIL/BGY, then MIL/MXP
    assert shown(first.tasks) == [("LIS", ("STN", "BGY"), JAN), ("LIS", ("STN", "BGY"), NOV),
                                  ("LIS", ("STN", "BGY"), DEC)]
    assert (first.n_deal_tasks, first.cursor, first.n_pairs, first.n_groups) == (1, 2, 4, 3)
    assert first.describe() == "2 of 9 tasks in rotation (12 pair-months) + 1 for open promotions"
    second = hotlist.plan(known, months=months, deal_trips=[], cursor=first.cursor, limit=3, size=2)
    assert shown(second.tasks) == [("LIS", ("STN", "BGY"), JAN), ("LIS", ("MXP",), NOV),
                                   ("LIS", ("MXP",), DEC)]
    assert second.cursor == 5


def test_two_promotions_of_one_group_and_month_cost_one_request():
    known = hotlist.pairs(ROUTES, SEEN)
    got = hotlist.plan(known, months=(NOV,), limit=1, cursor=0, size=24,
                       deal_trips=[("LIS", "MIL", "BGY", NOV), ("LIS", "LON", "STN", NOV)])
    assert shown(got.tasks) == [("LIS", ("STN", "BGY", "MXP"), NOV)] and got.n_deal_tasks == 1


def test_rotation_wraps_around_and_skips_tasks_already_asked_for_promotions():
    known = hotlist.pairs(ROUTES, SEEN)
    got = hotlist.plan(known, months=(NOV,), deal_trips=[("LIS", "LON", "STN", NOV)],
                       cursor=3, limit=3, size=1)
    # cursor 3 of 4 groups: the last, then wrap to the first (already asked for the promotion:
    # skipped), then the second
    assert shown(got.tasks) == [("LIS", ("STN",), NOV), ("OPO", ("BVA",), NOV), ("LIS", ("BGY",), NOV)]
    assert got.cursor == 2


def test_unknown_trips_and_empty_inputs_are_harmless():
    known = hotlist.pairs(ROUTES, SEEN)
    got = hotlist.plan(known, months=(NOV,), deal_trips=[("LIS", "LON", None, NOV),
                                                          ("LIS", "ZZZ", "ZZZ", NOV)],
                       cursor=0, limit=1, size=24)
    assert got.n_deal_tasks == 0 and len(got.tasks) == 1
    empty = hotlist.plan([], months=(NOV,), deal_trips=[], cursor=5, limit=10, size=24)
    assert empty.tasks == () and empty.cursor == 0
    assert empty.describe() == "0 of 0 tasks in rotation (0 pair-months)"
