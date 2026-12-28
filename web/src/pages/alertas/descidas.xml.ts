// Separate Atom subscription for automatically observed same-flight drops.
import type { APIRoute } from "astro";
import data from "virtual:site-data";
import { dropFeedXml } from "../../lib/feed";

export const GET: APIRoute = () =>
  new Response(dropFeedXml(data), { headers: { "Content-Type": "application/atom+xml; charset=utf-8" } });
