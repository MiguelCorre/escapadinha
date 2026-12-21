// Fixture builds only: a placeholder photo at each destination photo's path (see
// src/lib/fixture-images.ts). A build from real data emits nothing here.
import type { APIRoute, GetStaticPaths } from "astro";
import sharp from "sharp";
import data from "virtual:site-data";
import { fixturePhotos, placeholderSvg, type FixturePhoto } from "../../../lib/fixture-images";

export const getStaticPaths = (() => fixturePhotos(data)
  .map((photo) => ({ params: { file: photo.file }, props: { photo } }))) satisfies GetStaticPaths;

export const GET: APIRoute<{ photo: FixturePhoto }> = async ({ props }) => {
  const webp = await sharp(Buffer.from(placeholderSvg(props.photo))).webp({ quality: 60 }).toBuffer();
  return new Response(new Uint8Array(webp), { headers: { "Content-Type": "image/webp" } });
};
