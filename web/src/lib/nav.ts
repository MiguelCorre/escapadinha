// The main menu (D67): every section of the site by name, and which one a page belongs to, so
// the menu marks where the visitor is. Pure: Base.astro renders it, vitest checks it.

export type NavKey = "promos" | "explorar" | "partidas" | "destinos" | "roteiros" | "dicas";

export interface NavItem {
  key: NavKey;
  label: string;
  href: string;
  /** Path prefixes of the pages in this section, besides `href` itself. */
  prefixes: string[];
}

/** In menu order. "Promoções" opens the home page's live list (D60); the pontes and the school
 * breaks are the explorer's own pages; a route page sits under its origin (its breadcrumb). */
export const NAV: NavItem[] = [
  { key: "promos", label: "Promoções", href: "/#promocoes", prefixes: ["/promos/", "/alertas/"] },
  { key: "explorar", label: "Explorar", href: "/explorar/", prefixes: ["/explorar/", "/pontes/", "/ferias-escolares/"] },
  { key: "partidas", label: "Partidas", href: "/partidas/", prefixes: ["/partidas/", "/voos/"] },
  { key: "destinos", label: "Destinos", href: "/destinos/", prefixes: ["/destinos/"] },
  { key: "roteiros", label: "Roteiros", href: "/roteiros/", prefixes: ["/roteiros/"] },
  { key: "dicas", label: "Dicas", href: "/dicas/", prefixes: ["/dicas/"] },
];

/** The section of a site path, or null (the About and Privacy pages, the 404 page). */
export function navSection(path: string | null): NavKey | null {
  if (path == null) return null;
  if (path === "/") return "promos";
  return NAV.find((item) => item.prefixes.some((prefix) => path.startsWith(prefix)))?.key ?? null;
}
