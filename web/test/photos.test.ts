// Destination photos (D79): src/lib/photos.ts and content-list.ts on made-up data, then the built
// pages: a large photo always says who took it, a missing one never leaves a broken image.
import { describe, expect, it } from "vitest";
import type { Destination, Photo, SiteData } from "../src/lib/contract";
import { itineraryItem, tipItem } from "../src/lib/content-list";
import { PHOTO_SIZE, photoOf, photoPosition, photoView, smallPhotos } from "../src/lib/photos";
import { FIXTURES_DIR, loadSiteData } from "../src/lib/site-data";
import { tripDatesHtml } from "../src/lib/trip-dates";
import { page, text } from "./html";

const fixture = loadSiteData(FIXTURES_DIR);
const images = { large: "/img/destinos/roma.webp", small: "/img/destinos/roma-mini.webp" };
const photo = { photographer: "Ana", source: "Pixabay", source_url: "https://example.com/foto", images } as Photo;
const withPhotos = (photos: Record<string, Photo | null>): SiteData => ({
  ...fixture,
  destinations: { ...fixture.destinations, destinations: Object.entries(photos).map(([code, p]) => (
    { ...fixture.destinations.destinations[0], code, city: code === "ROM" ? "Roma" : code, photo: p } as Destination)) },
});

describe("photoView", () => {
  it("uses the reviewed position in the export and centres older images", () => {
    expect(photoPosition(photoView({ ...photo, focus_y: 62 })!.focusY)).toBe("center 62%");
    expect(photoPosition(photoView({ ...photo, focus_y: 0 })!.focusY)).toBe("center 0%");
    expect(photoPosition(photoView(photo)!.focusY)).toBe("center");
  });
  it("has the two files and the credit", () => {
    expect(photoView(photo)).toEqual({ ...images, photographer: "Ana", source: "Pixabay", sourceUrl: "https://example.com/foto" });
  });

  it("is null without a photo, or in an export made before the site had its files", () => {
    expect(photoView(null)).toBeNull();
    expect(photoView(undefined)).toBeNull();
    expect(photoView({ ...photo, images: undefined } as Photo)).toBeNull();
  });
});

describe("photos of a list", () => {
  const data = withPhotos({ ROM: photo, OSL: null });

  it("are found by destination code; a destination without one is left out", () => {
    expect(photoOf(data, "ROM")!.large).toBe(images.large);
    expect(photoOf(data, "OSL")).toBeNull();
    expect(photoOf(data, "XXX")).toBeNull();
    expect(smallPhotos(data, ["ROM", "OSL", "XXX"])).toEqual({ ROM: images.small });
  });

  it("go with an itinerary, with its city and days; a tip has no photo", () => {
    const base = { title: "T", description: "D", last_checked: "2026-12-04" };
    expect(itineraryItem(data, { id: "roma", data: { ...base, destination: "ROM", days: 3 } })).toMatchObject({
      path: "/roteiros/roma/", meta: "Roma · 3 dias", photo: { small: images.small }, lastChecked: "2026-12-04",
    });
    expect(itineraryItem(data, { id: "x", data: { ...base, destination: "XXX", days: 1 } })).toMatchObject({ meta: "1 dia", photo: null });
    expect(tipItem({ id: "dica", data: base }).photo).toBeUndefined();
  });
});

describe("tripDatesHtml", () => {
  it("lets the line break between the dates, never inside one", () => {
    expect(tripDatesHtml("dom, 13 dez → qua, 16 dez", "3 noites")).toBe(
      '<span class="whitespace-nowrap">dom, 13 dez →</span> <span class="whitespace-nowrap">qua, 16 dez</span> '
      + '<span class="whitespace-nowrap font-normal text-muted">· 3 noites</span>');
    expect(tripDatesHtml("dom, 13 dez → qua, 16 dez")).not.toContain("·");
  });
});

describe("built pages", () => {
  it("credit every large photo and give it its size, so nothing moves while it loads", () => {
    for (const path of ["/voos/lisboa-paris/", "/destinos/paris/", "/roteiros/paris-em-3-dias/"]) {
      const figure = page(path).querySelector("figure[data-photo]")!;
      const img = figure.querySelector("img")!;
      const source = figure.querySelector("picture source")!;
      expect(source.getAttribute("media")).toBe("(width < 48rem)");
      expect(source.getAttribute("srcset")).toBe("/img/destinos/paris-capa.webp");
      expect([source.getAttribute("width"), source.getAttribute("height")]).toEqual(["720", "360"]);
      expect(img.getAttribute("fetchpriority")).toBe("high");
      expect(img.getAttribute("src"), path).toMatch(/^\/img\/destinos\/[a-z-]+\.webp$/);
      expect([img.getAttribute("width"), img.getAttribute("height")], path)
        .toEqual([String(PHOTO_SIZE.large.width), String(PHOTO_SIZE.large.height)]);
      expect(text(figure.querySelector("[data-photo-credit]")!), path).toMatch(/^Foto: .+ · Pixabay$/);
    }
  });
});
