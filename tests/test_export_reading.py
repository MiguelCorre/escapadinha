"""Local-only guide PDFs respect the same review gate as Astro."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from zipfile import ZipFile

import pytest

from escapadinha import renderer
from escapadinha.config import Context


def reading_script():
    spec = spec_from_file_location("export_reading", Path(__file__).parents[1] / "scripts/export_reading.py")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_print_resources_only_come_from_the_selected_build(tmp_path):
    script = reading_script()
    origin = "https://example.org"
    site = tmp_path / "dist"
    site.mkdir()
    (site / "index.html").write_text("ok")
    (tmp_path / "outside.txt").write_text("ignored")
    assert script.local_file(site, origin + "/?v=1", origin) == site / "index.html"
    for path in ["/missing.css", "/%2E%2E/outside.txt", "/../outside.txt"]:
        assert script.local_file(site, origin + path, origin) is None
    assert script.local_file(site, "https://other.example/index.html", origin) is None
    assert script.local_file(site, "http://example.org/index.html", origin) is None


@pytest.mark.browser
def test_only_public_articles_are_printed_and_an_incomplete_build_keeps_the_old_zip(tmp_path, monkeypatch):
    script = reading_script()
    prepared = []                    # a machine without Chromium (CI, D64) gets it first
    install = renderer.ensure_browser
    monkeypatch.setattr(renderer, "ensure_browser", lambda: prepared.append(install()))
    ctx = Context(root=tmp_path)
    (tmp_path / "config.yaml").write_text((Context().root / "config.yaml").read_text("utf-8"), "utf-8")
    articles = tmp_path / "web/src/content/tips"
    articles.mkdir(parents=True)
    (articles / "publicado.mdx").write_text("---\nreviewed: true\n---\n", "utf-8")
    (articles / "rascunho.mdx").write_text("---\nreviewed: false\n---\n", "utf-8")
    site = tmp_path / "site"
    html = site / "dicas/publicado/index.html"
    html.parent.mkdir(parents=True)
    url = ctx.config.site.base_url.rstrip("/") + "/dicas/publicado/"
    public = (f'<!doctype html><link rel="canonical" href="{url}">'
              '<article data-reading><h1>Ponto Nómada</h1>'
              '<a href="#medidas">Medir a mala</a><div id="medidas" hidden>Calculadora</div>'
              '<footer><a class="reading-link" href="./">Artigo</a></footer></article>')
    html.write_text(public, "utf-8")
    output = tmp_path / "pdfs/viagem.zip"
    assert script.export(ctx, site, output) == 1
    assert len(prepared) == 1
    with ZipFile(output) as bundle:
        assert bundle.namelist() == ["dicas/publicado.pdf"]
        pdf = bundle.read("dicas/publicado.pdf")
        assert pdf.startswith(b"%PDF-")
        assert (url + "#medidas").encode() in pdf
        assert b"?formato=pdf" not in pdf
    previous = output.read_bytes()
    html.write_text('<meta name="robots" content="noindex">' + public, "utf-8")
    with pytest.raises(ValueError, match="draft"):
        script.export(ctx, site, output)
    assert output.read_bytes() == previous
    html.write_text(public.replace('id="medidas"', 'id="outro"'), "utf-8")
    with pytest.raises(ValueError, match="Unknown link target"):
        script.export(ctx, site, output)
    assert output.read_bytes() == previous
