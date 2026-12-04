// /promos/feed.xml (D67): the live promotions as an Atom feed, built by src/lib/feed.ts from the
// contract. A static file like robots.txt: it sets no cookie and asks nothing of the reader.
import type { APIRoute } from "astro";
import data from "virtual:site-data";
import { feedXml } from "../../lib/feed";

export const GET: APIRoute = () =>
  new Response(feedXml(data), { headers: { "Content-Type": "application/atom+xml; charset=utf-8" } });
