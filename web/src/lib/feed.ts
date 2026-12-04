// The promotions' Atom feed (D67, /promos/feed.xml): the live promotions, one entry per
// promotion page (D53), the most recently published first, so a visitor can follow the site
// from a feed reader: no account, no e-mail address, nothing stored. An expired promotion
// leaves the feed (its page stays, D15). Every price keeps what it traces to (D2): the entry
// carries `pn:obs` and `pn:deal`, and the price in the HTML summary sits on its data-obs, as on
// the page; web/test/feed.test.ts checks every amount against the contract. Pure: the endpoint
// (src/pages/promos/feed.xml.ts) only serves the string.
import type { Promotion, SiteData } from "./contract";
import { BRAND } from "./brand";
import { pagePromotions, promotionView, type PromotionView } from "./promotion";

export const FEED_PATH = "/promos/feed.xml";
export const FEED_TITLE = `${BRAND}: promoções de voos desde Portugal`;
/** What the pages call the feed where they link it. */
export const FEED_LINK_TEXT = "Feed das promoções (Atom)";

export interface FeedEntry {
  deal: number;
  obs: number;
  url: string;
  /** "Porto → Milão por 58 € ida e volta": the promotion page's own headline and price. */
  title: string;
  /** When it went live on the site (approved_at), else when it was detected: ISO, UTC. */
  updated: string;
  /** The summary as HTML: the page's one-line summary, the dates, when the price was found. */
  html: string;
}

const ESC: Record<string, string> = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
const esc = (value: string | number) => String(value).replace(/[&<>"']/g, (c) => ESC[c]);

function summaryHtml(v: PromotionView): string {
  const found = v.foundOn ? ` Encontrado por um viajante a ${esc(v.foundOn)}.` : "";
  return `<p>${esc(v.summary.before)} <span data-obs="${v.obs}">${esc(v.price.text)}</span> ${esc(v.summary.after)}</p>`
    + `<p>${esc(v.datesProse)} (${esc(v.nights)}).${found} O preço pode já ter mudado: confirma-o antes de pagar.</p>`;
}

function entry(data: SiteData, p: Promotion): FeedEntry {
  const v = promotionView(data, p);
  return {
    deal: p.id, obs: v.obs, url: `${data.meta.base_url}${p.path}`,
    title: `${v.headline} por ${v.price.text} ida e volta`,
    updated: p.approved_at ?? p.detected_at,
    html: summaryHtml(v),
  };
}

/** The live promotion pages as feed entries, the most recently published first. */
export function feedEntries(data: SiteData): FeedEntry[] {
  return pagePromotions(data).filter((p) => p.live).map((p) => entry(data, p))
    .sort((a, b) => b.updated.localeCompare(a.updated) || b.deal - a.deal);
}

/** The Atom document (RFC 4287). With no live promotion the feed is empty and dated by the data. */
export function feedXml(data: SiteData): string {
  const base = data.meta.base_url;
  const entries = feedEntries(data);
  const updated = entries.reduce((latest, e) => (e.updated > latest ? e.updated : latest), "") || data.meta.generated_at;
  return [
    '<?xml version="1.0" encoding="UTF-8"?>',
    `<feed xmlns="http://www.w3.org/2005/Atom" xmlns:pn="${esc(base)}/ns/feed" xml:lang="pt-PT">`,
    `  <id>${esc(base)}${FEED_PATH}</id>`,
    `  <title>${esc(FEED_TITLE)}</title>`,
    "  <subtitle>Voos de ida e volta desde Portugal bem abaixo do preço habitual de cada rota, revistos por nós. Só as promoções ativas.</subtitle>",
    `  <link rel="self" type="application/atom+xml" href="${esc(base)}${FEED_PATH}"/>`,
    `  <link rel="alternate" type="text/html" href="${esc(base)}/promos/"/>`,
    `  <updated>${esc(updated)}</updated>`,
    `  <author><name>${esc(BRAND)}</name></author>`,
    ...entries.map((e) => [
      `  <entry pn:deal="${e.deal}" pn:obs="${e.obs}">`,
      `    <id>${esc(e.url)}</id>`,
      `    <title>${esc(e.title)}</title>`,
      `    <link rel="alternate" type="text/html" href="${esc(e.url)}"/>`,
      `    <published>${esc(e.updated)}</published>`,
      `    <updated>${esc(e.updated)}</updated>`,
      `    <summary type="html">${esc(e.html)}</summary>`,
      "  </entry>",
    ].join("\n")),
    "</feed>",
    "",
  ].join("\n");
}
