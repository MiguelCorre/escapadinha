// The explorer's client island (D31): makes the filter form work (the page hides it when
// JavaScript is off, in <noscript>, so it takes its place from the first paint: no layout shift),
// loads the chosen origin's low prices on first use (/explorar/dados/<ORIGIN>.json, cached) and redraws
// the list with the same rules and HTML as the server (explorer.ts). Without JavaScript the
// page keeps its server-rendered default list.
import type { IslandConfig, OriginFile } from "./explorer-data";
import type { Filters, Order } from "./explorer";
import { upgradeFoundAt } from "./found-ago";

function num(value: FormDataEntryValue | null): number | null {
  const n = Number(value);
  return value === null || value === "" || !Number.isFinite(n) || n <= 0 ? null : n;
}

function filtersOf(form: HTMLFormElement): Filters {
  const f = new FormData(form);
  return {
    maxPrice: num(f.get("orcamento")),
    month: (f.get("mes") as string) || null,
    earliest: (f.get("ida") as string) || null,
    latest: (f.get("volta") as string) || null,
    minNights: num(f.get("noites_min")),
    maxNights: num(f.get("noites_max")),
    directOnly: f.has("diretos"),
    weekendOnly: f.has("fim_de_semana"),
    fridayEvening: f.has("sexta"),
    ponte: (f.get("ponte") as string) || null,
    ferias: (f.get("ferias") as string) || null,
  };
}

const fieldNames = new Map(Object.entries({
  origem: "partida", mes: "mês", ponte: "ponte", ferias: "férias escolares", orcamento: "orçamento",
  noites_min: "mínimo de noites", noites_max: "máximo de noites", ida: "ida", volta: "regresso",
  diretos: "voos diretos", fim_de_semana: "fim de semana", sexta: "sexta à tarde",
  mostrar: "tipo de preços", ordem: "ordenação",
}));

/** Ignore tracking parameters. A missing holiday (even its entire select) must
 * not silently turn a shared link into an unrestricted search. */
export function restoreSearch(form: HTMLFormElement, query: URLSearchParams): Set<string> {
  const missing = new Set([...fieldNames.keys()].filter((name) => query.get(name)));
  for (const control of form.querySelectorAll<HTMLInputElement | HTMLSelectElement>("[name]")) {
    const value = query.get(control.name);
    if (!value || query.getAll(control.name).length !== 1) continue;
    if (control instanceof HTMLSelectElement) {
      if (![...control.options].some((o) => o.value === value)) continue;
      control.value = value;
    } else if (control.type === "checkbox") {
      if (value !== "0" && value !== "1") continue;
      control.checked = value === "1";
    } else if (control.type === "radio") {
      if (control.value !== value) continue;
      control.checked = true;
    } else if (control.type === "date") {
      if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) continue;
      control.value = value;
      if (!control.value) continue;
    } else if (/^[1-9]\d{0,6}$/.test(value) && (!control.max || +value <= +control.max)) control.value = value;
    else continue;
    missing.delete(control.name);
  }
  if (query.get("ferias") && query.get("ponte")) missing.add("ferias");
  return missing;
}

export function searchQuery(fields: FormData): string {
  const params = new URLSearchParams();
  for (const [key, value] of fields) {
    if (typeof value !== "string" || !value || value === "preco" || value === "baixos") continue;
    params.set(key, value === "on" ? "1" : value);
  }
  return params.toString();
}

