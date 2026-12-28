"""Destination photos on the site (D79): the contract's paths, the site's own version of each
photo (made once, kept under `photos-web/`), the build's derivatives, and what a missing or broken
photo does: a placeholder and a line in the build's report, never a stopped build."""

import json
import shutil
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import pytest
from botocore.exceptions import ClientError
from PIL import Image

from escapadinha import pipeline
from escapadinha.config import Context
from escapadinha.models import Photo
from escapadinha.storage import db
from escapadinha.storage.objects import LocalObjectStore
from escapadinha.website import astro, destination_image_paths, images
from test_pipeline import ctx  # noqa: F401

NOW = datetime(2026, 10, 24, 12, 0, tzinfo=timezone.utc)


def picture(path: Path, colour: str = "#336699", size: tuple[int, int] = (1280, 960)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, colour).save(path, "JPEG")
    return path


def rome(source_url: str = "https://pixabay.com/p-1/") -> Photo:
    return Photo("ROM", "ROM.jpg", "pixabay", source_url, "Ana", "https://pixabay.com/users/ana-1/",
                 "Pixabay", NOW)


@pytest.fixture
def conn(ctx):  # noqa: F811
    conn = pipeline.open_db(ctx)
    db.upsert_photo(conn, rome())
    yield conn
    conn.close()


def contract(folder: Path, *destinations: dict) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "destinations.json").write_text(json.dumps({"destinations": list(destinations)}), "utf-8")
    return folder


def destination(code: str, slug: str) -> dict:
    return {"code": code, "photo": {"images": destination_image_paths(slug)}}


def test_the_paths_follow_the_hub_slug():
    assert destination_image_paths("roma") == {"large": "/img/destinos/roma.webp",
                                               "card": "/img/destinos/roma-cartao.webp",
                                               "wide": "/img/destinos/roma-capa.webp",
                                               "small": "/img/destinos/roma-mini.webp"}


def test_reviewed_mobile_crops_belong_to_one_photo_and_not_a_city():
    assert images.focus_y("https://pixabay.com/photos/lisbon-8275994/") == 62
    assert images.focus_y("https://pixabay.com/photos/8275994/") == 62
    assert images.focus_y("https://pixabay.com/photos/lisbon-9999999/") == 50


@pytest.mark.parametrize("focus, expected", [(0, 51), (50, 127), (100, 204)])
def test_mobile_cover_obeys_the_css_vertical_position(tmp_path, focus, expected):
    source = tmp_path / "source.png"
    cover = tmp_path / "wide.webp"
    Image.linear_gradient("L").resize(images.PHOTO_LARGE).save(source)
    images.write_photo(source, tmp_path / "tall.png", tmp_path / "small.webp", out_wide=cover, focus=focus)
    with Image.open(cover) as image:
        assert image.size == images.PHOTO_WIDE
        assert abs(image.convert("L").getpixel((360, 180)) - expected) < 4


@pytest.mark.parametrize("credit", [
    {"source_url": "https://pixabay.com/photos/previous-123/"}, {"photographer": "Rui"}])
def test_a_changed_pin_cannot_show_a_new_photograph_under_the_old_credit(ctx, conn, tmp_path, monkeypatch, credit):
    d = destination("ROM", "roma")
    d["photo"].update(credit)
    data = contract(tmp_path / "export", d)
    monkeypatch.setattr(pipeline, "web_photo", lambda *args: pytest.fail("mismatched credit"))
    count, missing = astro._destination_photos(ctx, conn, data, tmp_path / "dist")
    assert count == 0
    assert sorted(missing) == sorted(d["photo"]["images"].values())


def test_old_export_without_mobile_files_still_builds(ctx, conn, tmp_path):
    picture(ctx.photos_dir / "ROM.jpg")
    d = destination("ROM", "roma")
    del d["photo"]["images"]["wide"], d["photo"]["images"]["card"]
    data = contract(tmp_path / "export", d)
    assert astro._destination_photos(ctx, conn, data, tmp_path / "dist") == (1, [])
    assert len(list((tmp_path / "dist").rglob("*.webp"))) == 2


