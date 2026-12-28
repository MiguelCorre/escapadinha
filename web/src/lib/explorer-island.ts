// The explorer's client island (D31): makes the filter form work (the page hides it when
// JavaScript is off, in <noscript>, so it takes its place from the first paint: no layout shift),
// loads the chosen origin's low prices on first use (/explorar/dados/<ORIGIN>.json, cached) and redraws
// the list with the same rules and HTML as the server (explorer.ts). Without JavaScript the
// page keeps its server-rendered default list. Nothing here is imported later: a release
// replaces the hashed files, and a tab opened before it could never load the missing one.
import { calendarHtml, calendarSearch } from "./calendar-search";
import { lisbonDay } from "./dates";
import type { IslandConfig } from "./explorer-data";
import { explore, hasPartner, resultsHtml, statusText, type Filters, type Order } from "./explorer";
import { ChangedBuild, jumpLabel, originLoader, requestedFields } from "./explorer-nav";
import { upgradeFoundAt } from "./found-ago";

function num(value: FormDataEntryValue | null): number | null {
  const n = Number(value);
  return value === null || value === "" || !Number.isFinite(n) || n <= 0 ? null : n;
}

function filtersOf(form: HTMLFormElement, today: string): Filters {
  const f = new FormData(form);
  return {
    after: today,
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
  const missing = requestedFields(fieldNames.keys(), query);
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
  if (query.get("mostrar") === "todos" && query.get("ordem") === "desconto") missing.add("ordem");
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
  const byId = (id: string) => document.getElementById(id);
  const list = byId("explorer-results");
  const status = byId("explorer-status");
  const configEl = byId("explorer-config");
  if (!form || !list || !status || !configEl) return;
  const config = JSON.parse(configEl.textContent ?? "{}") as IslandConfig;
  const load = originLoader(config.generatedAt);
  const inside = <T extends HTMLElement = HTMLElement>(selector: string) => form.querySelector<T>(selector)!;
  const select = (name: string) => inside<HTMLSelectElement>(`select[name="${name}"]`);
  const empty = byId("explorer-empty")!;
  const broaden = empty.querySelector<HTMLButtonElement>("[data-broaden]")!;
  const again = empty.querySelector<HTMLButtonElement>("[data-retry]")!;
  const nearby = empty.querySelector<HTMLAnchorElement>("[data-nearby]")!;
  const partner = byId("explorer-partner")!;
  const copied = byId("copy-status")!;
  const copy = inside<HTMLButtonElement>("[data-copy]");
  const warning = inside<HTMLElement>("[data-old-search]");
  const revise = warning.querySelector<HTMLButtonElement>("button")!;
  const params = new URLSearchParams(location.search);
  if (params.size) form.reset();
  const missing = restoreSearch(form, params);
  const wider = inside<HTMLInputElement>('[value="todos"]');
  const order = select("ordem");
  const first = inside<HTMLInputElement>('[name="ida"]');
  const last = inside<HTMLInputElement>('[name="volta"]');
  const extra = inside<HTMLDetailsElement>("[data-travel-dates]");
  const address = () => `${location.pathname}?${searchQuery(new FormData(form))}`;
  const jump = inside<HTMLButtonElement>("[data-results-jump]");
  const more = inside<HTMLButtonElement>("[data-more-filters]");
  const heading = byId("destinos-encontrados")!;
  const back = document.querySelector<HTMLElement>("[data-back-filters]")!;
  back.hidden = false;
  function showMore(open: boolean) {
    more.setAttribute("aria-expanded", String(open));
    more.querySelector("span")!.textContent = open ? "Menos filtros" : "Mais filtros";
  }
  more.addEventListener("click", () => showMore(more.getAttribute("aria-expanded") !== "true"));
  const advanced = inside<HTMLElement>("#mais-filtros");
  advanced.addEventListener("input", () => showMore(true));
  advanced.addEventListener("invalid", () => showMore(true), true);
  let latest = 0;
  let retry: "fetch" | "refresh" | null = null;
  const today = () => lisbonDay(new Date().toISOString());
  let day = lisbonDay(config.generatedAt);        // the day the list on the page was made for

  const update = async (write = true) => {
    const mine = ++latest;
    retry = null;
    const origin = config.origins.find((o) => o.iata === select("origem").value);
    if (!origin) return;
    day = first.min = last.min = today();
    const all = wider.checked;
    // A link can ask for both. Leave its order in place until the visitor settles which one.
    order.options[2].disabled = all && !missing.has("ordem");
    if (order.selectedOptions[0].disabled) order.value = "preco";
    const sort = order.value as Order;
    const filters = filtersOf(form, day);
    const backwards = filters.maxNights && filters.minNights && filters.maxNights < filters.minNights;
    const max = inside<HTMLInputElement>('[name="noites_max"]');
    max.setCustomValidity(backwards ? "O máximo de noites deve ser igual ou superior ao mínimo." : "");
    const reversed = first.value && last.value && first.value >= last.value;
    last.setCustomValidity(reversed ? "O regresso tem de ser depois da partida." : "");
    const datesInvalid = !first.validity.valid || !last.validity.valid;
    copied.hidden = true;
    again.hidden = empty.hidden = partner.hidden = true;
    list.replaceChildren();
    warning.hidden = missing.size === 0;
    copy.disabled = missing.size > 0;
    jump.disabled = true;
    jump.textContent = "Revê os filtros";
    if (missing.size) {
      list.removeAttribute("aria-busy");
      const fields = [...missing].map((name) => fieldNames.get(name)).join(", ");
      warning.querySelector("p")!.textContent = `Filtros a rever (${fields}). Escolhe novos valores ou mantém os restantes.`;
      status.textContent = "Revê os filtros para veres os voos.";
      return;
    }
    if (!form.checkValidity()) {
      list.removeAttribute("aria-busy");
      if (datesInvalid) {
        extra.open = true;
        showMore(true);
      }
      status.textContent = backwards ? max.validationMessage : reversed ? last.validationMessage
        : datesInvalid ? "Escolhe datas válidas a partir de hoje."
        : "Revê o orçamento e o número de noites. Usa números inteiros positivos.";
      return;
    }
    if (write) history.replaceState(null, "", address());
    list.setAttribute("aria-busy", "true");
    status.textContent = "A procurar voos…";
    jump.textContent = "A procurar…";
    try {
      const file = await load(origin);
      if (mine !== latest) return;
      let total: number;
      if (all) {
        const results = calendarSearch(file.calendar, filters, config, sort);
        list.innerHTML = calendarHtml(results, file.places.airports);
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
      jump.textContent = jumpLabel(total);
      jump.disabled = false;
      empty.hidden = total !== 0;
      const noDates = file.calendar.length === 0;
      broaden.hidden = all || noDates;
      nearby.href = noDates ? origin.path : origin.months;
      nearby.textContent = noDates ? "Ver destinos e outras formas de pesquisar" : "Ver os meses disponíveis";
    } catch (error) {
      if (mine !== latest) return;
      const changed = error instanceof ChangedBuild;
      retry = changed ? "refresh" : "fetch";
      jump.textContent = changed ? "Atualizar pesquisa" : "Tentar de novo";
      jump.disabled = false;
      status.textContent = changed
        ? "Há dados novos. Atualiza a pesquisa sem perder os filtros."
        : "Falhou o carregamento dos preços. Tenta de novo.";
      empty.hidden = false;
      again.hidden = changed;
      broaden.hidden = true;
      nearby.href = changed ? address() : origin.path;
      nearby.textContent = changed ? jump.textContent : "Ver todos os destinos desta partida";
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
    if (target.name === "mostrar" && order.value === "desconto") missing.delete("ordem");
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
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (jump.disabled) return;
    if (retry) {
      if (retry === "refresh") location.assign(address());
      else {
        if (event.submitter === again) heading.focus({ preventScroll: true });
        void update();
      }
      return;
    }
    heading.focus({ preventScroll: true });
    heading.scrollIntoView({ block: "start" });
  });
  inside("[data-reset]").addEventListener("click", () => {
    const origin = select("origem").value;
    missing.clear();
    form.reset();
    extra.open = false;
    showMore(false);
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
      copied.textContent = "Ligação copiada. Os filtros ficam guardados, os preços podem mudar.";
    } catch {
      copied.textContent = url;
    }
    copied.hidden = false;
  });
  if (params.size) oneWindow("ponte");
  if (first.value || last.value || ["ida", "volta", "sexta", "ferias", "ponte"].some(k => params.has(k))
    || form.querySelector('[name="sexta"]:checked')) extra.open = true;
  if (extra.open || advanced.querySelector("[type=checkbox]:checked") || order.value !== "preco"
    || ["diretos", "fim_de_semana", "ordem"].some(k => missing.has(k))) showMore(true);
  // A day later some of the listed trips have left: show each destination's next one.
  const refresh = () => { if (day !== today()) void update(false); };
  window.addEventListener("pageshow", refresh);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
  if (params.size || searchQuery(new FormData(form)) !== `origem=${config.defaultOrigin}`) void update(false);
  else refresh();
}
