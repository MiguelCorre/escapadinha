/** pt-PT accents, apostrophes, multi-word searches and city/airport codes. */
export function normalizedWords(text: string): string {
  return text.toLocaleLowerCase("pt").normalize("NFD").replace(/\p{M}/gu, "")
    .replace(/[^a-z0-9]+/g, " ").trim();
}

const skip = new Set("a o as os e da de do das dos em para ao no na nos nas um uma como".split(" "));

export function queryWords(value: string): string[] {
  const tokens = normalizedWords(value).split(" ").filter(Boolean);
  const words = tokens.filter((word) => !skip.has(word));
  return words.length ? words : tokens;
}

export function wordMatch(words: string, search: string[], summary = ""): boolean {
  if (!search.length) return true;
  // "Porto" should not find every "aeroporto".
  const terms = words.split(" ");
  // Match whole words in the description: Faro's "ruínas romanas" is not a
  // result for "Roma". A plural like "museus" still matches "museu".
  const extra = " " + summary + " ";
  return search.every((part) => terms.some((term) => term.startsWith(part))
    || extra.includes(" " + part + " ") || extra.includes(" " + part + "s "));
}

export function matchesReading(words: string, search: string, category: string, selected: string,
  origins: string[], origin: string, summary = ""): boolean {
  return (!selected || selected === category) && (!origin || origins.includes(origin))
    && wordMatch(words, queryWords(search), summary);
}

export function startReadingSearch(section: HTMLElement): void {
  const form = section.querySelector<HTMLFormElement>("form")!;
  const search = form.querySelector<HTMLInputElement>('input[type="search"]')!;
  const category = form.querySelector<HTMLSelectElement>("[data-category]")!;
  const origin = form.querySelector<HTMLSelectElement>("[data-origin]");
  const message = section.querySelector<HTMLElement>("[role=status]")!;
  const clear = form.querySelector<HTMLButtonElement>("[data-reset]")!;
  const cards = [...section.querySelectorAll<HTMLElement>("[data-reading]")].map((card) => {
    const prices = [...card.querySelectorAll<HTMLElement>("[data-flight]")];
    const words = normalizedWords(card.dataset.reading ?? "");
    return { card, prices, words, summary: normalizedWords(card.dataset.summary ?? ""),
      origins: prices.map((p) => p.dataset.flight!) };
  });
  const update = () => {
    let count = 0;
    for (const { card, prices, words, origins, summary } of cards) {
      card.hidden = !matchesReading(words, search.value, card.dataset.category ?? "",
        category.value, origins, origin?.value ?? "", summary);
      if (card.hidden) continue;
      count++;
      prices.forEach((p, index) => {
        p.hidden = origin?.value ? p.dataset.flight !== origin.value : index !== 0;
      });
    }
    const label = count === 1 ? message.dataset.one : message.dataset.many;
    message.textContent = count ? `${count} ${label}` : "Sem resultados. Experimenta outra palavra ou limpa os filtros.";
    clear.disabled = !search.value && !category.value && !origin?.value;
  };
  form.addEventListener("input", update);
  form.addEventListener("submit", (event) => { event.preventDefault(); update(); });
  clear.addEventListener("click", () => { form.reset(); update(); search.focus(); });
  form.hidden = false;
  update();
}
