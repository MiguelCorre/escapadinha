"""Make one A5 PDF per public article from a *local*, complete Astro build.

uv run python scripts/export_reading.py --site web/dist --output output/pdf/guias-de-bolso.zip

Uses the site's own print rules, no second copy of the text or the affiliate markup.
No HTTP server, browser scripts, live requests, database, credentials or uploads.
"""
from __future__ import annotations

import argparse
import mimetypes
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import unquote, urlsplit
from zipfile import ZIP_DEFLATED, ZipFile

from playwright.sync_api import Page, Route, sync_playwright

from escapadinha import articles, renderer
from escapadinha.config import Context

SECTIONS = {"itineraries": "roteiros", "tips": "dicas"}
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css",
         ".woff2": "font/woff2", ".webp": "image/webp", ".avif": "image/avif"}


def local_file(site: Path, url: str, origin: str) -> Path | None:
    address = urlsplit(url)
    if f"{address.scheme}://{address.netloc}" != origin:
        return None
    path = (site / unquote(address.path).lstrip("/")).resolve()
    if path.is_dir():
        path = (path / "index.html").resolve()
    return path if path.is_relative_to(site) and path.is_file() else None


def render(page: Page, url: str) -> bytes:
    # Give the paper copy its own local URL. Chromium otherwise writes a dead
    # PDF destination for an absolute link to an interactive section of this page.
    page.goto(url + "?formato=pdf", wait_until="load")
    page.evaluate("document.fonts.ready")
    if (page.locator("html[data-fixture], meta[name='robots'][content*='noindex']").count()
            or page.locator("article[data-reading] footer .reading-link").count() != 1
            or page.locator("link[rel=canonical]").get_attribute("href") != url):
        raise ValueError(f"{url} is missing, a draft, a fixture or from another site")
    if page.locator("[data-reading] img").evaluate_all(
            "imgs => imgs.some(i => !i.complete || i.naturalWidth === 0)"):
        raise ValueError(f"Missing illustration for {url}")
    missing = page.locator('[data-reading] a[href^="#"]').evaluate_all(
        """(links, canonical) => {
          const missing = [];
          for (const link of links) {
            if (!link.getClientRects().length) continue;
            const target = document.getElementById(decodeURIComponent(link.hash.slice(1)));
            if (!target) missing.push(link.hash);
            else if (!target.getClientRects().length) link.href = canonical + link.hash;
          }
          return missing;
        }""", url)
    if missing:
        raise ValueError(f"Unknown link target in {url}: {missing}")
    return page.pdf(format="A5", print_background=True, tagged=True, outline=True)


def export(ctx: Context, site: Path, output: Path) -> int:
    origin = ctx.config.site.base_url.rstrip("/")
    items = articles.published(ctx.root / "web", fixture=False)
    if not items or not site.is_dir() or output.suffix.lower() != ".zip":
        raise ValueError("Expected reviewed articles, a complete site folder and a .zip output")
    site = site.resolve()
    missing: list[str] = []

    def serve(route: Route) -> None:
        path = local_file(site, route.request.url, origin)
        if path is None:
            missing.append(urlsplit(route.request.url).path)
            route.abort()
            return
        mime = TYPES.get(path.suffix) or mimetypes.guess_type(str(path))[0]
        route.fulfill(path=path, content_type=mime or "application/octet-stream")

    output.parent.mkdir(exist_ok=True, parents=True)
    renderer.ensure_browser()
    with TemporaryDirectory(dir=output.parent) as tmp, sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(java_script_enabled=False, service_workers="block",
                                    locale="pt-PT", timezone_id="Europe/Lisbon", color_scheme="light")
            page.route("**/*", serve)
            page.emulate_media(media="print")
            archive = Path(tmp) / output.name
            with ZipFile(archive, "w", compression=ZIP_DEFLATED) as bundle:
                for article in items:
                    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", article.slug):
                        raise ValueError(f"Invalid slug: {article.slug}")
                    key = f"{SECTIONS[article.kind]}/{article.slug}"
                    content = render(page, f"{origin}/{key}/")
                    if missing:
                        raise ValueError(f"Incomplete local build for {key}: {missing}")
                    bundle.writestr(f"{key}.pdf", content)
            archive.replace(output)
        finally:
            browser.close()
    return len(items)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", type=Path, required=True, help="Local build including images")
    parser.add_argument("--output", type=Path, required=True, help="ZIP file to create or replace")
    args = parser.parse_args()
    count = export(Context(), args.site, args.output)
    print(f"{count} PDFs em {args.output}")
