"""A promotion's images on the website, from its rendered slides (PNG, 1080 wide):
`slide_NN.webp` per slide (what the pages show), `slide_NN.jpg` per slide (what Instagram
fetches: its API takes JPEG only, D36), `thumb.webp` (540 wide) and `og.jpg` (Open Graph) from
the cover. The paths are the ones the contract names (`website.deal_image_paths`) and the
publisher uses (`website.deal_jpeg_paths`); the Astro build (`website.astro`, D35) writes
them with this function.

A destination's photo (D79) is the cached Pixabay file cropped to 4:5 (`photo_large`, kept in the
object store, `pipeline.web_photo_files`), a mobile cover, a compact card and a square
thumbnail (`write_photo`)."""

from __future__ import annotations

import re
from pathlib import Path

from PIL import Image, ImageOps

PHOTO_LARGE = (720, 900)     # 4:5, like the slides: cards, hubs, route and promotion pages
PHOTO_CARD = (360, 450)      # same framing, for the narrow columns on mobile
PHOTO_WIDE = (720, 360)      # top of guide, route, destination or promo on a phone
PHOTO_SMALL = (192, 192)     # the thumbnail of a list's row
PHOTO_QUALITY = 74

# Key the adjustment by the actual photograph. A new picture on the same
# destination returns to the centre until its crop has been reviewed.
_FOCUS_Y = {
    4994130: 1,  # AGP
    4748224: 25,  # ALC
    5582974: 34,  # AMS
    7836973: 60,  # ATH
    4940349: 72,  # BCN
    204772: 79,  # BER
    943494: 16,  # BLL
    4700876: 19,  # BLQ
    2732597: 12,  # BOD
    7165002: 4,  # BRQ
    1539513: 36,  # BRU
    4933503: 8,  # CGN
    108673: 37,  # CMN
    4922292: 9,  # DXB
    3817614: 39,  # EDI
    3257296: 63,  # FKB
    6920111: 11,  # FMM
    3104494: 64,  # FNC
    2939799: 78,  # GDN
    8275994: 62,  # LIS
    7401433: 83,  # LON
    7725783: 5,  # LPA
    7050261: 51,  # LUX
    5065733: 52,  # MIL
    5218565: 81,  # NAP
    4549266: 96,  # NCE
    8005420: 25,  # NUE
    2444570: 26,  # OPO
    838504: 94,  # OSL
    9064240: 67,  # PAR
    6550356: 16,  # POZ
    3615664: 75,  # PXO
    4882568: 21,  # RAK
    4065381: 64,  # RBA
    4632262: 24,  # REK
    809756: 32,  # RIO
    5052103: 31,  # RIX
    242451: 21,  # RMO
    9505446: 49,  # ROM
    6516417: 37,  # RTM
    6150611: 12,  # SOF
    2109990: 85,  # STR
    3984917: 38,  # TER
    5887617: 73,  # TNG
    1240602: 31,  # TUN
    8889871: 66,  # VCE
    5182726: 91,  # VLC
    6913212: 76,  # WRO
    7432218: 22,  # YTO
}


def focus_y(source_url: str) -> int:
    """Same percentage as CSS object-position, applied before encoding the wide file."""
    match = re.search(r"(?:-|/)([0-9]{1,15})/?$", source_url)
    return _FOCUS_Y.get(int(match[1]), 50) if match else 50


def write_promo_images(folder: Path, out: Path) -> list[str]:
    """Convert `folder`'s slides into `out`; returns the file names written, slides first."""
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for png in sorted(folder.glob("slide_*.png")):
        with Image.open(png) as im:
            rgb = im.convert("RGB")
            rgb.save(out / f"{png.stem}.webp", "WEBP", quality=80, method=6)
            rgb.save(out / f"{png.stem}.jpg", "JPEG", quality=90, optimize=True, progressive=True)
        written += [f"{png.stem}.webp", f"{png.stem}.jpg"]
    cover = folder / "slide_01.png"
    if cover.exists():
        with Image.open(cover) as im:
            rgb = im.convert("RGB")
            rgb.resize((540, 675), Image.LANCZOS).save(out / "thumb.webp", "WEBP", quality=78, method=6)
            rgb.save(out / "og.jpg", "JPEG", quality=82, optimize=True, progressive=True)
        written += ["thumb.webp", "og.jpg"]
    return written


def photo_large(source: Path, out: Path) -> None:
    """The site's version of a cached destination photo: centre crop to `PHOTO_LARGE`, WebP."""
    out.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(source) as im:
        ImageOps.fit(im.convert("RGB"), PHOTO_LARGE, Image.LANCZOS).save(
            out, "WEBP", quality=PHOTO_QUALITY, method=4)


def write_photo(large: Path, out_large: Path, out_small: Path, out_card: Path | None = None,
                *, out_wide: Path | None = None, focus: int = 50) -> None:
    """A destination's derivatives from its cached `photo_large` version."""
    out_large.parent.mkdir(parents=True, exist_ok=True)
    out_large.write_bytes(large.read_bytes())
    with Image.open(large) as im:
        rgb = im.convert("RGB")
        if out_card:
            rgb.resize(PHOTO_CARD, Image.LANCZOS).save(out_card, "WEBP", quality=PHOTO_QUALITY, method=4)
        if out_wide:
            ImageOps.fit(rgb, PHOTO_WIDE, Image.LANCZOS, centering=(0.5, focus / 100)).save(
                out_wide, "WEBP", quality=PHOTO_QUALITY, method=4)
        ImageOps.fit(rgb, PHOTO_SMALL, Image.LANCZOS).save(
            out_small, "WEBP", quality=PHOTO_QUALITY, method=4)


def write_photo_placeholder(out_large: Path, out_small: Path, out_card: Path | None = None,
                            *, out_wide: Path | None = None) -> None:
    """The pages' photo placeholder (cobalt to scrim, `.photo-placeholder`) at a destination's
    paths: for a photo the contract names and the build could not get."""
    from escapadinha.renderer import tokens

    gradient = ImageOps.colorize(Image.linear_gradient("L"), tokens.PALETTE["light"]["hero"], tokens.SCRIM)
    out_large.parent.mkdir(parents=True, exist_ok=True)
    for out, size in ((out_large, PHOTO_LARGE), (out_small, PHOTO_SMALL), (out_card, PHOTO_CARD),
                      (out_wide, PHOTO_WIDE)):
        if out:
            gradient.resize(size).save(out, "WEBP", quality=PHOTO_QUALITY, method=4)
