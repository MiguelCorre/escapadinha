// A destination's photograph on the site (D79): the files the pipeline writes next to the pages
// (destinations.json `photo.images`) and who took it. One place decides whether there is one, so
// every page falls back the same way (DestinationPhoto.astro: the cobalt placeholder). Pure.
import type { Photo, SiteData } from "./contract";

export interface PhotoView {
  large: string;            // /img/destinos/paris.webp, 720 × 900
  small: string;            // /img/destinos/paris-mini.webp, 192 × 192
  photographer: string;
  sourceUrl: string;
  source: string;           // "Pixabay"
}

/** The files' sizes in px, as website/images.py writes them (PHOTO_LARGE, PHOTO_SMALL). */
export const PHOTO_SIZE = { large: { width: 720, height: 900 }, small: { width: 192, height: 192 } } as const;

export function photoView(photo: Photo | null | undefined): PhotoView | null {
  if (!photo?.images) return null;
  return { ...photo.images, photographer: photo.photographer, sourceUrl: photo.source_url, source: photo.source };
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