def test_article_cards_reuse_only_the_credited_photo_and_skip_drafts(ctx, conn, tmp_path, monkeypatch):
    from types import SimpleNamespace
    data = tmp_path / "data-site"
    d = destination("ROM", "roma")
    d["photo"].update(source_url=rome().source_url, photographer="Ana")
    contract(data, d)
    published = [SimpleNamespace(destination="ROM")]
    monkeypatch.setattr(astro.articles, "published", lambda web, fixture: published)
    photo = tmp_path / "cached.webp"
    monkeypatch.setattr(pipeline, "web_photo", lambda ctx, row: photo)
    assert astro._article_photos(ctx, conn, data, ctx.root) == {"ROM": str(photo.resolve())}
    published.clear()
    assert not astro._article_photos(ctx, conn, data, ctx.root)
    published.append(SimpleNamespace(destination="ROM"))
    db.upsert_photo(conn, replace(rome(), photographer="Rui"))
    assert not astro._article_photos(ctx, conn, data, ctx.root)       # same page, another credit
    db.upsert_photo(conn, rome("https://pixabay.com/p-2/"))
    assert not astro._article_photos(ctx, conn, data, ctx.root)
    conn.execute("DELETE FROM photos")
    assert not astro._article_photos(ctx, conn, data, ctx.root)


def test_a_photo_is_converted_once(ctx, monkeypatch):  # noqa: F811
    picture(ctx.photos_dir / "ROM.jpg")
    first = pipeline.web_photo(ctx, rome())
    with Image.open(first) as im:
        assert (im.format, im.size) == ("WEBP", images.PHOTO_LARGE)
    monkeypatch.setattr(images, "photo_large", lambda *a: pytest.fail("converted twice"))
    assert pipeline.web_photo(ctx, rome()) == first


def test_another_photo_of_the_same_city_is_another_file(ctx):  # noqa: F811
    picture(ctx.photos_dir / "ROM.jpg")
    first = pipeline.web_photo(ctx, rome())
    picture(ctx.photos_dir / "ROM.jpg", "#993366")
    second = pipeline.web_photo(ctx, rome("https://pixabay.com/p-2/"))
    assert first != second and first.read_bytes() != second.read_bytes()


def test_no_original_and_a_broken_one_both_give_none(ctx):  # noqa: F811
    assert pipeline.web_photo(ctx, rome()) is None
    ctx.photos_dir.mkdir(parents=True, exist_ok=True)
    (ctx.photos_dir / "ROM.jpg").write_bytes(b"not a picture")
    assert pipeline.web_photo(ctx, rome()) is None
    assert not list(ctx.web_photos_dir.glob("*.webp"))          # nothing half-written stays


def test_a_runner_takes_the_stored_version_not_the_original(ctx, monkeypatch, tmp_path):  # noqa: F811
    store = LocalObjectStore(tmp_path / "bucket")
    monkeypatch.setattr(Context, "remote_store", property(lambda self: True))
    monkeypatch.setattr(Context, "object_store", property(lambda self: store))
    picture(ctx.photos_dir / "ROM.jpg")
    made = pipeline.web_photo(ctx, rome())
    assert store.get(f"photos-web/{made.name}") == made.read_bytes()
    content = made.read_bytes()
    made.unlink()                                               # a fresh machine: only the store
    (ctx.photos_dir / "ROM.jpg").unlink()
    assert pipeline.web_photo(ctx, rome()).read_bytes() == content


def test_a_runner_cuts_no_photo_twice_and_another_focus_is_another_cut(ctx, conn, tmp_path, monkeypatch):
    """D115: the four sizes are kept in the store under what they were made from."""
    store = LocalObjectStore(tmp_path / "bucket")
    monkeypatch.setattr(Context, "remote_store", property(lambda self: True))
    monkeypatch.setattr(Context, "object_store", property(lambda self: store))
    picture(ctx.photos_dir / "ROM.jpg")
    d = destination("ROM", "roma")
    first, second, third = (tmp_path / name for name in ("first", "second", "third"))
    assert astro._destination_photos(ctx, conn, contract(tmp_path / "data", d), first) == (1, [])
    write_photo, cuts = images.write_photo, []
    monkeypatch.setattr(images, "write_photo", lambda *a, **k: cuts.append(k["focus"]) or write_photo(*a, **k))

    def empty_machine():
        shutil.rmtree(ctx.web_photos_dir)
        (ctx.photos_dir / "ROM.jpg").unlink(missing_ok=True)

    empty_machine()
    assert astro._destination_photos(ctx, conn, tmp_path / "data", second) == (1, [])
    assert not cuts
    files = [p.relative_to(first) for p in first.rglob("*.webp")]
    assert len(files) == 4 and all((first / f).read_bytes() == (second / f).read_bytes() for f in files)
    empty_machine()
    d["photo"]["focus_y"] = 10
    assert astro._destination_photos(ctx, conn, contract(tmp_path / "moved", d), third) == (1, [])
    assert cuts == [10]


