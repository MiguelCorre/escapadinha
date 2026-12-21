// An itinerary or a tip as a list shows it (ContentList.astro: the two listings and the home
// page), from entries that passed the review gate (src/collections.ts). Free of astro:content,
// so vitest and tsc check it.
import { contentPath, type Itinerary, type Tip } from "./content";
import type { SiteData } from "./contract";
import { count } from "./format";
import { photoOf, type PhotoView } from "./photos";

export interface ListItem {
  path: string;
  title: string;
  description: string;
  lastChecked?: string;
  /** "Paris · 3 dias"; none on a tip. */
  meta?: string;
  /** The itinerary's destination photo; undefined on a tip (it has no place for one). */
  photo?: PhotoView | null;
}

type Entry<T> = { id: string; data: Pick<T, Extract<keyof T, "title" | "description" | "last_checked" | "destination" | "days">> };

export function itineraryItem(data: SiteData, e: Entry<Itinerary>): ListItem {
  const city = data.destinations.destinations.find((d) => d.code === e.data.destination)?.city;
  return {
    path: contentPath("itineraries", e.id), title: e.data.title, description: e.data.description,
    lastChecked: e.data.last_checked,
    meta: [city, count(e.data.days, "dia", "dias")].filter(Boolean).join(" · "),
    photo: photoOf(data, e.data.destination),
  };
}

export function tipItem(e: Entry<Tip>): ListItem {
  return { path: contentPath("tips", e.id), title: e.data.title, description: e.data.description,
    lastChecked: e.data.last_checked };
}
