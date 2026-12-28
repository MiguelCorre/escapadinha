// The price traceability checker (D2) shared by traceability.test.ts (the fixture build) and
// scale.test.ts (the synthetic build at full size). The rules are in traceability.test.ts.
import { parse, type HTMLElement } from "node-html-parser";
import type { SiteData } from "../src/lib/contract";

// "58 €", "85,40 €", "58€", "€58" with a normal or no-break space.
const PRICE = /(\d+(?:,\d{1,2})?)[  ]?€|€[  ]?(\d+(?:,\d{1,2})?)/g;
const REF_ATTRS = ["data-obs", "data-deal", "data-route"];
const cents = (value: number) => Math.round(value * 100);

export interface Amounts {
  obs: Map<number, Set<number>>;
  deal: Map<number, Set<number>>;
  route: Map<string, Set<number>>;
}

function add<K>(map: Map<K, Set<number>>, key: K, eur: number | null | undefined) {
  if (!map.has(key)) map.set(key, new Set());
  if (eur != null) map.get(key)!.add(cents(eur));
}

export function traceableAmounts(data: SiteData): Amounts {
  const a: Amounts = { obs: new Map(), deal: new Map(), route: new Map() };
  for (const p of data.promotions.promotions) {
    add(a.obs, p.offer.obs, p.offer.price);
    add(a.deal, p.id, p.offer.price);
    add(a.deal, p.id, p.typical_low);
    if (p.expired?.latest) {
      add(a.obs, p.expired.latest.obs, p.expired.latest.price);
      add(a.deal, p.id, p.expired.latest.price);
    }
    if (p.latest) {                         // D53: the latest verified price, on its observation
      add(a.obs, p.latest.obs, p.latest.price);
      add(a.deal, p.id, p.latest.price);
    }
    for (const seen of p.also_seen ?? []) add(a.obs, seen.obs, seen.eur);   // D47: "Também visto"
  }
  for (const r of data.routes.routes) {
    add(a.route, r.key, null);
    for (const m of r.months) {
      add(a.route, r.key, m.typical_low);
      add(a.route, r.key, m.average);
    }
    if (r.cheapest) {
      add(a.route, r.key, r.cheapest.price);
      add(a.obs, r.cheapest.obs, r.cheapest.price);
    }
    for (const day of r.calendar) add(a.obs, day.obs, day.price);
    if (r.drop) {
      for (const o of [r.drop.previous, r.drop.current]) add(a.obs, o.obs, o.price);
      for (const { quote } of r.drop.week ?? []) if (quote) add(a.obs, quote.obs, quote.price);
    }
  }
  for (const file of Object.values(data.lowPrices)) {
    for (const row of file.rows) add(a.obs, row[0], row[2]);
  }
  return a;
}

function nearestRefs(el: HTMLElement | null): HTMLElement | null {
  for (let e = el; e; e = e.parentNode as HTMLElement | null) {
    if (typeof e.hasAttribute === "function" && REF_ATTRS.some((attr) => e.hasAttribute(attr))) return e;
  }
  return null;
}

function allowed(refs: HTMLElement | null, amounts: Amounts): { ok: Set<number>; unknown: string[] } {
  const ok = new Set<number>();
  const unknown: string[] = [];
  if (!refs) return { ok, unknown };
  const take = <K>(map: Map<K, Set<number>>, attr: string, key: K) => {
    const set = map.get(key);
    if (!set) unknown.push(`${attr}="${key}"`);
    else set.forEach((c) => ok.add(c));
  };
  const obs = refs.getAttribute("data-obs");
  const deal = refs.getAttribute("data-deal");
  const route = refs.getAttribute("data-route");
  if (obs) take(amounts.obs, "data-obs", Number(obs));
  if (deal) take(amounts.deal, "data-deal", Number(deal));
  if (route) take(amounts.route, "data-route", route);
  return { ok, unknown };
}

/** Untraceable prices on one page (its HTML, or the page already parsed): "<price> in <where>: <why>". */
export function untraceable(page: string | HTMLElement, amounts: Amounts): { checked: number; problems: string[] } {
  const root = typeof page === "string" ? parse(page, { comment: false }) : page;
  const problems: string[] = [];
  let checked = 0;
  const check = (value: string, owner: HTMLElement, where: string) => {
    for (const m of value.matchAll(PRICE)) {
      checked += 1;
      const amount = cents(Number((m[1] ?? m[2]).replace(",", ".")));
      const refs = nearestRefs(owner);
      const { ok, unknown } = allowed(refs, amounts);
      if (!refs) problems.push(`${m[0]} in ${where}: no data-obs/data-deal/data-route around it`);
      else if (unknown.length) problems.push(`${m[0]} in ${where}: unknown ${unknown.join(", ")}`);
      else if (!ok.has(amount)) problems.push(`${m[0]} in ${where}: not an amount of ${refs.rawTagName} ${REF_ATTRS.filter((x) => refs.hasAttribute(x)).map((x) => `${x}="${refs.getAttribute(x)}"`).join(" ")}`);
    }
  };
  // A price may be split over elements ("86<span>&nbsp;€</span>"), so prices are matched in an
  // element's whole text; a match belongs to the deepest element whose text contains all of it.
  // Structured data (D34): every "price" (or lowPrice/highPrice) in a JSON-LD block counts as a
  // price shown on the page and must be an amount of the block's own data-obs/data-deal/data-route.
  const checkJsonLd = (el: HTMLElement) => {
    const visit = (node: unknown) => {
      if (typeof node === "string") return check(node, el, "JSON-LD text");   // "69 €" in a description
      if (Array.isArray(node)) return node.forEach(visit);
      if (!node || typeof node !== "object") return;
      for (const [key, value] of Object.entries(node)) {
        if (/^(price|lowPrice|highPrice)$/.test(key)) {
          checked += 1;
          const refs = nearestRefs(el);
          const { ok, unknown } = allowed(refs, amounts);
          const where = `JSON-LD ${key} ${JSON.stringify(value)}`;
          if (typeof value !== "number") problems.push(`${where}: not a number`);
          else if (!refs) problems.push(`${where}: no data-obs/data-deal/data-route on its <script>`);
          else if (unknown.length) problems.push(`${where}: unknown ${unknown.join(", ")}`);
          else if (!ok.has(cents(value))) problems.push(`${where}: not an amount of its references`);
        } else visit(value);
      }
    };
    visit(JSON.parse(el.textContent));
  };
  /** Checks `el` and what is inside it; returns its text, without scripts and styles. */
  const walk = (el: HTMLElement): string => {
    if (el.rawTagName === "script" && el.getAttribute("type") === "application/ld+json") checkJsonLd(el);
    if (el.rawTagName === "script" || el.rawTagName === "style") return "";
    for (const [name, value] of Object.entries(el.attributes ?? {})) check(value, el, `${name} of <${el.rawTagName}>`);
    const spans: { start: number; end: number; element: boolean }[] = [];
    let text = "";
    for (const child of el.childNodes) {
      const t = child.nodeType === 1 ? walk(child as HTMLElement) : child.text;
      spans.push({ start: text.length, end: text.length + t.length, element: child.nodeType === 1 });
      text += t;
    }
    for (const m of text.matchAll(PRICE)) {
      const start = m.index!;
      const end = start + m[0].length;
      if (spans.some((s) => s.element && s.start <= start && end <= s.end)) continue; // a child's
      check(m[0], el, `text of <${el.rawTagName}>`);
    }
    return el.rawTagName === "br" ? "\n" : text;      // "1<br>86 €" is not 186 €
  };
  walk(root);
  return { checked, problems };
}
