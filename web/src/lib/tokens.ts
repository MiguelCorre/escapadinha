// Generated from docs/design/tokens.json by web/scripts/tokens.mjs (`npm run tokens`).
// Do not edit by hand. The design tokens as data, for code that can't use the CSS variables
// (src/styles/tokens.css): the review Function's page, theme-color metas, the OG image.
export const TOKENS = {
  "themes": {
    "light": {
      "bg": "#F4F5F3",
      "surface": "#FFFFFF",
      "ink": "#15181C",
      "muted": "#565D66",
      "accent": "#1D3FBB",
      "on-accent": "#FFFFFF",
      "rule": "#D8DBDA",
      "hero": "#1B3AAE",
      "on-hero": "#FFFFFF",
      "on-hero-muted": "#CBD5FA",
      "spot": "#E8502F",
      "success": "#14683C",
      "success-bg": "#E1F1E6",
      "warning": "#7A4F00",
      "warning-bg": "#FBEFCF",
      "expired": "#5B4A50",
      "expired-bg": "#ECE8E9"
    },
    "dark": {
      "bg": "#101317",
      "surface": "#1A1E24",
      "ink": "#ECEEEF",
      "muted": "#A5ADB7",
      "accent": "#9DB2FF",
      "on-accent": "#10142A",
      "rule": "#2F353D",
      "hero": "#1A2A73",
      "on-hero": "#FFFFFF",
      "on-hero-muted": "#BFCBF7",
      "spot": "#FF7A57",
      "success": "#86D3A2",
      "success-bg": "#15301F",
      "warning": "#EBC06A",
      "warning-bg": "#33270F",
      "expired": "#C9B7BD",
      "expired-bg": "#2A2427"
    }
  },
  "photo": {
    "ink": "#FFFFFF",
    "scrim": "#0F1216",
    "scrimTextAlpha": 0.7
  },
  "colors": {
    "bg": "var(--pn-bg)",
    "surface": "var(--pn-surface)",
    "ink": "var(--pn-ink)",
    "muted": "var(--pn-muted)",
    "accent": "var(--pn-accent)",
    "on-accent": "var(--pn-on-accent)",
    "rule": "var(--pn-rule)",
    "hero": "var(--pn-hero)",
    "on-hero": "var(--pn-on-hero)",
    "on-hero-muted": "var(--pn-on-hero-muted)",
    "spot": "var(--pn-spot)",
    "success": "var(--pn-success)",
    "success-bg": "var(--pn-success-bg)",
    "warning": "var(--pn-warning)",
    "warning-bg": "var(--pn-warning-bg)",
    "expired": "var(--pn-expired)",
    "expired-bg": "var(--pn-expired-bg)"
  },
  "fontFamily": {
    "display": [
      "Fraunces",
      "Iowan Old Style",
      "Georgia",
      "serif"
    ],
    "text": [
      "Source Serif 4",
      "Georgia",
      "Times New Roman",
      "serif"
    ],
    "ui": [
      "Segoe UI Variable Text",
      "system-ui",
      "-apple-system",
      "Segoe UI",
      "Roboto",
      "Helvetica Neue",
      "Arial",
      "sans-serif"
    ]
  },
  "fontSize": {
    "display-xl": [
      "4.25rem",
      {
        "lineHeight": "1",
        "letterSpacing": "-0.025em",
        "fontWeight": "500"
      }
    ],
    "display": [
      "3.25rem",
      {
        "lineHeight": "1.05",
        "letterSpacing": "-0.02em",
        "fontWeight": "500"
      }
    ],
    "headline": [
      "2rem",
      {
        "lineHeight": "1.15",
        "letterSpacing": "-0.015em",
        "fontWeight": "550"
      }
    ],
    "title": [
      "1.375rem",
      {
        "lineHeight": "1.25",
        "letterSpacing": "-0.01em",
        "fontWeight": "600"
      }
    ],
    "price-xl": [
      "3.75rem",
      {
        "lineHeight": "1",
        "letterSpacing": "-0.035em",
        "fontWeight": "700"
      }
    ],
    "price": [
      "2.25rem",
      {
        "lineHeight": "1",
        "letterSpacing": "-0.03em",
        "fontWeight": "700"
      }
    ],
    "figure": [
      "1.25rem",
      {
        "lineHeight": "1.2",
        "letterSpacing": "-0.02em",
        "fontWeight": "700"
      }
    ],
    "lead": [
      "1.1875rem",
      {
        "lineHeight": "1.55",
        "letterSpacing": "0",
        "fontWeight": "400"
      }
    ],
    "body": [
      "1.0625rem",
      {
        "lineHeight": "1.6",
        "letterSpacing": "0",
        "fontWeight": "400"
      }
    ],
    "small": [
      "0.9375rem",
      {
        "lineHeight": "1.5",
        "letterSpacing": "0",
        "fontWeight": "400"
      }
    ],
    "label": [
      "0.8125rem",
      {
        "lineHeight": "1.35",
        "letterSpacing": "0.01em",
        "fontWeight": "600"
      }
    ],
    "caption": [
      "0.8125rem",
      {
        "lineHeight": "1.4",
        "letterSpacing": "0",
        "fontWeight": "400"
      }
    ]
  },
  "spacing": {
    "2xs": "0.25rem",
    "xs": "0.5rem",
    "sm": "0.75rem",
    "md": "1rem",
    "lg": "1.5rem",
    "xl": "2rem",
    "2xl": "3rem",
    "3xl": "4rem",
    "4xl": "6rem"
  },
  "borderRadius": {
    "none": "0",
    "sm": "4px",
    "md": "8px",
    "lg": "14px",
    "full": "9999px"
  },
  "boxShadow": {
    "none": "none",
    "card": "0 1px 2px rgba(15, 18, 22, 0.05), 0 14px 32px -18px rgba(15, 18, 22, 0.32)",
    "lifted": "0 2px 0 rgba(15, 18, 22, 0.08), 0 28px 60px -24px rgba(15, 18, 22, 0.6)",
    "focus": "0 0 0 2px var(--pn-bg), 0 0 0 5px var(--pn-accent)"
  },
  "slides": {
    "width": 1080,
    "height": 1350,
    "fontSize": {
      "display-xl": "132px",
      "display": "96px",
      "headline": "64px",
      "title": "52px",
      "price-xl": "232px",
      "price": "120px",
      "lead": "44px",
      "body": "40px",
      "small": "30px",
      "label": "28px",
      "caption": "28px"
    },
    "spacing": {
      "gutter": "72px",
      "card-pad": "52px",
      "stack": "28px"
    }
  }
} as const;
