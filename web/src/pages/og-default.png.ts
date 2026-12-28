// The branded default OpenGraph image (1200×630) for pages without their own: the logo on
// the home page's cobalt, which runs out in the pavement's waves (D79), rendered at build time from
// assets/logo-dark.svg (its wordmark is outlined to paths, so no font is needed). Promotion pages use their rendered og.jpg instead.
import type { APIRoute } from "astro";
import sharp from "sharp";
import logo from "../../../assets/logo-dark.svg?raw";
import { waves } from "../lib/calcada";
import { TOKENS } from "../lib/tokens";

const W = 1200;
const H = 630;

export const GET: APIRoute = async () => {
  const inner = logo
    .replace(/<!--[\s\S]*?-->/g, "")
    .replace(/<title>[\s\S]*?<\/title>/, "")
    .replace(/^[\s\S]*?<svg[^>]*>/, "")
    .replace(/<\/svg>\s*$/, "");
  const scale = 2.2; // logo viewBox is 418×60
  const x = (W - 418 * scale) / 2;
  const { bg, hero } = TOKENS.themes.light;
  const wave = waves();
  const zoom = 1.6;                                   // the waves, larger than on the page
  const waveTop = H - wave.height * zoom;
  const y = (waveTop - 60 * scale) / 2;
  const tiles = Math.ceil(W / (wave.width * zoom));
  // Each path covers three tiles; one every second tile, so the seams overlap.
  const bands = Array.from({ length: Math.ceil(tiles / 2) + 1 }, (_, i) =>
    `<g transform="translate(${2 * i * wave.width} 0)">${wave.paths.map((d) => `<path d="${d}"/>`).join("")}</g>`).join("");
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">
    <rect width="${W}" height="${H}" fill="${bg}"/>
    <rect width="${W}" height="${waveTop + 1}" fill="${hero}"/>
    <g fill="${hero}" transform="translate(0 ${waveTop}) scale(${zoom})">${bands}</g>
    <g transform="translate(${x} ${y}) scale(${scale})">${inner}</g>
  </svg>`;
  const png = await sharp(Buffer.from(svg)).png().toBuffer();
  return new Response(new Uint8Array(png), { headers: { "Content-Type": "image/png" } });
};
