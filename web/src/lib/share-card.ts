// Build-time only. The same local OFL type as the site, outlined so a CI
// host needs no installed fonts. Titles and credits never enter XML as text.
import { readFileSync } from "node:fs";
import { create, type Font } from "fontkit";
import sharp from "sharp";
import logo from "../../../assets/logo-dark.svg?raw";
import { waves } from "./calcada";
import { TOKENS } from "./tokens";

export interface ShareCard {
  title: string;
  section: "roteiros" | "dicas";
  image?: string;
  credit?: string;
}

const W = 1200, H = 630, RIGHT = 474;
const C = TOKENS.themes.light;
const ink = C["on-hero"];
const logoPaths = logo.replace(/<!--[\s\S]*?-->/g, "").replace(/<title>[\s\S]*?<\/title>/, "")
  .replace(/^[\s\S]*?<svg[^>]*>/, "").replace(/<\/svg>\s*$/, "");

function face(file: string, wght: number, opsz: number): Font {
  const font = create(readFileSync(`../assets/fonts/${file}.woff2`));
  if (!("getVariation" in font)) throw new Error(`Expected a single font in ${file}`);
  return font.getVariation({ wght, opsz });
}
const display = face("Fraunces-Roman", 550, 108);
const italic = face("Fraunces-Italic", 510, 108);
const small = face("SourceSerif4-Roman", 590, 18);

function width(font: Font, value: string, size: number): number {
  return font.layout(value).advanceWidth * size / font.unitsPerEm;
}

function lettering(font: Font, value: string, size: number, x: number, y: number, fill: string): string {
  const run = font.layout(value);
  let pen = 0;
  const scale = size / font.unitsPerEm;
  const paths = run.glyphs.map((glyph, i) => {
    const { xOffset, yOffset, xAdvance } = run.positions[i];
    const move = `translate(${pen + xOffset} ${yOffset})`;
    pen += xAdvance;
    return `<path transform="${move}" d="${glyph.path.toSVG()}"/>`;
  });
  return `<g transform="translate(${x} ${y}) scale(${scale} ${-scale})" fill="${fill}">${paths.join("")}</g>`;
}

/** Keep short prepositions with the next word. An unusually long word must
 * fit too, otherwise it could disappear under the image on the right. */
export function titleLines(title: string, maxWidth: number) {
  const suffix = /^(.+) (em \d+ dias?)$/.exec(title);
  const words = title.replace(/\b(de|da|do|a|o|em|e|ou|para) /gi, "$1\u00a0").split(" ");
  for (let size = 105; size >= 24; size -= 2) {
    const lines: string[] = [];
    if (suffix && width(display, suffix[1], size) <= maxWidth && width(italic, suffix[2], size) <= maxWidth) {
      return { size, lines: [suffix[1], suffix[2]], duration: true };
    }
    if (suffix && size > 67) continue;
    for (const word of words) {
      const current = lines.at(-1);
      const next = current ? `${current} ${word}` : word;
      if (current && width(display, next, size) <= maxWidth) lines[lines.length - 1] = next;
      else lines.push(word);
    }
    if (size * lines.length <= 267 && lines.every((l) => width(display, l, size) <= maxWidth)) {
      return { size, lines, duration: false };
    }
  }
  throw new Error(`Article title too long for the share card: ${title}`);
}

function panel(card: ShareCard, withImage: boolean): Buffer {
  const edge = withImage ? W - RIGHT : W;
  const { size, lines, duration } = titleLines(card.title, edge - 134);
  const label = card.section === "roteiros" ? "ROTEIROS" : "DICAS DE VIAGEM";
  const wave = waves();
  const tiles = Array.from({ length: Math.ceil(edge / (wave.width * 2)) + 1 }, (_, i) =>
    `<g transform="translate(${i * wave.width * 2} 0)">${wave.paths.map((d) => `<path d="${d}"/>`).join("")}</g>`);
  const heading = lines.map((line, i) => lettering(
    duration && i === 1 ? italic : display, line, size, 60,
    360 + (i - (lines.length - 1) / 2) * size * 1.035 + size * 0.26, ink));
  let credit = "";
  if (withImage && card.credit) {
    const size = Math.min(20, 430 / width(small, card.credit, 1));
    credit = `<rect x="${edge}" y="582" width="${RIGHT}" height="48" fill="${C.ink}" opacity=".79"/>
      ${lettering(small, card.credit, size, edge + 22, 613, ink)}`;
  }
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}">
    <defs><clipPath id="left"><rect width="${edge}" height="${H}"/></clipPath></defs>
    <g clip-path="url(#left)">
      <rect width="${edge}" height="${H}" fill="${C.hero}"/>
      <g transform="translate(60 54) scale(.8)">${logoPaths}</g>
      <rect x="61" y="156" width="56" height="5" rx="2.5" fill="${C.spot}"/>
      ${lettering(small, label, 25, 135, 167, C["on-hero-muted"])}
      ${heading.join("")}
      <g fill="${ink}" transform="translate(0 544) scale(1.25)">${tiles.join("")}</g>
    </g>
    ${credit}
  </svg>`;
  return Buffer.from(svg);
}

export async function renderCard(card: ShareCard): Promise<Buffer> {
  const photo = card.image ? await sharp(card.image).resize(RIGHT, H, { fit: "cover" }).png().toBuffer() : null;
  return sharp({ create: { width: W, height: H, channels: 3, background: C.hero } })
    .composite([...(photo ? [{ input: photo, left: W - RIGHT, top: 0 }] : []),
      { input: panel(card, !!photo), left: 0, top: 0 }])
    .jpeg({ quality: 87, mozjpeg: true }).toBuffer();
}
