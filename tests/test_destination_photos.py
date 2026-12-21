"""Destination photos on the site (D79): the contract's paths, the site's own version of each
photo (made once, kept under `photos-web/`), the build's two files, and what a missing or broken
photo does: a placeholder and a line in the build's report, never a stopped build."""

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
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
                                               "small": "/img/destinos/roma-mini.webp"}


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


def test_the_build_writes_both_sizes_and_reports_what_is_missing(ctx, conn, tmp_path):  # noqa: F811
    picture(ctx.photos_dir / "ROM.jpg", "#FF0000")
    data = contract(tmp_path / "data", destination("ROM", "roma"), destination("OSL", "oslo"),
                    {"code": "XXX", "photo": None})
    dist = tmp_path / "dist"
    written, missing = astro._destination_photos(ctx, conn, data, dist)
    assert (written, missing) == (1, ["/img/destinos/oslo.webp", "/img/destinos/oslo-mini.webp"])
    folder = dist / "img" / "destinos"
    assert sorted(p.name for p in folder.iterdir()) == ["oslo-mini.webp", "oslo.webp", "roma-mini.webp",
                                                        "roma.webp"]
    for slug in ("roma", "oslo"):                               # the placeholder has the same sizes
        for name, size in ((f"{slug}.webp", images.PHOTO_LARGE), (f"{slug}-mini.webp", images.PHOTO_SMALL)):
            with Image.open(folder / name) as im:
                assert (im.format, im.size) == ("WEBP", size), name
    with Image.open(folder / "roma-mini.webp") as im:
        r, g, b = im.convert("RGB").getpixel((96, 96))
    assert r > 200 and g < 60 and b < 60                        # the photo itself
