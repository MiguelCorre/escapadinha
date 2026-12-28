// A built page inside jsdom, as the browser has it before the page's own script runs. The tests
// then call that script's set-up function (src/lib) and act like a visitor. innerHTML never runs
// the page's <script> elements, so each test starts them once, on purpose.
// jsdom has no layout: scrollIntoView records the element instead.
import { vi } from "vitest";
import { pageSource } from "./html";

export const SITE = "https://site.test";
export const scrolledTo: Element[] = [];

// Each visit is a new page: what the last one's scripts listened for goes with it.
const listening: (() => void)[] = [];
for (const target of [window, document]) {
  const add = target.addEventListener.bind(target);
  target.addEventListener = (type: string, listener: EventListenerOrEventListenerObject, options?: AddEventListenerOptions | boolean) => {
    add(type, listener, options);
    listening.push(() => target.removeEventListener(type, listener, options));
  };
}

/** Open `url` (path, query and anchor) from the pages built into `dir`, at `now`. */
export function visit(url: string, dir: string, now: string): void {
  vi.useFakeTimers({ now: new Date(now) });
  scrolledTo.length = 0;
  for (const stop of listening.splice(0)) stop();
  Element.prototype.scrollIntoView = function () { scrolledTo.push(this); };
  document.documentElement.innerHTML = pageSource(url.split(/[?#]/)[0], dir);
  history.replaceState(null, "", url);
}

export const one = <T extends Element = HTMLElement>(selector: string, root: ParentNode = document): T => {
  const found = root.querySelectorAll<T>(selector);
  if (found.length !== 1) throw new Error(`${found.length} elements for ${selector}`);
  return found[0];
};

/** What the visitor reads: hidden parts left out, spaces as one. */
export function seen(element: Element): string {
  const copy = element.cloneNode(true) as Element;
  for (const hidden of copy.querySelectorAll("[hidden], script, style, noscript")) hidden.remove();
  return copy.textContent!.replace(/\s+/g, " ").trim();
}

export const address = () => location.pathname + location.search + location.hash;
