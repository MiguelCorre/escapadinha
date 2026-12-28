// One public, static Atom document per origin, even between promotions.
import type { APIRoute } from "astro";
import data from "virtual:site-data";
import { feedXml } from "../../../lib/feed";

export function getStaticPaths() {
  return data.origins.origins.map((origin) => ({
    params: { slug: origin.slug }, props: { origin },
  }));
}

export const GET: APIRoute = ({ props }) =>
  new Response(feedXml(data, props.origin), { headers: { "Content-Type": "application/atom+xml; charset=utf-8" } });
