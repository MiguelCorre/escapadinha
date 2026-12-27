"""Travelpayouts partner links API: turns brand URLs into tracked affiliate links.

Program terms (Aviasales 1.4) allow only the network's own promo tools, so posts use
links generated here for our Project (`trs`), never a hand-built `marker=` URL.
Limits: 100 requests/min per marker, at most 10 links per request.
"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx

API_URL = "https://api.travelpayouts.com/links/v1/create"
MAX_LINKS_PER_REQUEST = 10


def valid_partner_url(value: object) -> bool:
    if not isinstance(value, str) or not value.startswith("https://") or "\\" in value:
        return False
    try:
        url = urlsplit(value)
        return (bool(url.hostname) and url.username is None and url.port in (None, 443)
                and not any(c.isspace() or ord(c) < 32 for c in value))
    except ValueError:
        return False


class AffiliateError(RuntimeError):
    pass


@dataclass(frozen=True)
class PartnerLink:
    url: str                    # original brand URL
    partner_url: str | None     # tracked link, None when conversion failed
    error: str | None = None


class PartnerLinksClient:
    def __init__(self, token: str, *, marker: str, project_id: int, shorten: bool = True,
                 client: httpx.Client | None = None):
        if not token:
            raise AffiliateError("TRAVELPAYOUTS_TOKEN is not set (see .env.example)")
        if not marker or not marker.isdigit():
            raise AffiliateError("TRAVELPAYOUTS_MARKER must be your numeric partner id")
        self._client = client or httpx.Client(timeout=30)
        self._headers = {"X-Access-Token": token}
        self._marker, self._project_id, self._shorten = int(marker), project_id, shorten

    def create(self, links: list[tuple[str, str | None]]) -> dict[str, PartnerLink]:
        """Convert (url, sub_id) pairs; result keyed by original url."""
        results: dict[str, PartnerLink] = {}
        for start in range(0, len(links), MAX_LINKS_PER_REQUEST):
            batch = links[start:start + MAX_LINKS_PER_REQUEST]
            body = {
                "trs": self._project_id, "marker": self._marker, "shorten": self._shorten,
                "links": [{"url": url, **({"sub_id": sub_id} if sub_id else {})}
                          for url, sub_id in batch],
            }
            response = self._client.post(API_URL, json=body, headers=self._headers)
            if response.status_code == 401:
                raise AffiliateError("Partner links API: invalid token (HTTP 401)")
            try:
                payload = response.json() if response.content else {}
            except ValueError:
                raise AffiliateError(f"Partner links API HTTP {response.status_code}: invalid JSON") from None
            if not isinstance(payload, dict):
                raise AffiliateError("Partner links API: invalid response")
            if response.status_code != 200 or payload.get("code") != "success":
                raise AffiliateError(f"Partner links API HTTP {response.status_code}: "
                                     f"{payload.get('error') or payload.get('code') or 'unknown'}")
            result = payload.get("result")
            if not isinstance(result, dict) or not isinstance(result.get("links"), list):
                raise AffiliateError("Partner links API: missing links")
            requested = {url for url, _ in batch}
            for item in result["links"]:
                if (not isinstance(item, dict) or not isinstance(item.get("url"), str)
                        or item["url"] not in requested):
                    raise AffiliateError("Partner links API: unexpected original URL")
                ok = item.get("code") == "success" and valid_partner_url(item.get("partner_url"))
                results[item["url"]] = PartnerLink(
                    url=item["url"],
                    partner_url=item["partner_url"] if ok else None,
                    error=None if ok else str(item.get("message") or "conversion failed"),
                )
        return results
