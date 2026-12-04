// The search box over a long list (D67: the destinations index). The page marks a box with
// data-list-filter="<selector of the items>" (each item names itself in the attribute the
// selector tests, e.g. data-destination="Paris") and, optionally, data-list-groups="<selector of
// the sections>": typing hides the items whose name does not contain the text, and the sections
// left with none. Accents and case do not count ("sao" finds "São Miguel"). Ours, a few lines:
// it reads the page only, stores nothing and calls nobody; without it the box stays hidden and
// the whole list shows.

/** "São Miguel" -> "sao miguel": what the match compares. */
export function folded(text: string): string {
  return text.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().trim();
}

/** Whether an item named `name` stays for the typed `query` (empty: every item stays). */
export function matchesQuery(name: string, query: string): boolean {
  return folded(name).includes(folded(query));
}

/** "3 destinos" / "1 destino" / "Nenhum destino com esse nome." under the box; nothing while
 * the box is empty. */
export function statusLine(shown: number, query: string): string {
  if (folded(query) === "") return "";
  if (shown === 0) return "Nenhum destino com esse nome.";
  return shown === 1 ? "1 destino" : `${shown} destinos`;
}

/** The attribute a selector such as "[data-destination]" tests. */
function attributeOf(selector: string): string {
  return /\[([a-z-]+)\]/.exec(selector)?.[1] ?? "";
}

export function startListFilter(root: Document): void {
  for (const box of root.querySelectorAll<HTMLElement>("[data-list-filter]")) {
    const input = box.querySelector("input");
    const selector = box.dataset.listFilter ?? "";
    const attribute = attributeOf(selector);
    if (!input || !attribute) continue;
    const items = [...root.querySelectorAll<HTMLElement>(selector)];
    const groups = box.dataset.listGroups ? [...root.querySelectorAll<HTMLElement>(box.dataset.listGroups)] : [];
    const status = box.querySelector<HTMLElement>("[data-list-status]");
    const apply = () => {
      let shown = 0;
      for (const item of items) {
        const keep = matchesQuery(item.getAttribute(attribute) ?? "", input.value);
        item.hidden = !keep;
        if (keep) shown += 1;
      }
      for (const group of groups) group.hidden = !items.some((i) => !i.hidden && group.contains(i));
      if (status) status.textContent = statusLine(shown, input.value);
    };
    input.addEventListener("input", apply);
    box.hidden = false;
    apply();
  }
}
