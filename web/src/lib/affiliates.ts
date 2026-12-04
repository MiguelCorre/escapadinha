// Affiliate blocks in itineraries and tips (#18, D37): eSIM, travel insurance and activities.
// Authors place <EsimBlock />, <InsuranceBlock /> or <ActivitiesBlock /> in the MDX body and list
// the programme in the front matter (`affiliates:`); the pipeline creates the tracked link for the
// article (partner links API, website Project, sub_id per article) and exports it in
// affiliates.json. Which brand a programme is lives in config.yaml, never here: a block of a
// programme not configured (or still without a link) renders nothing and the build warns.
import type { Destination, Programme, SiteData } from "./contract";
import { partnerLink } from "./cta";
import { atPlace } from "./format";

export const PROGRAMMES = ["esim", "insurance", "activities"] as const satisfies readonly Programme[];

/** The article a block is rendered in, set by its page (Astro.locals, see env.d.ts). */
export interface ArticleRef {
  /** "<collection>/<entry id>": how affiliates.json names it. */
  key: string;
  /** The programmes its front matter lists. */
  affiliates: readonly string[];
}

/** Each block's pt-PT copy; the brand comes from the contract. */
export const BLOCK_COPY: Record<Programme, { title: string; text: (brand: string) => string; cta: (brand: string) => string }> = {
  esim: {
    title: "Internet no telemóvel",
    text: (brand) => `Com um eSIM da ${brand} tens dados móveis assim que aterras, sem trocar de cartão `
      + "nem pagar roaming. Instala-o antes de partir e confirma que o teu telemóvel é compatível.",
    cta: (brand) => `Ver eSIM da ${brand}`,
  },
  insurance: {
    title: "Seguro de viagem",
    text: (brand) => `Um seguro de viagem da ${brand} cobre despesas médicas, bagagem e cancelamentos. `
      + "Lê o que cada cobertura inclui antes de escolher.",
    cta: (brand) => `Ver seguros da ${brand}`,
  },
  activities: {
    title: "Bilhetes para museus e atrações",
    text: (brand) => `Reserva na ${brand} os bilhetes dos museus e atrações mais procurados e evita as filas `
      + "à entrada. Confirma horários e dias de fecho no site oficial.",
    cta: (brand) => `Ver atividades na ${brand}`,
  },
};

export interface Block {
  programme: Programme;
  title: string;
  text: string;
  href: string;
  cta: string;
  rel: string;
  disclosure: string;
}

/** A block, or why it renders nothing (for the build's warning). */
export type BlockResult = { block: Block } | { warning: string };

/**
 * The block of `programme` in `article`. Throws (the build stops) on an author's mistake: a block
 * outside an article, or of a programme its front matter does not list. A programme not
 * configured, or a link not created yet, is not a mistake: no block, and a warning. A block is
 * never shown without labels.json's disclosure.affiliate (one export carries both).
 */
export function affiliateBlock(data: Pick<SiteData, "affiliates" | "labels">, article: ArticleRef | undefined,
  programme: Programme): BlockResult {
  if (!article) throw new Error(`the ${programme} block can only be placed in an itinerary or a tip`);
  if (!article.affiliates.includes(programme)) {
    throw new Error(`${article.key}: the ${programme} block needs "${programme}" in the front matter's affiliates`);
  }
  const brand = data.affiliates.programmes[programme]?.brand;
  if (!brand) {
    return { warning: `${article.key}: ${programme} block not shown: no programme configured (config.yaml affiliate.programmes.${programme})` };
  }
  const link = data.affiliates.links.find((l) => l.article === article.key && l.programme === programme);
  if (!link) {
    return { warning: `${article.key}: ${programme} block not shown: no tracked link yet (created by the next full path's export)` };
  }
  const disclosure = data.labels.disclosure.affiliate;
  if (!disclosure) throw new Error(`${article.key}: labels.json has no disclosure.affiliate for the ${programme} block`);
  const copy = BLOCK_COPY[programme];
  return {
    block: {
      programme, title: copy.title, text: copy.text(brand), ...partnerLink(link.url), cta: copy.cta(brand),
      disclosure,
    },
  };
}

/** "Onde ficar" (D73): the hotel partner's page about a destination. */
export interface StayLink {
  title: string;
  text: string;
  href: string;
  cta: string;
  rel: string;
  disclosure: string;
}

/**
 * The hotel link of a destination, or null: no destination programme configured (config.yaml
 * affiliate.programmes.hotels), or no tracked link for this city (created by a full path's
 * export, within the run's link budget). The link is the contract's, never built here, and it
 * is never shown without labels.json's disclosure.affiliate. No price: the partner's are its own.
 */
export function stayLink(data: Pick<SiteData, "affiliates" | "labels">,
  destination: Pick<Destination, "code" | "city" | "article">): StayLink | null {
  const brand = data.affiliates.programmes.hotels?.brand;
  const link = data.affiliates.destinations?.find((l) => l.destination === destination.code && l.programme === "hotels");
  if (!brand || !link) return null;
  const disclosure = data.labels.disclosure.affiliate;
  if (!disclosure) throw new Error(`${destination.code}: labels.json has no disclosure.affiliate for the hotel link`);
  const where = atPlace("em", { name: destination.city, article: destination.article });
  return {
    title: "Onde ficar",
    text: `Procura alojamento ${where} para as tuas datas na ${brand}. Os preços e a reserva são do site parceiro: `
      + "confirma o valor final e as condições de cancelamento antes de pagar.",
    ...partnerLink(link.url), cta: `Ver hotéis ${where} na ${brand}`,
    disclosure,
  };
}
