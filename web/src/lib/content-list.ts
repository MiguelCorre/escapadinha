// An itinerary or a tip as a list shows it (ContentList.astro: the two listings and the home
// page), from entries that passed the review gate (src/collections.ts). Free of astro:content,
// so vitest and tsc check it.
import { contentPath, type Itinerary, type Tip } from "./content";
import type { SiteData } from "./contract";
import { count } from "./format";
import { photoOf, type PhotoView } from "./photos";
import { guideFlights, topicName, type GuideFlight } from "./guide-flights";

export interface ListItem {
  path: string;
  title: string;
  description: string;
  lastChecked?: string;
  /** "Paris · 3 dias" or the tip's topic. */
  meta?: string;
  days?: number;
  flights?: GuideFlight[];
  keywords?: string;
  /** The itinerary's destination photo; undefined on a tip (it has no place for one). */
  photo?: PhotoView | null;
  tipSlug?: string;
}

type Entry<T> = { id: string; data: Pick<T, Extract<keyof T, "title" | "description" | "last_checked" | "destination" | "days">> };

export function itineraryItem(data: SiteData, e: Entry<Itinerary>): ListItem {
  const place = data.destinations.destinations.find((d) => d.code === e.data.destination);
  return {
    path: contentPath("itineraries", e.id), title: e.data.title, description: e.data.description,
    lastChecked: e.data.last_checked,
    meta: [place?.city, count(e.data.days, "dia", "dias")].filter(Boolean).join(" · "),
    days: e.data.days,
    flights: guideFlights(data, e.data.destination, e.data.days),
    keywords: [e.data.destination, place?.city_en, ...(place?.airports ?? [])].filter(Boolean).join(" "),
    photo: photoOf(data, e.data.destination),
  };
}

// The question each tip answers and the terms travellers use for its topic. They are
// searchable only when the article is public.
const related: Record<string, string> = {
  "bagagem-de-mao": "A tua mala cabe na tarifa? mochila cabine medidas tamanho ryanair easyjet tap",
  "check-in-online": "Tens o bilhete. E o cartão de embarque? checkin lugar aeroporto",
  "direitos-dos-passageiros": "O voo foi cancelado. E agora? cancelamento atrasado atraso indemnização reembolso",
  "documentos-para-viajar": "O documento chega para a viagem? passaporte identidade cartão cidadão",
  "esim-ou-roaming": "Antes de comprares um eSIM internet dados móveis telemóvel",
  "seguro-de-viagem": "O que cobre o cartão europeu? CESD saúde",
  "transportes-aeroportos": "Como vais chegar ao aeroporto? metro autocarro comboio transfer centro",
  "aeroportos-secundarios": "O voo barato fica longe? centro low cost",
  "voos-baratos": "Dois voos. Qual compensa? poupar preços promoção alertas",
};

export function readingWords(item: ListItem): string {
  return [item.tipSlug ? "dicas" : "roteiros guias", item.title, item.meta, item.keywords].join(" ");
}

export function tipItem(e: Entry<Tip> & { data: { topic?: string } }): ListItem {
  return { path: contentPath("tips", e.id), title: e.data.title, description: e.data.description,
    meta: topicName(e.data.topic), keywords: related[e.id], lastChecked: e.data.last_checked, tipSlug: e.id };
}
