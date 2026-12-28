// Loader for the partner's search form (D34). The page carries only the script's src (from
// Travelpayouts' widget constructor, config site.search_widget) in data-src, and a button. The
// partner's <script> is added only when the visitor presses that button: nothing from the
// partner (script, request, cookie) reaches a page before that explicit action, which is what
// the privacy page promises. Scrolling, hovering or focusing loads nothing.

/** The button's text; the privacy page quotes it. */
export const SEARCH_BUTTON = "Pesquisar voos no Aviasales";
export const BUTTON = "[data-search-widget-load]";
export const SLOT = "[data-search-widget-slot]";

/** Set only the public city defaults of the configured Aviasales search form.
 * The constructor URL has already been checked for the website's project & marker.
 * Leave all tracking, styling and other forms exactly as supplied. */
export function widgetCities(src: string, origin: string | null, destination: string): string {
  const url = new URL(src);
  if (url.searchParams.get("promo_id") !== "7879") return src;
  if (!/^[A-Z]{3}$/.test(destination) || (origin && !/^[A-Z]{3}$/.test(origin))) return src;
  if (origin) url.searchParams.set("origin", origin);
  else url.searchParams.delete("origin");
  url.searchParams.set("destination", destination);
  return url.href;
}

interface LoaderEnv {
  document: Pick<Document, "createElement">;
  setTimeout: Window["setTimeout"];
  clearTimeout: Window["clearTimeout"];
}

type Button = Pick<HTMLButtonElement, "addEventListener" | "hidden">;
type Slot = Pick<HTMLElement, "appendChild" | "setAttribute" | "focus" | "childElementCount">;
type Box = Pick<Element, "getAttribute" | "querySelector">;

export function mountSearchWidget(box: Box, env: LoaderEnv = window): void {
  const src = box.getAttribute("data-src");
  const button = box.querySelector(BUTTON) as Button | null;
  const slot = box.querySelector(SLOT) as Slot | null;
  const status = box.querySelector<HTMLElement>("[data-search-status]");
  if (!src || !button || !slot) return;
  let loaded = false;
  button.addEventListener("click", () => {
    if (loaded) return;
    loaded = true;
    const script = env.document.createElement("script");
    script.src = src;
    script.async = true;
    script.charset = "utf-8";
    if (status) {
      status.textContent = "A abrir a pesquisa do Aviasales…";
      slot.setAttribute("aria-busy", "true");
      const onError = () => {
        env.clearTimeout(timeout);
        slot.setAttribute("data-loaded", "false");
        slot.setAttribute("aria-busy", "false");
        script.remove();
        loaded = button.hidden = false;
        status.textContent = "Não foi possível abrir o formulário. Tenta novamente ou consulta o nosso explorador.";
      };
      const timeout = env.setTimeout(() => {
        if (slot.childElementCount > 1) return;
        // A slow external script can still execute. Do not start a duplicate.
        status.textContent = "A pesquisa está a demorar. Podes consultar os preços no nosso explorador.";
        slot.setAttribute("aria-busy", "false");
        slot.setAttribute("data-loaded", "false");
      }, 12000);
      script.addEventListener("error", onError, { once: true });
      script.addEventListener("load", () => {
        slot.setAttribute("aria-busy", "false");
        status.textContent = "";
        if (slot.childElementCount > 1) env.clearTimeout(timeout);
      }, { once: true });
    }
    slot.setAttribute("data-loaded", "true");
    slot.appendChild(script);
    button.hidden = true;
    slot.focus();             // keyboard users land where the form appears, not on <body>
  });
}

/** Every search widget box on the page. */
export function mountSearchWidgets(doc: Document = document): void {
  doc.querySelectorAll("[data-search-widget]").forEach((box) => mountSearchWidget(box));
}