@pytest.mark.parametrize("name, value", [
    ("PHOTO_LARGE", (700, 875)), ("PHOTO_QUALITY", 60), ("PHOTO_CARD", (320, 400)),
    ("PHOTO_WIDE", (640, 320)), ("PHOTO_SMALL", (96, 96))])
def test_another_size_or_quality_is_another_cut(ctx, monkeypatch, name, value):  # noqa: F811
    """D115: a kept cut is found by its name, so a setting that is not in it would never change."""
    picture(ctx.photos_dir / "ROM.jpg")
    before = pipeline.photo_sizes(ctx, rome(), 50)
    monkeypatch.setattr(images, name, value)
    assert pipeline.photo_sizes(ctx, rome(), 50) != before


def test_a_store_that_refuses_a_photo_costs_time_and_not_the_site(ctx, conn, tmp_path, monkeypatch, caplog):  # noqa: F811
    """D115: what was cut can be cut again, so a failed upload never stops a build."""
    store = LocalObjectStore(tmp_path / "bucket")
    monkeypatch.setattr(Context, "remote_store", property(lambda self: True))
    monkeypatch.setattr(Context, "object_store", property(lambda self: store))
    picture(ctx.photos_dir / "ROM.jpg")
    data = contract(tmp_path / "data", destination("ROM", "roma"))
    with monkeypatch.context() as refusing:
        def put(self, key, data):
            raise ClientError({"Error": {"Code": "SlowDown"}}, "PutObject")
        refusing.setattr(LocalObjectStore, "put", put)
        assert astro._destination_photos(ctx, conn, data, tmp_path / "first") == (1, [])
    assert len(list((tmp_path / "first").rglob("*.webp"))) == 4
    assert "photos-web/ROM" in caplog.text and "SlowDown" in caplog.text
    assert not store.list("photos-web/")
    shutil.rmtree(ctx.web_photos_dir)
    assert astro._destination_photos(ctx, conn, data, tmp_path / "second") == (1, [])
    assert len(store.list("photos-web/")) == 5                  # the large one and its four sizes


def test_the_build_writes_all_sizes_and_reports_what_is_missing(ctx, conn, tmp_path):  # noqa: F811
    picture(ctx.photos_dir / "ROM.jpg", "#FF0000")
    data = contract(tmp_path / "data", destination("ROM", "roma"), destination("OSL", "oslo"),
                    {"code": "XXX", "photo": None})
    dist = tmp_path / "dist"
    written, missing = astro._destination_photos(ctx, conn, data, dist)
    assert (written, missing) == (1, ["/img/destinos/oslo.webp", "/img/destinos/oslo-mini.webp",
                                      "/img/destinos/oslo-cartao.webp", "/img/destinos/oslo-capa.webp"])
    folder = dist / "img" / "destinos"
    assert {p.name for p in folder.iterdir()} == {
        f"{slug}{suffix}.webp" for slug in ("oslo", "roma") for suffix in ("", "-capa", "-mini", "-cartao")}
    for slug in ("roma", "oslo"):                               # the placeholder has the same sizes
        for name, size in ((f"{slug}.webp", images.PHOTO_LARGE), (f"{slug}-mini.webp", images.PHOTO_SMALL),
                           (f"{slug}-cartao.webp", images.PHOTO_CARD), (f"{slug}-capa.webp", images.PHOTO_WIDE)):
            with Image.open(folder / name) as im:
                assert (im.format, im.size) == ("WEBP", size), name
    with Image.open(folder / "roma-mini.webp") as im:
        r, g, b = im.convert("RGB").getpixel((96, 96))
    assert r > 200 and g < 60 and b < 60                        # the photo itself
