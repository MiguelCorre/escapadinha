// A destination's photograph on the site (D79): the files the pipeline writes next to the pages
// (destinations.json `photo.images`) and who took it. One place decides whether there is one, so
// every page falls back the same way (DestinationPhoto.astro: the cobalt placeholder). Pure.
import type { Photo, SiteData } from "./contract";

export interface PhotoView {
  large: string;            // /img/destinos/paris.webp, 720 × 900
  wide?: string;            // /img/destinos/paris-capa.webp, 720 × 360
  focusY?: number;          // same CSS position used by the wide crop
  card?: string;            // /img/destinos/paris-cartao.webp, 360 × 450
  small: string;            // /img/destinos/paris-mini.webp, 192 × 192
  photographer: string;
  sourceUrl: string;
  source: string;           // "Pixabay"
}

/** The files' sizes in px, as website/images.py writes them. */
export const PHOTO_SIZE = {
  large: { width: 720, height: 900 }, wide: { width: 720, height: 360 },
  card: { width: 360, height: 450 }, small: { width: 192, height: 192 },
} as const;

export function photoPosition(focusY?: number): string {
  return focusY == null || focusY === 50 ? "center" : `center ${focusY}%`;
}

export function photoView(photo: Photo | null | undefined): PhotoView | null {
  if (!photo?.images) return null;
  return { ...photo.images, focusY: photo.focus_y, photographer: photo.photographer, sourceUrl: photo.source_url, source: photo.source };
}

/** The photo of the destination with this code ("PAR"); null without one. */
export function photoOf(data: SiteData, code: string): PhotoView | null {
  return photoView(data.destinations.destinations.find((d) => d.code === code)?.photo);
}

/** Destination code -> its small photo, for the rows drawn from a map of names (low-prices.ts). */
export function smallPhotos(data: SiteData, codes: Iterable<string>): Record<string, string> {
  const out: Record<string, string> = {};
  for (const code of codes) {
    const photo = photoOf(data, code);
    if (photo) out[code] = photo.small;
  }
  return out;
}