export function start(): void {
  const form = document.querySelector<HTMLFormElement>("form#explorer");
  const list = document.getElementById("explorer-results");
  const status = document.getElementById("explorer-status");
  const configEl = document.getElementById("explorer-config");
  if (!form || !list || !status || !configEl) return;
  const config = JSON.parse(configEl.textContent ?? "{}") as IslandConfig;
  const cache = new Map<string, Promise<OriginFile>>();
  const load = (origin: IslandConfig["origins"][number]) => {
    if (!cache.has(origin.iata)) {
      cache.set(origin.iata, fetch(origin.file).then(async (response) => {
        if (!response.ok) throw new Error(String(response.status));
        const file = await response.json() as OriginFile;
        if (file.origin !== origin.iata) throw new Error("origin");
        return file;
      }));
    }
    return cache.get(origin.iata)!;
  };
  const select = (name: string) => form.querySelector<HTMLSelectElement>(`select[name="${name}"]`)!;
  const empty = document.getElementById("explorer-empty")!;
  const broaden = empty.querySelector<HTMLButtonElement>("[data-broaden]")!;
  const nearby = empty.querySelector<HTMLAnchorElement>("[data-nearby]")!;
  const partner = document.getElementById("explorer-partner")!;
  const copied = document.getElementById("copy-status")!;
  const copy = form.querySelector<HTMLButtonElement>("[data-copy]")!;
  const warning = form.querySelector<HTMLElement>("[data-old-search]")!;
  const revise = warning.querySelector<HTMLButtonElement>("button")!;
  const params = new URLSearchParams(location.search);
  if (params.size) form.reset();
  const missing = restoreSearch(form, params);
  const wider = form.querySelector<HTMLInputElement>('[value="todos"]')!;
  const order = select("ordem");
  const first = form.querySelector<HTMLInputElement>('[name="ida"]')!;
  const last = form.querySelector<HTMLInputElement>('[name="volta"]')!;
  const extra = form.querySelector<HTMLDetailsElement>("[data-travel-dates]")!;
  const address = () => `${location.pathname}?${searchQuery(new FormData(form))}`;
  let latest = 0;

  const update = async (write = true) => {
    const mine = ++latest;
    const origin = config.origins.find((o) => o.iata === select("origem").value);
    if (!origin) return;
    const all = wider.checked;
    order.options[2].disabled = all;
    if (all && order.value === "desconto") order.value = "preco";
    const sort = order.value as Order;
    const filters = filtersOf(form);
    const backwards = filters.maxNights && filters.minNights && filters.maxNights < filters.minNights;
    const max = form.querySelector<HTMLInputElement>('[name="noites_max"]')!;
    max.setCustomValidity(backwards ? "O máximo de noites deve ser igual ou superior ao mínimo." : "");
    const reversed = first.value && last.value && first.value >= last.value;
    last.setCustomValidity(reversed ? "O regresso tem de ser depois da partida." : "");
    const datesInvalid = !first.validity.valid || !last.validity.valid;
    copied.hidden = true;
    empty.hidden = partner.hidden = true;
    list.replaceChildren();
    warning.hidden = missing.size === 0;
    copy.disabled = missing.size > 0;
    if (missing.size) {
      list.removeAttribute("aria-busy");
      const filters = [...missing].map((name) => fieldNames.get(name)).join(", ");
      warning.querySelector("p")!.textContent = `A pesquisa guardada já não aceita os seguintes filtros (${filters}). Escolhe novos valores ou usa apenas os filtros disponíveis.`;
      status.textContent = "Pesquisa interrompida. Revê os filtros antes de veres outros voos.";
      return;
    }
    if (!form.checkValidity()) {
      list.removeAttribute("aria-busy");
      if (datesInvalid) extra.open = true;
      status.textContent = backwards ? max.validationMessage : reversed ? last.validationMessage
        : datesInvalid ? "Escolhe datas válidas a partir de hoje."
        : "Revê o orçamento e o número de noites. Usa números inteiros positivos.";
      return;
    }
    if (write) history.replaceState(null, "", address());
    list.setAttribute("aria-busy", "true");
    status.textContent = "A procurar voos…";
    try {
      // The first paint already has server-rendered results. Fetch the filtering and
      // formatting code alongside the chosen file only when a search is requested.
      const [file, { explore, hasPartner, resultsHtml, statusText }, calendar] = await Promise.all([
        load(origin), import("./explorer"), all ? import("./calendar-search") : null,
      ]);
      if (mine !== latest) return;
      let total: number;
      if (calendar) {
        const results = calendar.calendarSearch(file.calendar, filters, config, sort);
        list.innerHTML = calendar.calendarHtml(results, file.places.airports);
        total = results.length;
      } else {
        const results = explore(file.rows, filters, config.pontes, file.demand ?? {}, config.ferias ?? [],
          sort, file.places.times);
        list.innerHTML = resultsHtml(results, file.places);
        upgradeFoundAt(list);
        partner.hidden = !hasPartner(results);
        total = results.length;
      }
      status.textContent = statusText(total, origin.name, sort);
      empty.hidden = total !== 0;
      const noDates = file.calendar.length === 0;
      broaden.hidden = all || noDates;
      nearby.href = noDates ? origin.path : origin.months;
      nearby.textContent = noDates ? "Ver destinos e outras formas de pesquisar" : "Ver os meses disponíveis";
    } catch {
      if (mine !== latest) return;
      cache.delete(origin.iata);
      status.textContent = "Não foi possível carregar os preços. Tenta outra vez dentro de momentos.";
      empty.hidden = false;
      broaden.hidden = true;
      nearby.href = origin.path;
      nearby.textContent = "Ver todos os destinos desta partida";
    } finally {
      if (mine === latest) list.removeAttribute("aria-busy");
    }
  };

  function oneWindow(changed: string) {
    const other = changed === "ferias" ? "ponte" : "ferias";
    if (select(changed)?.value && select(other)) select(other).value = "";
  }
  form.addEventListener("input", (event) => {
    const target = event.target as HTMLInputElement;
    missing.delete(target.name);
    if (target.name === "ponte" || target.name === "ferias") {
      oneWindow(target.name);
      missing.delete("ponte");
      missing.delete("ferias");
    }
    void update();
  });
  revise.addEventListener("click", () => {
    missing.clear();
    void update();
    select("origem").focus();
  });
  form.addEventListener("submit", (event) => { event.preventDefault(); void update(); });
  form.querySelector("[data-reset]")!.addEventListener("click", () => {
    const origin = select("origem").value;
    missing.clear();
    form.reset();
    extra.open = false;
    select("origem").value = origin;
    void update();
  });
  broaden.addEventListener("click", () => {
    wider.checked = true;
    void update();
    wider.focus({ preventScroll: true });
  });
  copy.addEventListener("click", async () => {
    if (!form.reportValidity()) return;
    const url = location.origin + address();
    try {
      await navigator.clipboard.writeText(url);
      copied.textContent = "Ligação copiada. Quem a abrir verá estes filtros com os preços disponíveis nessa altura.";
    } catch {
      copied.textContent = url;
    }
    copied.hidden = false;
  });
  if (params.size) oneWindow("ponte");
  if (first.value || last.value || params.has("ferias") || params.has("ponte")
    || form.querySelector('[name="sexta"]:checked')) extra.open = true;
  if (params.size || searchQuery(new FormData(form)) !== `origem=${config.defaultOrigin}`) void update(false);
}
