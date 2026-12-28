// The promotions' Atom feed (D67, /promos/feed.xml): the live promotions, one entry per
// promotion page (D53), the most recently published first, so a visitor can follow the site
// from a feed reader: no account, no e-mail address, nothing stored. An expired promotion
// leaves the feed (its page stays, D15). Every price keeps what it traces to (D2): the entry
// carries `pn:obs` and `pn:deal`, and the price in the HTML summary sits on its data-obs, as on
// the page; web/test/feed.test.ts checks every amount against the contract. Pure: the endpoint
// (src/pages/promos/feed.xml.ts) only serves the string.
import type { Origin, Promotion, SiteData } from "./contract";
import { BRAND } from "./brand";
import { dropPath } from "./drop-alert";
import { airportLabel, baggageText, dayMonthYear, eur, flightTimes, fromPlace, lisbonTimestamp, nights } from "./format";
import { pagePromotions, promotionView, type PromotionView } from "./promotion";

export const FEED_PATH = "/promos/feed.xml";
export const FEED_TITLE = `${BRAND}: promoções de voos desde Portugal`;
/** What the pages call the feed where they link it. */
export const FEED_LINK_TEXT = "Feed das promoções (Atom)";

export function originFeed(origin: Origin) {
  return {
    path: `${origin.path}feed.xml`,
    title: `${BRAND}: promoções de voos ${fromPlace(origin.name, origin.article)}`,
  };
}

/** A separate subscription. Existing promotion subscribers keep the same scope. */
export function dropFeed(origin?: Origin) {
  const from = origin ? fromPlace(origin.name, origin.article) : "desde Portugal";
  return {
    path: origin ? `${origin.path}descidas.xml` : "/alertas/descidas.xml",
    title: `${BRAND} · Descidas de preço ${from}`,
  };
}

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
  const found = v.foundOn ? ` ${esc(v.foundBy)} ${esc(v.foundOn)}.` : "";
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
export function feedEntries(data: SiteData, origin?: Origin): FeedEntry[] {
  return pagePromotions(data).filter((p) => p.live && (!origin || p.route.startsWith(`${origin.iata}-`)))
    .map((p) => entry(data, p))
    .sort((a, b) => b.updated.localeCompare(a.updated) || b.deal - a.deal);
}

export interface DropEntry extends Omit<FeedEntry, "deal"> {
  reference: number;
  id: string;
}

/** Reuse the whole verified export, not the home page's limited selection.
 * The observation identifies the price across feeds and repeat confirmations.
 * A changed reference can update that item but must not generate a second alert. */
export function dropEntries(data: SiteData, origin?: Origin): DropEntry[] {
  const base = data.meta.base_url;
  const airports = new Map(data.origins.origins.map((o) => [o.iata, o.name]));
  return data.routes.routes.flatMap((route): DropEntry[] => {
    const drop = route.drop;
    if (!drop || route.status !== "active" || (origin && route.origin !== origin.iata)) return [];
    const { current, previous } = drop;
    const from = airports.get(route.origin) ?? route.origin;
    const carrier = data.labels.airlines[current.airline ?? ""] ?? "Ryanair";
    const price = eur(current.price);
    const dates = `${dayMonthYear(current.departure)} a ${dayMonthYear(current.return)}`;
    const airport = current.arrival_airport;
    const arrival = airportLabel(airport, data.labels.airports,
      data.destinations.destinations.find((d) => d.code === route.destination));
    const remote = airport && data.labels.airports[airport]?.remote ? "longe do centro" : "";
    const trip = [`${route.origin} → ${arrival || route.destination}`, remote,
      dates, nights(current.nights), flightTimes(current.times)].filter(Boolean).join(" · ");
    const details = [carrier, "Direto", baggageText(current.baggage, true)].filter(Boolean).join(" · ");
    const referenceAt = drop.previous_seen_at ?? previous.fetched_at;
    return [{
      obs: current.obs, reference: previous.obs,
      id: `${base}${dropFeed().path}#obs-${current.obs}`,
      url: base + dropPath(route.path, current.obs, previous.obs),
      title: `${from} → ${route.city} · Baixou ${drop.percent}% para ${price} ida e volta`,
      updated: drop.seen_at,
      html: `<p>${esc(trip)}.</p><p>${esc(details)}.</p>`
        + `<p>Vimos <span data-obs="${current.obs}">${esc(price)}</span> por pessoa, ida e volta, a ${esc(lisbonTimestamp(drop.seen_at))}.</p>`
        + `<p>O mínimo anterior para os mesmos voos era <span data-obs="${previous.obs}">${esc(eur(previous.price))}</span>, observado a ${esc(lisbonTimestamp(referenceAt))}.</p>`
        + "<p>As observações usam a hora de Lisboa. Os voos usam a hora local. Confirma a disponibilidade e o preço final na companhia.</p>",
    }];
  }).sort((a, b) => b.updated.localeCompare(a.updated) || b.obs - a.obs);
}

