import { budgetQuote, difference, estimate, unpairedCost, type BudgetInput } from "./trip-budget";
import { eur } from "./format";

export function setupBudget(box: HTMLDetailsElement) {
  const form = box.querySelector("form")!;
  const input = (name: string) => form.elements.namedItem(name) as HTMLInputElement;
  const compare = input("compare");
  const alt = form.querySelector<HTMLFieldSetElement>('[data-option="B"]')!;
  const diff = form.querySelector<HTMLElement>("[data-difference]")!;
  const back = form.querySelector<HTMLElement>("[data-return]")!;
  const totals = form.querySelector<HTMLElement>("[data-totals]")!;
  const tile = (id: string) => totals.querySelector<HTMLButtonElement>(`[data-total="${id}"]`)!;
  const picks = document.querySelectorAll<HTMLButtonElement>("[data-budget-fill]");
  const pairs = document.querySelectorAll<HTMLButtonElement>("[data-budget-pair]");
  const label = (id: string) => form.querySelector<HTMLElement>(`[data-option="${id}"] [data-flight-label]`)!;
  let trigger: HTMLButtonElement | null = null;
  function unlink(id: string) {
    const field = label(id);
    field.hidden = true;
    field.textContent = "";
    delete field.dataset.obs;
  }
  const money = (c: number) => eur(c / 100);
  const fields = ["nights", "fare", "extras", "transfers", "accommodation", "other"] as const;
  function subtotal(id: "A" | "B") {
    const row = { people: input("people").value } as BudgetInput;
    for (const key of fields) row[key] = input(id + "-" + key).value;
    const result = estimate(row);
    const output = form.querySelector<HTMLOutputElement>(`[data-option="${id}"] output`)!;
    if (result) {
      const share = result.people > 1 ? ` · ${money(result.perPerson)} por pessoa, em média` : "";
      output.textContent = `${money(result.total)} no total${share}. Além do voo, ${money(result.outsideFare)}.`;
    } else {
      output.textContent = !row.fare || !row.nights
        ? "Indica o preço do voo e as noites para veres o total."
        : "Revê os valores. Usa de 1 a 99 pessoas, de 0 a 365 noites e montantes positivos ou zero, com até duas casas decimais.";
    }
    const button = tile(id);
    button.hidden = !result;
    if (result) {
      button.querySelector("strong")!.textContent = money(result.total);
      button.querySelector("small")!.textContent = label(id).textContent ?? "";
    }
    return result ? { row, result } : null;
  }
  function update() {
    alt.hidden = alt.disabled = !compare.checked;
    const a = subtotal("A");
    const b = compare.checked ? subtotal("B") : null;
    tile("B").hidden = !b;
    totals.hidden = !a && !b;
    for (const button of picks) {
      const second = button.dataset.budgetFill === "B";
      button.hidden = second && !a;
      const text = second ? (input("B-fare").value ? "Usar na opção B" : "Comparar com A")
        : input("A-fare").value ? "Usar na opção A" : "Calcular viagem";
      if (button.textContent !== text) button.textContent = text;
    }
    for (const button of pairs) {
      button.hidden = false;
      const filled = [input("A-fare"), input("B-fare"), input("A-nights"), input("B-nights")].some(x => x.value);
      const text = filled ? "Usar estes voos em A e B" : "Comparar custos";
      if (button.textContent !== text) button.textContent = text;
    }
    diff.hidden = !a || !b;
    if (a && b) {
      const gap = unpairedCost(a.row, b.row);
      if (gap) {
        const expense = { extras: "bagagem e lugar", transfers: "transportes",
          accommodation: "alojamento", other: "outras despesas" }[gap.key];
        diff.textContent = `Falta indicar ${expense} na opção ${gap.option}. Se não tiveres esse custo, escreve 0.`;
        return;
      }
      const delta = difference(a.result, b.result);
      diff.textContent = delta === 0 ? "As duas opções custam o mesmo."
        : `A opção ${delta < 0 ? "A" : "B"} fica ${money(Math.abs(delta))} mais barata no total.`;
    }
  }
  for (const id of ["A", "B"]) {
    tile(id).addEventListener("click", () => {
      const field = input(id + "-nights");
      field.scrollIntoView({ block: "center" });
      field.focus({ preventScroll: true });
    });
  }
  form.addEventListener("input", (event) => {
    if (event.target instanceof HTMLInputElement && /^[AB]-(fare|nights)$/.test(event.target.name)) {
      unlink(event.target.name[0]);
    }
    if (event.target === compare && compare.checked && fields.every((key) => !input("B-" + key).value)) {
      for (const key of fields) input("B-" + key).value = input("A-" + key).value;
    }
    update();
  });
  // The browser restores input values after dispatching the reset event.
  form.addEventListener("reset", () => {
    unlink("A");
    unlink("B");
    trigger = null;
    back.hidden = true;
    setTimeout(update, 0);
  });
  form.addEventListener("submit", (event) => { event.preventDefault(); update(); });
  /** Where the flights were chosen. Their day may have come in the meantime, which hides the
   * button and clears the date: then the month's next date, or the heading above. */
  function origin(from: HTMLElement): HTMLElement {
    const month = from.closest(".calendar-month");
    const places = [month?.querySelector("input:checked"), from.closest("[data-budget-buttons]")?.querySelector("button"),
      month?.querySelector("input:enabled"), from.closest("section")?.querySelector("h2")];
    const place = places.find((x) => x?.isConnected && !x.closest("[hidden]")) as HTMLElement | undefined;
    if (place && place.tagName !== "H2") return place;
    const heading = place ?? document.querySelector<HTMLElement>("main h1")!;
    heading.tabIndex = -1;
    return heading;
  }
  back.querySelector("button")!.addEventListener("click", () => {
    if (!trigger) return;
    const target = origin(trigger);
    target.scrollIntoView({ block: "center" });
    target.focus({ preventScroll: true });
  });
  function fill(id: string, flight: NonNullable<ReturnType<typeof budgetQuote>>) {
    if (id === "B") compare.checked = true;
    input(id + "-fare").value = flight.fare;
    input(id + "-nights").value = flight.nights;
    const chosen = label(id);
    chosen.textContent = flight.label;
    chosen.dataset.obs = flight.obs;
    chosen.hidden = false;
  }
  function show(button: HTMLButtonElement, id: string) {
    trigger = button;
    back.hidden = false;
    box.open = true;
    update();
    box.scrollIntoView({ block: "start" });
    // Keep the summary visible, including on phones with a virtual keyboard.
    const target = tile(id).hidden ? input("people") : tile(id);
    target.focus({ preventScroll: true });
  }
  for (const button of picks) {
    button.addEventListener("click", () => {
      const source = button.closest<HTMLElement>("[data-budget-buttons]")!;
      const flight = budgetQuote(source.dataset);
      if (!flight || source.hidden) return;
      const id = button.dataset.budgetFill!;
      fill(id, flight);
      show(button, id);
    });
  }
  for (const button of pairs) {
    button.addEventListener("click", () => {
      const month = button.closest(".calendar-month")!;
      const selected = month.querySelector<HTMLElement>("[data-budget-buttons]")!;
      const other = month.querySelector<HTMLElement>("[data-week-choice]")!;
      if (selected.hidden || other.hidden) return;
      const first = budgetQuote(selected.dataset);
      const second = budgetQuote(other.dataset);
      if (!first || !second) return;
      fill("A", first);
      fill("B", second);
      show(button, "A");
    });
  }
  form.hidden = false;
  const showBudget = () => { if (location.hash === "#orcamento") box.open = true; };
  window.addEventListener("hashchange", showBudget);
  showBudget();
  update();
}
