// "De → Para" on the home page (D71): pick a departure airport and a destination and open that
// route's page (its calendar, its typical low, its search). The data is the contract's: every
// origin with its active routes, each at the route page's `path` (never built here). Pure and
// browser-safe. The script half reads the page only, stores nothing and calls nobody: it shows
// the destinations of the chosen origin and opens the chosen route's page.
import type { SiteData } from "./contract";
import { folded, statusLine } from "./list-filter";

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

/** Enhance the native selects for long lists. Only the current origin can supply
 * the URL, even if a visitor types a path, markup or an unsupported airport. */
function destinationPicker(form: HTMLFormElement, chosen: () => HTMLSelectElement | null) {
  const trigger = form.querySelector<HTMLButtonElement>("[data-pick]");
  const dialog = form.parentElement?.querySelector<HTMLDialogElement>("[data-picker]");
  if (!trigger || !dialog?.showModal) return () => {};
  const search = dialog.querySelector<HTMLInputElement>("input")!;
  const options = dialog.querySelector<HTMLElement>("[data-options]")!;
  const matches = dialog.querySelector<HTMLElement>("[data-matches]")!;
  const draw = () => {
    const list = chosen();
    if (!list) return;
    const query = folded(search.value);
    const results = [...list.options].filter((opt) =>
      !query || (opt.index !== 0 && folded(opt.text + " " + opt.dataset.airports).includes(query)));
    results.sort((a, b) => Number(!!b.dataset.months || !b.index) - Number(!!a.dataset.months || !a.index));
    matches.textContent = statusLine(results.length, query) || "Os destinos com preços recentes aparecem primeiro.";
    options.replaceChildren(...results.map((opt) => {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = opt.text;
      button.setAttribute("aria-pressed", String(opt.selected));
      if (opt.index) {
        const label = document.createElement("small");
        label.textContent = opt.dataset.months ? opt.dataset.airports ?? "" : "Sem datas recentes";
        button.append(label);
      }
      button.addEventListener("click", () => {
        list.selectedIndex = opt.index;
        list.dispatchEvent(new Event("change"));
        dialog.close();
      });
      return button;
    }));
    options.scrollTop = 0;
  };
  trigger.addEventListener("click", () => {
    search.value = "";
    draw();
    dialog.showModal();
    search.focus();
  });
  search.addEventListener("input", draw);
  dialog.addEventListener("keydown", (event) => {
    const first = options.querySelector("button");
    const current = event.target as HTMLElement;
    if (event.key === "Enter" && current === search) {
      event.preventDefault();
      first?.click();
    } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const down = event.key === "ArrowDown";
      const target = current.parentElement === options
        ? (down ? current.nextElementSibling : current.previousElementSibling)
        : (down ? first : options.lastElementChild);
      (target instanceof HTMLElement ? target : search).focus();
    }
  });
  dialog.querySelector("[data-dismiss]")!.addEventListener("click", () => dialog.close());
  dialog.addEventListener("click", (event) => { if (event.target === dialog) dialog.close(); });
  trigger.hidden = false;
  return () => {
    const opt = chosen()?.selectedOptions[0];
    if (!opt) return;
    trigger.textContent = opt.text;
    trigger.setAttribute("aria-label", `Destino, ${opt.text}. Escolher destino`);
  };
}

/** Wire every [data-route-finder] form: one destination <select> per origin
 * ([data-finder-destinations="<iata>"]), only the chosen origin's shown and enabled; submitting
 * opens the chosen route's page. Without the script the form stays hidden and the fallback
 * links ([data-finder-fallback]) stay. */
export function startRouteFinder(root: Document): void {
  for (const form of root.querySelectorAll<HTMLFormElement>("form[data-route-finder]")) {
    const origin = form.querySelector<HTMLSelectElement>("select[data-finder-origin]");
    const lists = [...form.querySelectorAll<HTMLSelectElement>("select[data-finder-destinations]")];
    const month = form.querySelector<HTMLSelectElement>("select[data-finder-month]");
    if (!origin || lists.length === 0) continue;
    const chosen = () => lists.find((s) => s.dataset.finderDestinations === origin.value) ?? null;
    const refresh = destinationPicker(form, chosen);
    const showMonths = () => {
      refresh();
      if (!month) return;
      const available = chosen()?.selectedOptions[0]?.dataset.months?.split(" ").filter(Boolean) ?? [];
      for (const option of month.options) {
        option.disabled = !!option.value && !available.includes(option.value);
        option.hidden = option.disabled;
      }
      if (!available.includes(month.value)) month.value = "";
      month.disabled = available.length === 0;
      month.options[0].text = month.disabled ? "Sem datas" : "Qualquer mês";
    };
    const show = () => {
      for (const list of lists) {
        const mine = list.dataset.finderDestinations === origin.value;
        list.hidden = !mine;
        list.disabled = !mine;
        for (const label of list.labels ?? []) label.hidden = !mine;
      }
      showMonths();
    };
    origin.addEventListener("change", show);
    for (const list of lists) list.addEventListener("change", showMonths);
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      const path = chosen()?.value ?? "";
      if (!path.startsWith("/") || path.startsWith("//")) return;
      const suffix = month?.value && !month.disabled ? `#mes-${month.value}` : "";
      root.location.assign(path + suffix);
    });
    show();
    form.hidden = false;
    const fallback = form.parentElement?.querySelector<HTMLElement>("[data-finder-fallback]");
    if (fallback) fallback.hidden = true;
  }
}
