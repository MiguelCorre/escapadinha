// Fixture builds only: a placeholder photo at each destination photo's path (see
// src/lib/fixture-images.ts). A build from real data emits nothing here.
import type { APIRoute, GetStaticPaths } from "astro";
import data from "virtual:site-data";
import { fixturePhotos, placeholder, type FixturePhoto } from "../../../lib/fixture-images";

export const getStaticPaths = (() => fixturePhotos(data)
  .map((photo) => ({ params: { file: photo.file }, props: { photo } }))) satisfies GetStaticPaths;

export const GET: APIRoute<{ photo: FixturePhoto }> = async ({ props }) =>
  new Response(await placeholder(props.photo, "webp"), { headers: { "Content-Type": "image/webp" } });
