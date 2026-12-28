// "há 2 h" next to "encontrado a 01/11/2026 às 13:05" (D59, #81): added in the visitor's browser
// from the element's data-found-at (the UTC instant the contract gives), with format.timeAgo's
// thresholds, because our promotions last hours. A few lines of our own: no third party, no
// cookie, no storage, no request (web/test/seo.test.ts checks this file for those). Without
// JavaScript the absolute Lisbon time stays; the build never writes a relative time, so a page
// is not "per run" for it. Browser-safe and pure over the DOM: the explorer's island calls it
// again for the rows it renders.
import { timeAgo } from "./format";
import { lisbonDay } from "./dates";

export const FOUND_AGO_ATTR = "data-found-ago";

/** A page can outlive a date even before its collection is six hours old.
 * Keep the observation and its source time. Retire actions for this trip. */
export function retireDepartures(root: ParentNode, now: Date) {
  const actions = root.querySelectorAll<HTMLElement>("[data-book-before]");
  if (!actions.length) return;
  const today = lisbonDay(now.toISOString());
  for (const action of actions) {
    if (action.getAttribute("data-book-before")! > today) continue;
    if (action.hasAttribute("data-budget-buttons")) {
      action.hidden = true;
      action.removeAttribute("data-book-before");
    } else {
      const notice = action.ownerDocument.createElement("span");
      notice.className = "block text-small text-muted";
      notice.textContent = "A data de partida já chegou. Escolhe outra viagem.";
      action.replaceWith(notice);
    }
  }
}

/** Appends " (há x h)" to every [data-found-at] element under `root` not yet upgraded; returns
 * how many it upgraded. */
export function upgradeFoundAt(root: ParentNode, now: Date = new Date()): number {
  let upgraded = 0;
  for (const el of Array.from(root.querySelectorAll("[data-found-at]"))) {
    const utc = el.getAttribute("data-found-at");
    if (!utc || el.hasAttribute(FOUND_AGO_ATTR) || Number.isNaN(Date.parse(utc))) continue;
    const absolute = el.textContent ?? "";
    el.setAttribute(FOUND_AGO_ATTR, absolute);
    el.textContent = `${absolute} (${timeAgo(utc, now)})`;
    upgraded += 1;
  }
  return upgraded;
}

/** Revisit a tab after the next update was due, or after a pipeline outage.
 * The static price remains a dated observation. No network or browser storage. */
export function updateCollectionAge(root: ParentNode, now: Date = new Date()): void {
  retireDepartures(root, now);
  for (const tag of root.querySelectorAll<HTMLElement>(`[data-found-at][${FOUND_AGO_ATTR}]`)) {
    const utc = tag.getAttribute("data-found-at");
    const absolute = tag.getAttribute(FOUND_AGO_ATTR);
    if (!absolute || !utc || !Number.isFinite(Date.parse(utc))) continue;
    const label = `${absolute} (${timeAgo(utc, now)})`;
    if (tag.textContent !== label) tag.textContent = label;
  }
  for (const tag of root.querySelectorAll<HTMLElement>("[data-observed-at]")) {
    const utc = tag.getAttribute("data-observed-at");
    if (!utc || !Number.isFinite(Date.parse(utc))) continue;
    const label = `Visto ${timeAgo(utc, now)}`;
    if (tag.textContent !== label) tag.textContent = label;
  }
  const notice = root.querySelector<HTMLElement>("[data-collected-at]");
  const time = Date.parse(notice?.getAttribute("data-collected-at") ?? "");
  const hours = Number(notice?.getAttribute("data-max-hours"));
  if (!notice || !Number.isFinite(time) || !Number.isFinite(hours) || hours <= 0) return;
  if (now.getTime() - time >= hours * 3_600_000) notice.removeAttribute("hidden");
  else notice.setAttribute("hidden", "");
}
