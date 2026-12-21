// Generate src/styles/tokens.css (Tailwind v4 @theme + --pn-* palette variables) and
// src/lib/tokens.ts (the same tokens as data, for code that can't use the CSS: the review
// Function's page, theme-color metas, the OG image) from the design system's machine-readable
// tokens, docs/design/tokens.json (itself generated from src/escapadinha/renderer/tokens.py).
// Run `npm run tokens` after the tokens change; vitest and tests/test_web_tokens.py fail while
// either file is stale.
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const WEB_DIR = resolve(dirname(fileURLToPath(import.meta.url)), "..");
export const SOURCE = resolve(WEB_DIR, "../docs/design/tokens.json");
export const OUT = resolve(WEB_DIR, "src/styles/tokens.css");
export const OUT_TS = resolve(WEB_DIR, "src/lib/tokens.ts");

const kebab = (s) => s.replace(/[A-Z]/g, (c) => `-${c.toLowerCase()}`);

function palette(theme, indent) {
  return Object.entries(theme).map(([name, value]) => `${indent}--pn-${name}: ${value};`).join("\n");
}

/** tokens.json -> the CSS text of src/styles/tokens.css (deterministic). */
export function renderTokensCss(tokens) {
  const theme = [];
  theme.push("  --color-*: initial;");
  for (const [name, value] of Object.entries(tokens.colors)) theme.push(`  --color-${name}: ${value};`);
  theme.push("  --font-*: initial;");
  // The stacks themselves (family + fallbacks from tokens.json, plus metric-matched fallbacks) are
  // emitted by Astro's Fonts API as --pn-font-<role> (astro.config.ts); `ui` below.
  for (const name of Object.keys(tokens.fontFamily)) theme.push(`  --font-${name}: var(--pn-font-${name});`);
  theme.push("  --text-*: initial;");
  for (const [name, [size, opts]] of Object.entries(tokens.fontSize)) {
    theme.push(`  --text-${name}: ${size};`);
    for (const [key, value] of Object.entries(opts)) theme.push(`  --text-${name}--${kebab(key)}: ${value};`);
  }
  theme.push("  --spacing: 0.25rem;");
  for (const [name, value] of Object.entries(tokens.spacing)) theme.push(`  --spacing-${name}: ${value};`);
  theme.push("  --radius-*: initial;");
  for (const [name, value] of Object.entries(tokens.borderRadius)) theme.push(`  --radius-${name}: ${value};`);
  theme.push("  --shadow-*: initial;");
  for (const [name, value] of Object.entries(tokens.boxShadow)) theme.push(`  --shadow-${name}: ${value};`);
  theme.push("  --container-page: 76rem;", "  --container-measure: 64ch;");

  // The interface's stack is the device's own fonts (D79): no file, so Astro's Fonts API has
  // nothing to emit for it and the variable is written here.
  const system = `  --pn-font-ui: ${tokens.fontFamily.ui.map((f) => (/^[a-z-]+$/i.test(f) ? f : `"${f}"`)).join(", ")};`;
  const photo = Object.entries(tokens.photo).map(([k, v]) => `  --pn-photo-${kebab(k)}: ${v};`).join("\n");
  // The dark palette under fixed names too, for surfaces that are dark in both schemes (the
  // placeholder behind a photo that hasn't loaded).
  const dark = Object.entries(tokens.themes.dark).map(([k, v]) => `  --pn-dark-${k}: ${v};`).join("\n");
  return [
    "/* Generated from docs/design/tokens.json by web/scripts/tokens.mjs (`npm run tokens`).",
    "   Do not edit by hand. Tailwind classes point at the --pn-* variables, so one class works in",
    "   both colour schemes; the theme namespaces are reset so no Tailwind default leaks through. */",
    "@theme {",
    ...theme,
    "}",
    "",
    ":root {",
    palette(tokens.themes.light, "  "),
    photo,
    dark,
    system,
    "}",
    "",
    "@media (prefers-color-scheme: dark) {",
    "  :root:not([data-theme=\"light\"]) {",
    palette(tokens.themes.dark, "    "),
    "  }",
    "}",
    "",
    ":root[data-theme=\"dark\"] {",
    palette(tokens.themes.dark, "  "),
    "}",
    "",
  ].join("\n");
}

/** tokens.json -> the TypeScript text of src/lib/tokens.ts (deterministic, no imports, so the
 * review Function bundles it without node_modules). */
export function renderTokensTs(tokens) {
  const { ["$schema-note"]: _note, ...data } = tokens;
  return [
    "// Generated from docs/design/tokens.json by web/scripts/tokens.mjs (`npm run tokens`).",
    "// Do not edit by hand. The design tokens as data, for code that can't use the CSS variables",
    "// (src/styles/tokens.css): the review Function's page, theme-color metas, the OG image.",
    `export const TOKENS = ${JSON.stringify(data, null, 2)} as const;`,
    "",
  ].join("\n");
}

if (import.meta.url === pathToFileURL(process.argv[1]).href) {
  const tokens = JSON.parse(readFileSync(SOURCE, "utf8"));
  writeFileSync(OUT, renderTokensCss(tokens));
  writeFileSync(OUT_TS, renderTokensTs(tokens));
  console.log(`wrote ${OUT} and ${OUT_TS}`);
}
