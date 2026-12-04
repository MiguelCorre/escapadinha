// "De → Para" on the home page (D71): pick a departure airport and a destination and open that
// route's page (its calendar, its typical low, its search). The data is the contract's: every
// origin with its active routes, each at the route page's `path` (never built here). Pure and
// browser-safe. The script half reads the page only, stores nothing and calls nobody: it shows
// the destinations of the chosen origin and opens the chosen route's page.
import type { SiteData } from "./contract";

export interface FinderDestination {
  /** The destination city as the route names it. */
  name: string;
  /** The route page (routes.json `path`). */
  path: string;
}

export interface FinderOrigin {
  iata: string;
  name: string;
  /** The origin page: the fallback link when the script does not run. */
  path: string;
  /** The origin's active routes, A to Z by city. */
  destinations: FinderDestination[];
}

/** Every origin with an active route, in the contract's order, each with its destinations A to
 * Z. Dormant routes stay out: their pages say there is nothing to show. */
export function finderOrigins(data: SiteData): FinderOrigin[] {
  return data.origins.origins.map((o) => ({
    iata: o.iata, name: o.name, path: o.path,
    destinations: data.routes.routes
      .filter((r) => r.origin === o.iata && r.status === "active")
      .map((r) => ({ name: r.city, path: r.path }))
      .sort((a, b) => a.name.localeCompare(b.name, "pt") || a.path.localeCompare(b.path)),
  })).filter((o) => o.destinations.length > 0);
}

/** Wire every [data-route-finder] form: one destination <select> per origin
 * ([data-finder-destinations="<iata>"]), only the chosen origin's shown and enabled; submitting
 * opens the chosen route's page. Without the script the form stays hidden and the fallback
 * links ([data-finder-fallback]) stay. */
export function startRouteFinder(root: Document): void {
  for (const form of root.querySelectorAll<HTMLFormElement>("form[data-route-finder]")) {
    const origin = form.querySelector<HTMLSelectElement>("select[data-finder-origin]");
    const lists = [...form.querySelectorAll<HTMLSelectElement>("select[data-finder-destinations]")];
    if (!origin || lists.length === 0) continue;
    const chosen = () => lists.find((s) => s.dataset.finderDestinations === origin.value) ?? null;
    const show = () => {
      for (const list of lists) {
        const mine = list.dataset.finderDestinations === origin.value;
        list.hidden = !mine;
        list.disabled = !mine;
      }
    };
    origin.addEventListener("change", show);
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      const path = chosen()?.value ?? "";
      if (path.startsWith("/")) root.location.assign(path);
    });
    show();
    form.hidden = false;
    const fallback = form.parentElement?.querySelector<HTMLElement>("[data-finder-fallback]");
    if (fallback) fallback.hidden = true;
  }
}
