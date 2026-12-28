// Social preview cards are static files with the same publication gate as the
// article. A stand-alone Astro build can use branded type without remote photos.
import type { APIRoute, GetStaticPaths } from "astro";
import data from "virtual:site-data";
import { itineraries, tips } from "../../../../collections";
import { ILLUSTRATED_TIPS } from "../../../../lib/article-art";
import { photoOf } from "../../../../lib/photos";
import { renderCard, type ShareCard } from "../../../../lib/share-card";

export const getStaticPaths = (async () => {
  const local: Record<string, string> = JSON.parse(process.env.SITE_ARTICLE_PHOTOS || "{}");
  const guides = (await itineraries()).filter((e) => e.data.reviewed).map((e) => {
    const code = e.data.destination;
    const photo = photoOf(data, code);
    const card: ShareCard = { section: "roteiros", title: e.data.title };
    if (!data.meta.fixture && photo && Object.hasOwn(local, code)) {
      card.image = local[code];
      card.credit = `Foto · ${photo.photographer} / ${photo.source}`;
    }
    return { params: { section: card.section, slug: e.id }, props: { card } };
  });
  const advice = (await tips()).filter((e) => e.data.reviewed).map((e) => {
    const card: ShareCard = { section: "dicas", title: e.data.title };
    if (ILLUSTRATED_TIPS.has(e.id)) card.image = `public/ilustracoes/${e.id}.webp`;
    return { params: { section: card.section, slug: e.id }, props: { card } };
  });
  return [...guides, ...advice];
}) satisfies GetStaticPaths;

export const GET: APIRoute<{ card: ShareCard }> = async ({ props }) =>
  new Response(new Uint8Array(await renderCard(props.card)), { headers: { "Content-Type": "image/jpeg" } });
