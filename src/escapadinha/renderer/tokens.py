"""Ponto Nómada design tokens (design system, issue #12): one source for the website, the slides,
the docs and the tests.

The palette is "Calçada" (DECISIONS D79, which replaces D20's paper and terracotta): limestone and
basalt neutrals, azulejo cobalt as the one accent, a vermilion dot. This module also has the state
colours (success, warning, expired), the photo/scrim rules, type scales, spacing, radii and
shadows. `docs/design/tokens.json` is generated from `tailwind()`:

    uv run python -c "from escapadinha.renderer import tokens; tokens.write_json()"

and a test keeps the two identical and every text pair above its WCAG minimum.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from escapadinha.design_directions.contrast import MINIMUM, over, ratio

# --- colour -------------------------------------------------------------------------------------

# `hero` is the cobalt band (the home page's top, every page's footer): text on it is `on-hero` or
# `on-hero-muted`. `spot` is the logo's dot, repeated as the mark of a live promotion: a shape,
# never text, always next to words.
BASE = {
    "light": {
        "bg": "#F4F5F3", "surface": "#FFFFFF", "ink": "#15181C", "muted": "#565D66",
        "accent": "#1D3FBB", "on-accent": "#FFFFFF", "rule": "#D8DBDA",
        "hero": "#1B3AAE", "on-hero": "#FFFFFF", "on-hero-muted": "#CBD5FA", "spot": "#E8502F",
    },
    "dark": {
        "bg": "#101317", "surface": "#1A1E24", "ink": "#ECEEEF", "muted": "#A5ADB7",
        "accent": "#9DB2FF", "on-accent": "#10142A", "rule": "#2F353D",
        "hero": "#1A2A73", "on-hero": "#FFFFFF", "on-hero-muted": "#BFCBF7", "spot": "#FF7A57",
    },
}

STATES = {
    "light": {
        "success": "#14683C", "success-bg": "#E1F1E6",     # "abaixo do habitual", live deal
        "warning": "#7A4F00", "warning-bg": "#FBEFCF",     # remote airport, warming up, check
        "expired": "#5B4A50", "expired-bg": "#ECE8E9",     # expired deal: never a booking link
    },
    "dark": {
        "success": "#86D3A2", "success-bg": "#15301F",
        "warning": "#EBC06A", "warning-bg": "#33270F",
        "expired": "#C9B7BD", "expired-bg": "#2A2427",
    },
}

# Text on photographs is always white and sits on a basalt scrim. Contrast is measured
# against the scrim composited over a pure white pixel (the worst possible photo).
PHOTO_INK = "#FFFFFF"
SCRIM = "#0F1216"
SCRIM_TEXT_ALPHA = 0.70          # minimum scrim opacity wherever text sits on a photo
SCRIM_RGB = " ".join(str(int(SCRIM[i:i + 2], 16)) for i in (1, 3, 5))   # '15 18 22' for CSS rgb()

PALETTE = {mode: {**BASE[mode], **STATES[mode]} for mode in ("light", "dark")}


@dataclass(frozen=True)
class Pair:
    label: str
    fg: str          # token name or literal colour
    bg: str          # token name; 'photo' = scrim at SCRIM_TEXT_ALPHA over white
    role: str        # body | large | ui


PAIRS = (
    Pair("Ink on paper", "ink", "bg", "body"),
    Pair("Ink on card", "ink", "surface", "body"),
    Pair("Muted on paper", "muted", "bg", "body"),
    Pair("Muted on card", "muted", "surface", "body"),
    Pair("Accent (links, labels) on paper", "accent", "bg", "body"),
    Pair("Accent on card", "accent", "surface", "body"),
    Pair("Button text on accent", "on-accent", "accent", "body"),
    Pair("Success on paper", "success", "bg", "body"),
    Pair("Success on card", "success", "surface", "body"),
    Pair("Success on its tint", "success", "success-bg", "body"),
    Pair("Ink on success tint", "ink", "success-bg", "body"),
    Pair("Warning on paper", "warning", "bg", "body"),
    Pair("Warning on card", "warning", "surface", "body"),
    Pair("Warning on its tint", "warning", "warning-bg", "body"),
    Pair("Ink on warning tint", "ink", "warning-bg", "body"),
    Pair("Expired on paper", "expired", "bg", "body"),
    Pair("Expired on card", "expired", "surface", "body"),
    Pair("Expired on its tint", "expired", "expired-bg", "body"),
    Pair("Ink on expired tint", "ink", "expired-bg", "body"),
    Pair("Muted on expired tint", "muted", "expired-bg", "body"),
    Pair("Text on the cobalt band", "on-hero", "hero", "body"),
    Pair("Muted text on the cobalt band", "on-hero-muted", "hero", "body"),
    Pair("Text on photo (scrim over white, worst case)", PHOTO_INK, "photo", "body"),
)


@dataclass(frozen=True)
class ContrastRow:
    mode: str
    label: str
    fg: str
    bg: str
    ratio: float
    minimum: float

    @property
    def ok(self) -> bool:
        return self.ratio >= self.minimum


def resolve(mode: str, token: str) -> str:
    if token == "photo":
        return over(SCRIM, SCRIM_TEXT_ALPHA, "#FFFFFF")
    return PALETTE[mode].get(token, token)


def contrast(palette: dict[str, dict[str, str]] | None = None) -> list[ContrastRow]:
    """Every text pair in light and dark, with its WCAG 2.2 ratio and minimum."""
    pal = palette or PALETTE
    rows = []
    for mode in ("light", "dark"):
        for p in PAIRS:
            fg = pal[mode].get(p.fg, p.fg)
            bg = over(SCRIM, SCRIM_TEXT_ALPHA, "#FFFFFF") if p.bg == "photo" else pal[mode][p.bg]
            rows.append(ContrastRow(mode, p.label, fg, bg, round(ratio(fg, bg), 2), MINIMUM[p.role]))
    return rows


# --- type ---------------------------------------------------------------------------------------

FONT_FAMILY = {
    "display": ["Fraunces", "Iowan Old Style", "Georgia", "serif"],        # places and headlines
    "text": ["Source Serif 4", "Georgia", "Times New Roman", "serif"],      # long reads, slides
    # The website's interface: facts, prices, dates, labels, forms (D79). The device's own sans:
    # nothing to download, and its figures line up at every size.
    "ui": ["Segoe UI Variable Text", "system-ui", "-apple-system", "Segoe UI", "Roboto",
           "Helvetica Neue", "Arial", "sans-serif"],
}

# Self-hosted WOFF2 files in assets/fonts/ (Latin subset of the Google Fonts variable fonts).
FONT_FILES = (
    ("Fraunces", "normal", "Fraunces-Roman.woff2"),
    ("Fraunces", "italic", "Fraunces-Italic.woff2"),
    ("Source Serif 4", "normal", "SourceSerif4-Roman.woff2"),
    ("Source Serif 4", "italic", "SourceSerif4-Italic.woff2"),
)

# Web scale (16 px root). Tailwind shape: [size, {lineHeight, letterSpacing, fontWeight}].
FONT_SIZE = {
    "display-xl": ["4.25rem", {"lineHeight": "1", "letterSpacing": "-0.025em", "fontWeight": "500"}],
    "display": ["3.25rem", {"lineHeight": "1.05", "letterSpacing": "-0.02em", "fontWeight": "500"}],
    "headline": ["2rem", {"lineHeight": "1.15", "letterSpacing": "-0.015em", "fontWeight": "550"}],
    "title": ["1.375rem", {"lineHeight": "1.25", "letterSpacing": "-0.01em", "fontWeight": "600"}],
    "price-xl": ["3.75rem", {"lineHeight": "1", "letterSpacing": "-0.035em", "fontWeight": "700"}],
    "price": ["2.25rem", {"lineHeight": "1", "letterSpacing": "-0.03em", "fontWeight": "700"}],
    "figure": ["1.25rem", {"lineHeight": "1.2", "letterSpacing": "-0.02em", "fontWeight": "700"}],
    "lead": ["1.1875rem", {"lineHeight": "1.55", "letterSpacing": "0", "fontWeight": "400"}],
    "body": ["1.0625rem", {"lineHeight": "1.6", "letterSpacing": "0", "fontWeight": "400"}],
    "small": ["0.9375rem", {"lineHeight": "1.5", "letterSpacing": "0", "fontWeight": "400"}],
    "label": ["0.8125rem", {"lineHeight": "1.35", "letterSpacing": "0.01em", "fontWeight": "600"}],
    "caption": ["0.8125rem", {"lineHeight": "1.4", "letterSpacing": "0", "fontWeight": "400"}],
}

# Instagram slides, 1080×1350 px. A slide is seen at ~390 CSS px wide on a phone (×0.36), so
# nothing that must be read goes below 28 px (≈10 px on the phone).
SLIDE_FONT_SIZE = {
    "display-xl": "132px", "display": "96px", "headline": "64px", "title": "52px",
    "price-xl": "232px", "price": "120px", "lead": "44px", "body": "40px", "small": "30px",
    "label": "28px", "caption": "28px",
}

# --- space, radii, shadows ----------------------------------------------------------------------

SPACING = {
    "2xs": "0.25rem", "xs": "0.5rem", "sm": "0.75rem", "md": "1rem", "lg": "1.5rem",
    "xl": "2rem", "2xl": "3rem", "3xl": "4rem", "4xl": "6rem",
}
SLIDE_SPACING = {"gutter": "72px", "card-pad": "52px", "stack": "28px"}

BORDER_RADIUS = {"none": "0", "sm": "4px", "md": "8px", "lg": "14px", "full": "9999px"}

BOX_SHADOW = {
    "none": "none",
    "card": "0 1px 2px rgba(15, 18, 22, 0.05), 0 14px 32px -18px rgba(15, 18, 22, 0.32)",
    "lifted": "0 2px 0 rgba(15, 18, 22, 0.08), 0 28px 60px -24px rgba(15, 18, 22, 0.6)",
    # A page-coloured gap, then the ring: visible on paper, on a card and on the cobalt band.
    "focus": "0 0 0 2px var(--pn-bg), 0 0 0 5px var(--pn-accent)",
}


def tailwind() -> dict:
    """The machine-readable tokens (`docs/design/tokens.json`).

    `colors` point at CSS variables so one Tailwind class works in light and dark; `themes` holds
    the values to emit as `--pn-*` variables (`:root` = light, `prefers-color-scheme: dark` = dark).
    """
    names = list(PALETTE["light"])
    return {
        "$schema-note": ("Ponto Nómada design tokens (docs/design/design-system.md). Generated by "
                         "renderer/tokens.py (tokens.write_json()); do not edit by hand. "
                         "Spread colors/fontFamily/fontSize/spacing/borderRadius/boxShadow into "
                         "Tailwind theme.extend; emit themes.light/dark as --pn-* CSS variables."),
        "themes": {mode: dict(PALETTE[mode]) for mode in ("light", "dark")},
        "photo": {"ink": PHOTO_INK, "scrim": SCRIM, "scrimTextAlpha": SCRIM_TEXT_ALPHA},
        "colors": {name: f"var(--pn-{name})" for name in names},
        "fontFamily": FONT_FAMILY,
        "fontSize": FONT_SIZE,
        "spacing": SPACING,
        "borderRadius": BORDER_RADIUS,
        "boxShadow": BOX_SHADOW,
        "slides": {"width": 1080, "height": 1350, "fontSize": SLIDE_FONT_SIZE,
                   "spacing": SLIDE_SPACING},
    }


def css_vars(mode: str) -> str:
    """`--pn-bg: #F4F5F3; ...` for one mode (used by the slide templates)."""
    return " ".join(f"--pn-{k}: {v};" for k, v in PALETTE[mode].items())


def tokens_json() -> str:
    return json.dumps(tailwind(), ensure_ascii=False, indent=2) + "\n"


def write_json(path: str | Path = "docs/design/tokens.json") -> Path:
    """Regenerate the JSON tokens (run from the repo root)."""
    path = Path(path)
    path.write_text(tokens_json(), encoding="utf-8", newline="\n")
    return path
