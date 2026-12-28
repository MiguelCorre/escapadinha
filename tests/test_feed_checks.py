"""Only the actual prices and links of the matching site build may leave via Atom."""
from html import escape

from escapadinha.website import feeds

BASE = "https://example.test"
STAMP = "2026-12-27T00:19:21Z"


def document(path, body):
    return f"""<feed xmlns="http://www.w3.org/2005/Atom" xmlns:pn="{BASE}/ns/feed">
      <id>{BASE}{path}</id><link rel="self" href="{BASE}{path}"/>{body}</feed>"""


def test_drop_notice_checks_both_prices_the_entry_id_and_the_destination():
    route = {"origin": "LIS", "path": "/voos/lisboa-londres/", "status": "active",
             "drop": {"current": {"obs": 4, "price": 57.96}, "previous": {"obs": 2, "price": 70},
                      "seen_at": STAMP}}
    path = "/partidas/lisboa/descidas.xml"
    asleep = {**route, "origin": "OPO", "status": "dormant"}
    notices = feeds.drops(BASE, [route, asleep, {**asleep, "status": "active", "drop": None}])
    [item] = notices
    assert item.origin == "LIS"
    amounts = '<p>Agora <span data-obs="4">57,96 €</span>, antes <span data-obs="2">70 €</span>.</p>'
    xml = document(path, f"""<entry pn:obs="4" pn:previous-obs="2">
        <id>{BASE}/alertas/descidas.xml#obs-4</id>
        <title>Lisboa → Londres · Baixou para 57,96 € ida e volta</title>
        <updated>{STAMP}</updated>
        <link rel="alternate" href="{BASE}/voos/lisboa-londres/?descida=4&amp;anterior=2#descida"/>
        <summary type="html">{escape(amounts)}</summary></entry>""")
    assert not feeds.problems(xml, BASE, path, notices)
    for old, new, why in [
        ("obs-4", "obs-7", "feed_entry"), (STAMP, "2026-12-27T00:19:22Z", "feed_entry"), ("anterior=2", "anterior=3", "feed_entry"),
        ("previous-obs", "deal", "feed_entry"), ("#descida", "#datas", "feed_entry"),
        ("57,96", "157,96", "feed_price"), ("70 €", "71 €", "feed_price"),
        ("&quot;2&quot;", "&quot;3&quot;", "feed_price"), ("</feed>", "", "feed_xml"),
    ]:
        assert feeds.problems(xml.replace(old, new, 1), BASE, path, notices)[0][0] == why
    assert feeds.problems(xml, BASE, path, [])[0][0] == "feed_count"
    # An amount with no observation behind it, in the text or in the title.
    for old, new in [("&lt;/span&gt;.", "&lt;/span&gt;, ou 40 €."), ("volta</title>", "volta, era 70 €</title>")]:
        assert xml.count(old) == 1
        assert feeds.problems(xml.replace(old, new), BASE, path, notices)[0][0] == "feed_price"


def test_only_the_live_lead_appears_at_its_rechecked_price():
    p = {"id": 8, "promotion": {"lead": True}, "route": "OPO-PAR", "path": "/promos/8-porto-paris/",
         "live": True, "offer": {"obs": 2, "price": 58}, "latest": {"obs": 9, "price": 59},
         "approved_at": STAMP}
    notices = feeds.promotions(BASE, [p, {**p, "promotion": {"lead": False}}, {**p, "live": False}])
    [item] = notices
    path = "/promos/feed.xml"
    assert item.url == item.identity == BASE + p["path"]
    assert item.origin == "OPO"
    amount = '<p>Voos por <span data-obs="9">59 €</span></p>'
    xml = document(path, f"""<entry pn:obs="9" pn:deal="8">
       <id>{item.url}</id><title>Porto → Paris por 59 € ida e volta</title>
       <updated>{STAMP}</updated><link rel="alternate" href="{item.url}"/>
       <summary type="html">{escape(amount)}</summary></entry>""")
    assert not feeds.problems(xml, BASE, path, notices)
    assert feeds.problems(xml.replace("59", "58"), BASE, path, notices)[0][0] == "feed_price"
    assert feeds.problems(xml, BASE, "/other.xml", notices)[0][0] == "feed_identity"
    [unchecked] = feeds.promotions(BASE, [{**p, "latest": None}])       # not rechecked yet: as found
    assert (unchecked.obs, unchecked.price) == (2, 58)
