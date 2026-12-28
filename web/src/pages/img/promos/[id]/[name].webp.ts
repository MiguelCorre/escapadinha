// Fixture builds only: placeholder slides and thumbnails at the contract's paths (see
// src/lib/fixture-images.ts). A build from real data emits nothing here.
import type { APIRoute, GetStaticPaths } from "astro";
import data from "virtual:site-data";
import { fixtureImages, placeholder, type FixtureImage } from "../../../../lib/fixture-images";

export const getStaticPaths = (() => fixtureImages(data)
  .filter((img) => img.ext === "webp")
  .map((img) => ({ params: { id: img.id, name: img.name }, props: { img } }))) satisfies GetStaticPaths;

export const GET: APIRoute<{ img: FixtureImage }> = async ({ props }) =>
  new Response(await placeholder(props.img, "webp"), { headers: { "Content-Type": "image/webp" } });
