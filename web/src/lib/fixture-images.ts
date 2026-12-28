// Stand-in images for a fixture build only (meta.fixture, D28): the contract's promotion image
// paths (/img/promos/<id>/thumb.webp, slide_NN.webp, og.jpg) and destination photos
// (/img/destinos/<slug>.webp, <slug>-mini.webp, D79) are the pipeline's files, which a fixture
// build doesn't have. Without them the pages' largest image 404s and Lighthouse
// never measures it, so a fixture build draws a placeholder at each path (the photo placeholder
// gradient, from the tokens, generated with sharp: no binary in the repository). A build from real
// data gets none of these routes: the cutover (#23) brings the real files.
import sharp from "sharp";
import type { SiteData } from "./contract";
import { PHOTO_SIZE } from "./photos";
import { TOKENS } from "./tokens";

export interface FixtureImage {
  id: string;           // "3"
  name: string;         // "slide_01", "thumb", "og"
  ext: "webp" | "jpg";
  width: number;
  height: number;
}

const PATH = /^\/img\/promos\/(\d+)\/(thumb|slide_\d{2}|og)\.(webp|jpg)$/;
const SIZE: Record<string, [number, number]> = { thumb: [540, 675], slide: [1080, 1350], og: [1200, 630] };

/** Every image path the fixture promotions name; none unless the data is a fixture. */
export function fixtureImages(data: SiteData): FixtureImage[] {
  if (!data.meta.fixture) return [];
  const found = new Map<string, FixtureImage>();
  for (const p of data.promotions.promotions) {
    const img = p.images;
    for (const src of img ? [img.thumb, img.og, ...img.slides] : []) {
      const m = src ? PATH.exec(src) : null;
      if (!m) continue;
      const [width, height] = SIZE[m[2].startsWith("slide_") ? "slide" : m[2]];
      found.set(src!, { id: m[1], name: m[2], ext: m[3] as FixtureImage["ext"], width, height });
    }
  }
  return [...found.values()];
}

export interface FixturePhoto {
  file: string;         // "paris", "paris-mini"
  width: number;
  height: number;
}

const PHOTO = /^\/img\/destinos\/([a-z0-9-]+)\.webp$/;

/** Every destination photo the fixture names, at each size; none unless the data is a fixture. */
export function fixturePhotos(data: SiteData): FixturePhoto[] {
  if (!data.meta.fixture) return [];
  return data.destinations.destinations.flatMap((d) => (["large", "small", "card", "wide"] as const).flatMap((size) => {
    const m = PHOTO.exec(d.photo?.images?.[size] ?? "");
    return m ? [{ file: m[1], ...PHOTO_SIZE[size] }] : [];
  }));
}

const encoded = new Map<string, Promise<Uint8Array<ArrayBuffer>>>();

/** The placeholder encoded at one size, once per build: every photo of a size is the same. */
export function placeholder({ width, height }: Pick<FixtureImage, "width" | "height">, ext: FixtureImage["ext"]): Promise<Uint8Array<ArrayBuffer>> {
  const key = `${width}x${height}.${ext}`;
  let image = encoded.get(key);
  if (!image) {
    const drawn = sharp(Buffer.from(placeholderSvg({ width, height })));
    image = (ext === "jpg" ? drawn.jpeg({ quality: 70 }) : drawn.webp({ quality: 60 })).toBuffer().then((b) => new Uint8Array(b));
    encoded.set(key, image);
  }
  return image;
}

/** The placeholder's SVG: cobalt to photo scrim, like `.photo-placeholder`. */
function placeholderSvg({ width, height }: Pick<FixtureImage, "width" | "height">): string {
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}">`
    + `<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1">`
    + `<stop offset="0" stop-color="${TOKENS.themes.light.hero}"/><stop offset="1" stop-color="${TOKENS.photo.scrim}"/>`
    + `</linearGradient></defs><rect width="100%" height="100%" fill="url(#g)"/></svg>`;
}
