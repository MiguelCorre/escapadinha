"""Independent, offline checks of the site's two Atom subscriptions."""
from __future__ import annotations

from dataclasses import dataclass
from xml.etree import ElementTree as ET

from escapadinha import i18n_pt

ATOM = "{http://www.w3.org/2005/Atom}"


@dataclass(frozen=True)
class Notice:
    origin: str
    url: str
    identity: str
    updated: str
    obs: int
    price: float
    previous: tuple[int, float] | None = None
    deal: int | None = None


def drops(base: str, routes: list[dict]) -> list[Notice]:
    notices = []
    for route in routes:
        drop = route.get("drop")
        if not drop or route["status"] != "active":
            continue
        current, previous = drop["current"], drop["previous"]
        obs, before = current["obs"], previous["obs"]
        notices.append(Notice(route["origin"], f"{base}{route['path']}?descida={obs}&anterior={before}#descida",
                              f"{base}/alertas/descidas.xml#obs-{obs}", drop["seen_at"], obs, current["price"],
                              previous=(before, previous["price"])))
    return sorted(notices, key=lambda n: (n.updated, n.obs), reverse=True)


def promotions(base: str, entries: list[dict]) -> list[Notice]:
    notices = []
    for p in entries:
        if not p["live"] or (p.get("promotion") and not p["promotion"]["lead"]):
            continue
        shown = p.get("latest") or p["offer"]
        url = base + p["path"]
        notices.append(Notice(p["route"].split("-")[0], url, url, p.get("approved_at") or p["detected_at"],
                              shown["obs"], shown["price"], deal=p["id"]))
    return sorted(notices, key=lambda n: (n.updated, n.deal), reverse=True)


def _amounts(entry: ET.Element, expected: Notice) -> bool:
    """Parse the *decoded* HTML too. A valid XML envelope can contain a misleading price."""
    try:
        html = ET.fromstring("<article>" + (entry.findtext(ATOM + "summary") or "") + "</article>")
    except ET.ParseError:
        return False
    if any(n.tag not in {"article", "p", "span"} for n in html.iter()):
        return False
    prices = [(n.get("data-obs"), (n.text or "").replace("\u00a0", " ")) for n in html.iter("span")]
    wanted = [(str(expected.obs), i18n_pt.eur(expected.price))]
    if expected.previous:
        obs, price = expected.previous
        wanted.append((str(obs), i18n_pt.eur(price)))
    title = (entry.findtext(ATOM + "title") or "").replace("\u00a0", " ")
    return (prices == wanted and "".join(html.itertext()).count("€") == len(wanted)
            and title.count("€") == 1 and f" {wanted[0][1]} " in title)


def problems(xml: str, base: str, path: str, expected: list[Notice]) -> list[tuple]:
    """Check all memberships, ids, links and both amounts in the published order."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return [("feed_xml", path)]
    self_links = root.findall(ATOM + "link[@rel='self']")
    if (root.tag != ATOM + "feed" or root.findtext(ATOM + "id") != base + path
            or [link.get("href") for link in self_links] != [base + path]):
        return [("feed_identity", path)]
    rows = root.findall(ATOM + "entry")
    if len(rows) != len(expected):
        return [("feed_count", path, len(rows), len(expected))]
    issues = []
    pn = "{" + base + "/ns/feed}"
    for row, item in zip(rows, expected, strict=True):
        attrs = {pn + "obs": str(item.obs)}
        if item.previous:
            attrs[pn + "previous-obs"] = str(item.previous[0])
        else:
            attrs[pn + "deal"] = str(item.deal)
        links = row.findall(ATOM + "link[@rel='alternate']")
        if (row.attrib != attrs or row.findtext(ATOM + "id") != item.identity
                or row.findtext(ATOM + "updated") != item.updated
                or [link.get("href") for link in links] != [item.url]):
            issues.append(("feed_entry", path, item.obs))
        if not _amounts(row, item):
            issues.append(("feed_price", path, item.obs))
    return issues
