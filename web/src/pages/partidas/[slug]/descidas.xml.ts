import type { APIRoute } from "astro";
import data from "virtual:site-data";
import { dropFeedXml } from "../../../lib/feed";

export function getStaticPaths() {
  return data.origins.origins.map((origin) => ({
    params: { slug: origin.slug }, props: { origin },
  }));
}

export const GET: APIRoute = ({ props }) =>
  new Response(dropFeedXml(data, props.origin), { headers: { "Content-Type": "application/atom+xml; charset=utf-8" } });
