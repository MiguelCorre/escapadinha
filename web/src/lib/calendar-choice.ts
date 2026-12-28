import { calendarPath } from "./calendar-path";
import { lisbonDay } from "./dates";
import { calendarTripHtml } from "./trip-dates";

// Mixed months can start with a partner fare and later select a direct one.
// Keep the link out of the DOM whenever this choice has no applicable URL.
function setLink(slot: HTMLElement | null, href: string | undefined) {
  if (!slot) return;
  slot.hidden = !href;
  let link = slot.querySelector("a");
  if (!href) {
    link?.remove();
    return;
  }
  if (!link) {
    link = document.createElement("a");
    link.textContent = slot.dataset.label!;
    if (slot.dataset.rel) {
      link.target = "_blank";
      link.rel = slot.dataset.rel;
    } else if (slot.hasAttribute("data-transfer-choice")) link.setAttribute("data-transfer-link", "");
    slot.prepend(link);
  }
  link.href = href;
}

function setBudget(slot: HTMLElement, choice?: HTMLInputElement | null) {
  slot.hidden = !choice;
  if (!choice) {
    for (const key of ["obs", "fare", "dep", "ret", "arrival"]) delete slot.dataset[key];
    return;
  }
  const { id, fare, dep, ret, arrival } = choice.dataset;
  Object.assign(slot.dataset, { obs: id, fare, dep, ret, arrival: arrival ?? "" });
}

function setAlternative(box: HTMLElement, chosen: HTMLInputElement | null, days: Map<string, HTMLInputElement>) {
  const other = days.get(chosen?.dataset.weekId ?? "");
  const link = box.querySelector<HTMLElement>("[data-week-link]");
  const today = lisbonDay(new Date().toISOString());
  if (!chosen || !other || chosen.dataset.dep! <= today || other.dataset.dep! <= today) {
    setBudget(box);
    setLink(link, undefined);
    return;
  }
  setBudget(box, other);
  const { dep, ret, value } = other.dataset;
  const when = dep! < chosen.dataset.dep! ? "Uma semana antes" : "Uma semana depois";
  box.querySelector("[data-week-label]")!.textContent = when + " · " + chosen.dataset.weekPercent + "% menos";
  box.querySelector("[data-week-dates]")!.innerHTML = calendarTripHtml(dep!, ret!);
  box.querySelector("[data-week-price]")!.textContent = value!;
  setLink(link, calendarPath(location.pathname, { dep: dep!, ret: ret! }));
}

export function setupCalendar() {
  const choices = Array.from(document.querySelectorAll<HTMLInputElement>(".calendar-month input[data-id]"));
  const days = new Map(choices.map(input => [input.dataset.id!, input]));
  const help = document.querySelector<HTMLElement>("[data-week-help]");
  if (help) help.hidden = false;
  const query = new URLSearchParams(location.search);
  const dep = query.get("ida");
  const ret = query.get("volta");
  const requested = dep !== null || ret !== null;
  const today = () => lisbonDay(new Date().toISOString());
  let day = today();
  const match = query.getAll("ida").length === 1 && query.getAll("volta").length === 1
    && dep! > day && choices.find((o) => o.dataset.dep === dep && o.dataset.ret === ret);
  const unavailable = requested && !match;
  const notice = document.querySelector<HTMLElement>("[data-trip-unavailable]")!;
  const cheapest = document.querySelector<HTMLElement>("[data-cheapest]");
  const months: Array<() => void> = [];
  for (const month of document.querySelectorAll<HTMLElement>(".calendar-month")) {
    const output = month.querySelector("output")!;
    const details = month.querySelector("output [data-trip]")!;
    const more = month.querySelector("output [data-more]")!;
    const price = month.querySelector<HTMLElement>("output strong")!;
    const seller = month.querySelector<HTMLElement>("[data-airline]");
    const partner = month.querySelector<HTMLElement>("[data-partner-choice]");
    const search = month.querySelector<HTMLElement>("[data-calendar-search]");
    const transfer = month.querySelector<HTMLElement>("[data-transfer-choice]");
    const budget = month.querySelector<HTMLElement>("[data-budget-buttons]")!;
    const alternative = month.querySelector<HTMLElement>("[data-week-choice]");
    const past = month.querySelector<HTMLElement>("[data-past-choice]")!;
    const inputs = month.querySelectorAll<HTMLInputElement>("input[data-id]");
    for (const input of inputs) {
      if (unavailable) input.checked = false;
      if (match === input) input.checked = true;
    }
    function checkDepartures() {
      for (const input of inputs) {
        input.disabled = input.dataset.dep! <= day;
        input.toggleAttribute("data-past", input.disabled);
        if (input.disabled && input.checked) {
          input.checked = false;
          past.hidden = false;
        }
      }
    }
    function update(event?: Event) {
      if (event) refresh();
      const option = month.querySelector<HTMLInputElement>("input:checked");
      if (option) past.hidden = true;
      output.hidden = !option;
      setLink(transfer, option?.dataset.transferRef);
      setLink(seller, option?.dataset.airlineLink);
      setLink(partner, option?.dataset.partnerLink);
      setBudget(budget, option);
      if (alternative) setAlternative(alternative, option, days);
      if (search) search.hidden = !option || !!option.dataset.airlineLink || !!option.dataset.partnerLink;
      if (!option) return;
      details.innerHTML = calendarTripHtml(option.dataset.dep!, option.dataset.ret!);
      more.textContent = option.dataset.more ?? "";
      price.dataset.obs = option.dataset.id!;
      price.textContent = option.dataset.value!;
      if (event) {
        notice.hidden = true;
        if (cheapest) cheapest.hidden = false;
        history.replaceState(null, "", calendarPath(location.pathname,
          { dep: option.dataset.dep!, ret: option.dataset.ret! }));
      }
    }
    month.addEventListener("change", update);
    months.push(() => { checkDepartures(); update(); });
    checkDepartures();
    update();
    month.querySelector<HTMLElement>("[data-day-list]")!.hidden = true;
  }
  function refresh() {
    const current = today();
    if (day === current) return;
    day = current;
    for (const update of months) update();
  }
  if (months.length) {
    window.addEventListener("pageshow", refresh);
    document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
    window.setInterval(refresh, 60_000);
  }
  if (unavailable) {
    notice.hidden = false;
    if (cheapest) cheapest.hidden = true;
    // Keep the requested dates on refresh. Replace only the obsolete scroll target.
    const url = new URL(location.href);
    url.hash = notice.id;
    history.replaceState(null, "", url);
    notice.focus({ preventScroll: true });
    notice.scrollIntoView({ block: "start" });
  } else if (match) {
    const month = match.closest<HTMLElement>(".calendar-month")!;
    const target = document.getElementById(location.hash.slice(1));
    if (target !== month && !target?.hasAttribute("data-transport")
      && target?.id !== "titulo-pesquisa" && target?.id !== "orcamento") {
      history.replaceState(null, "", calendarPath(location.pathname, { dep: dep!, ret: ret! }));
      month.scrollIntoView({ block: "start" });
    }
  }
}
