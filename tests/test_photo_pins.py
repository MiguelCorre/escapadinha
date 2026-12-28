"""Photos chosen by hand (D80): `photos.pins` swaps a stored photo for the pinned one on the next
run, also for a destination with dormant routes only, and `null` leaves the destination without."""

import httpx
import pytest
import respx
import yaml

from escapadinha import pipeline, routes
from escapadinha.config import Context, PhotosConfig
from escapadinha.models import Photo
from escapadinha.photos import SEARCH_URL
from escapadinha.storage import db
from test_pipeline import REPO, ctx  # noqa: F401

OLD = "https://pixabay.com/photos/old-1/"


def pinned(ctx, pins: dict, **photos) -> Context:  # noqa: F811
    path = ctx.root / "config.yaml"
    data = yaml.safe_load(path.read_text("utf-8"))
    data["photos"] |= {"pins": pins, **photos}
    path.write_text(yaml.safe_dump(data, allow_unicode=True), "utf-8")
    return Context(root=ctx.root)


def store(ctx, conn, *codes: str) -> None:  # noqa: F811
    """The photo an earlier run found by itself, under the old file name."""
    ctx.photos_dir.mkdir(parents=True, exist_ok=True)
    for code in codes:
        (ctx.photos_dir / f"{code}.jpg").write_bytes(b"old")
        db.upsert_photo(conn, Photo(code, f"{code}.jpg", "pixabay", OLD, "Rui",
                                    "https://pixabay.com/users/rui-2/", "Pixabay", db.utcnow()))


def pixabay(*gone: int) -> respx.Route:
    """Pixabay by number: every photo exists except `gone`; a search is a test failure."""
    def answer(request):
        assert "q" not in request.url.params, "a pinned photo is never searched for"
        number = int(request.url.params["id"])
        hits = [] if number in gone else [{
            "id": number, "pageURL": f"https://pixabay.com/photos/p-{number}/", "user": "ana",
            "user_id": 42, "largeImageURL": f"https://pixabay.com/get/{number}.jpg"}]
        return httpx.Response(200, json={"hits": hits})
    respx.get(url__regex=r"https://pixabay\.com/get/\d+\.jpg").mock(
        side_effect=lambda r: httpx.Response(200, content=r.url.path.encode()))
    return respx.get(SEARCH_URL).mock(side_effect=answer)


@pytest.fixture
def conn(ctx, monkeypatch):  # noqa: F811
    """The ten seeded routes, every destination with a photo found by an earlier run."""
    monkeypatch.setenv("PIXABAY_API_KEY", "test-key")
    conn = pipeline.open_db(ctx)
    store(ctx, conn, *{r.destination for r in routes.all_routes(conn, ctx.config.routes)})
    yield conn
    conn.close()


@respx.mock
def test_a_pin_swaps_the_stored_photo_once(ctx, conn):  # noqa: F811
    assert pipeline.run_missing_photos(ctx, conn) == ([], 0)         # no pin: nothing to do
    ctx = pinned(ctx, {"LON": 77})
    calls = pixabay()
    done, missing = pipeline.run_missing_photos(ctx, conn)
    assert (done, missing) == ([("LON", "ana (https://pixabay.com/photos/p-77/)")], 0)
    photo = db.get_photo(conn, "LON")
    assert (photo.file_path, photo.photographer) == ("LON-77.jpg", "ana")
    assert (ctx.photos_dir / "LON-77.jpg").read_bytes() == b"/get/77.jpg"
    assert (ctx.photos_dir / "LON.jpg").read_bytes() == b"old"       # never overwritten
    assert db.get_photo(conn, "PAR").source_url == OLD               # no pin, no change
    assert pipeline.run_missing_photos(ctx, conn) == ([], 0) and calls.call_count == 1


@respx.mock
def test_a_destination_with_dormant_routes_only_gets_its_pin(ctx, conn):  # noqa: F811
    conn.execute("UPDATE routes SET status = 'dormant' WHERE destination IN ('LON', 'PAR')")
    db.delete_photo(conn, "PAR")
    ctx = pinned(ctx, {"LON": 77})
    pixabay()
    done, missing = pipeline.run_missing_photos(ctx, conn)
    assert [key for key, _ in done] == ["LON"] and missing == 0      # PAR: dormant, no pin


@respx.mock
def test_null_takes_the_photo_away_and_never_looks_for_another(ctx, conn):  # noqa: F811
    ctx = pinned(ctx, {"LON": None})
    calls = pixabay()
    done, missing = pipeline.run_missing_photos(ctx, conn)
    assert [key for key, _ in done] == ["LON"] and "removed" in done[0][1] and missing == 0
    assert db.get_photo(conn, "LON") is None
    assert pipeline.run_missing_photos(ctx, conn) == ([], 0)
    assert pipeline.run_fetch_photos(ctx, conn, "LON", True, 0) == [("LON", "no photo (photos.pins)")]
    assert db.get_photo(conn, "LON") is None and calls.call_count == 0


@respx.mock
def test_a_failed_pin_keeps_the_photo_there_was_and_is_retried(ctx, conn):  # noqa: F811
    ctx = pinned(ctx, {"LON": 77, "PAR": 88})
    pixabay(77)
    for _ in range(2):
        done, missing = pipeline.run_missing_photos(ctx, conn)
        assert missing == 1 and "no photo 77" in dict(done)["LON"]
        assert db.get_photo(conn, "LON").source_url == OLD
    assert db.get_photo(conn, "PAR").file_path == "PAR-88.jpg"       # the others go on


@respx.mock
def test_pins_wait_behind_destinations_without_a_photo_and_share_the_cap(ctx, conn):  # noqa: F811
    codes = list(dict.fromkeys(r.destination for r in routes.active_routes(conn, ctx.config.routes)))
    db.delete_photo(conn, codes[-1])
    ctx = pinned(ctx, {code: n for n, code in enumerate(codes, start=10)}, max_per_run=2)
    pixabay()
    done, missing = pipeline.run_missing_photos(ctx, conn)
    assert [key for key, _ in done] == [codes[-1], codes[0]] and missing == len(codes) - 2


@respx.mock
def test_photos_fetch_takes_the_pin_too(ctx, conn):  # noqa: F811
    ctx = pinned(ctx, {"LON": 77})
    pixabay()
    assert pipeline.run_fetch_photos(ctx, conn, "PAR", False, 0) == [("PAR", "cached")]
    pipeline.run_fetch_photos(ctx, conn, "LON", False, 0)            # its photo was not its pin
    assert db.get_photo(conn, "LON").file_path == "LON-77.jpg"
    assert pipeline.run_fetch_photos(ctx, conn, "LON", False, 0) == [("LON", "cached")]
    pipeline.run_fetch_photos(ctx, conn, "LON", True, 3)             # --force --pick: still the pin
    assert db.get_photo(conn, "LON").file_path == "LON-77.jpg"


def test_the_repos_pins_are_destinations_with_one_photo_each():
    """config.yaml's own list: IATA codes, and no photo for two places (seven Azores islands
    showed one photo of São Jorge until D80)."""
    pins = PhotosConfig(**yaml.safe_load((REPO / "config.yaml").read_text("utf-8"))["photos"]).pins
    numbers = [n for n in pins.values() if n is not None]
    assert pins and all(len(code) == 3 and code.isalpha() and code.isupper() for code in pins)
    assert len(numbers) == len(set(numbers))


@pytest.mark.parametrize("bad", [0, -1, "London"])
def test_a_pin_is_a_number_or_null(bad):
    with pytest.raises(ValueError):
        PhotosConfig(pins={"LON": bad})
