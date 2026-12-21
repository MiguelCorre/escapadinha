"""A promotion's images on the website, from its rendered slides (PNG, 1080 wide):
`slide_NN.webp` per slide (what the pages show), `slide_NN.jpg` per slide (what Instagram
fetches: its API takes JPEG only, D36), `thumb.webp` (540 wide) and `og.jpg` (Open Graph) from
the cover. The paths are the ones the contract names (`website.deal_image_paths`) and the
publisher uses (`website.deal_jpeg_paths`); the Astro build (`website.astro`, D35) writes
them with this function.

A destination's photo (D79) is the cached Pixabay file cropped to 4:5 (`photo_large`, kept in the
object store, `pipeline.web_photo_files`) and a square thumbnail made from it (`write_photo`)."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageOps

PHOTO_LARGE = (720, 900)     # 4:5, like the slides: cards, hubs, route and promotion pages
PHOTO_SMALL = (192, 192)     # the thumbnail of a list's row
PHOTO_QUALITY = 74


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


def write_photo(large: Path, out_large: Path, out_small: Path) -> None:
    """A destination's two files of the build, from its `photo_large` version."""
    out_large.parent.mkdir(parents=True, exist_ok=True)
    out_large.write_bytes(large.read_bytes())
    with Image.open(large) as im:
        ImageOps.fit(im.convert("RGB"), PHOTO_SMALL, Image.LANCZOS).save(
            out_small, "WEBP", quality=PHOTO_QUALITY, method=4)


def write_photo_placeholder(out_large: Path, out_small: Path) -> None:
    """The pages' photo placeholder (cobalt to scrim, `.photo-placeholder`) at a destination's two
    paths: for a photo the contract names and the build could not get."""
    from escapadinha.renderer import tokens

    gradient = ImageOps.colorize(Image.linear_gradient("L"), tokens.PALETTE["light"]["hero"], tokens.SCRIM)
    out_large.parent.mkdir(parents=True, exist_ok=True)
    for out, size in ((out_large, PHOTO_LARGE), (out_small, PHOTO_SMALL)):
        gradient.resize(size).save(out, "WEBP", quality=PHOTO_QUALITY, method=4)