/** The Atom document (RFC 4287). With no live promotion the feed is empty and dated by the data. */
export function feedXml(data: SiteData, origin?: Origin): string {
  const entries = feedEntries(data, origin);
  const from = origin ? fromPlace(origin.name, origin.article) : "desde Portugal";
  return atom(data.meta.base_url, {
    ...(origin ? originFeed(origin) : { path: FEED_PATH, title: FEED_TITLE }),
    alternate: origin?.path ?? "/promos/",
    subtitle: `Voos de ida e volta ${from} com preços abaixo do habitual. Só as promoções ativas.`,
    updated: entries[0]?.updated ?? data.meta.generated_at, entries,
  });
}

export function dropFeedXml(data: SiteData, origin?: Origin): string {
  return atom(data.meta.base_url, {
    ...dropFeed(origin), alternate: origin?.path ?? "/alertas/",
    subtitle: "Descidas observadas nos mesmos voos, horários e condições de bagagem. As tarifas podem mudar.",
    updated: data.meta.generated_at, entries: dropEntries(data, origin),
  });
}

interface AtomDocument {
  path: string;
  alternate: string;
  title: string;
  subtitle: string;
  updated: string;
  entries: (FeedEntry | DropEntry)[];
}

function atom(base: string, { path, alternate, title, subtitle, updated, entries }: AtomDocument): string {
  const self = esc(base + path);
  return [
    '<?xml version="1.0" encoding="UTF-8"?>',
    `<feed xmlns="http://www.w3.org/2005/Atom" xmlns:pn="${esc(base)}/ns/feed" xml:lang="pt-PT">`,
    `  <id>${self}</id>`,
    `  <title>${esc(title)}</title>`,
    `  <subtitle>${esc(subtitle)}</subtitle>`,
    `  <link rel="self" type="application/atom+xml" href="${self}"/>`,
    `  <link rel="alternate" type="text/html" href="${esc(base + alternate)}"/>`,
    `  <updated>${esc(updated)}</updated>`,
    `  <author><name>${esc(BRAND)}</name></author>`,
    ...entries.map((e) => [
      "deal" in e ? `  <entry pn:deal="${e.deal}" pn:obs="${e.obs}">`
        : `  <entry pn:previous-obs="${e.reference}" pn:obs="${e.obs}">`,
      `    <id>${esc("id" in e ? e.id : e.url)}</id>`,
      `    <title>${esc(e.title)}</title>`,
      `    <link rel="alternate" type="text/html" href="${esc(e.url)}"/>`,
      ...("deal" in e ? [`    <published>${esc(e.updated)}</published>`] : []),
      `    <updated>${esc(e.updated)}</updated>`,
      `    <summary type="html">${esc(e.html)}</summary>`,
      "  </entry>",
    ].join("\n")),
    "</feed>",
    "",
  ].join("\n");
}
