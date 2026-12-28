// The found-ago upgrade (D59, #81): "(há x h)" appended in the browser to every element that
// carries data-found-at, once, with format.timeAgo's words; nothing without the attribute or
// with a value that is not an instant. Run over node-html-parser's DOM, as the explorer's tests do.
import { parse } from "node-html-parser";
import { describe, expect, it } from "vitest";
import { FOUND_AGO_ATTR, updateCollectionAge, upgradeFoundAt } from "../src/lib/found-ago";

const NOW = new Date("2026-11-01T15:05:00Z");

describe("found-ago", () => {
  it("uses the last sighting on drop cards and warns about a stale full collection", () => {
    const doc = parse(`<main>
      <p data-collected-at="2026-11-01T10:00:00Z" data-max-hours="6" hidden>Confirma</p>
      <time data-observed-at="2026-11-01T14:30:00Z" title="14:30">Visto a 01/11/2026 às 14:30</time>
    </main>`);
    const root = doc as unknown as ParentNode;
    updateCollectionAge(root, NOW);
    expect(doc.querySelector("p")!.hasAttribute("hidden")).toBe(true);
    expect(doc.querySelector("time")!.text).toBe("Visto há 35 min");
    updateCollectionAge(root, new Date("2026-11-01T16:00:00Z"));
    expect(doc.querySelector("p")!.hasAttribute("hidden")).toBe(false);
    expect(doc.querySelector("time")!.text).toBe("Visto há 1 h 30");
    expect(doc.querySelector("time")!.getAttribute("title")).toBe("14:30");
  });
  it("takes the old-prices warning away when the prices are recent, and ignores a broken stamp", () => {
    const warned = (collected: string, hours: string, hidden: string) => {
      const doc = parse(`<main><p data-collected-at="${collected}" data-max-hours="${hours}" ${hidden}>Confirma</p></main>`);
      updateCollectionAge(doc as unknown as ParentNode, NOW);
      return !doc.querySelector("p")!.hasAttribute("hidden");
    };
    expect(warned("2026-11-01T14:00:00Z", "6", "")).toBe(false);
    expect(warned("2026-11-01T09:05:00Z", "6", "hidden")).toBe(true);       // six hours exactly
    for (const [stamp, hours] of [["", "6"], ["ontem", "6"], ["2026-11-01T01:00:00Z", "x"], ["2026-11-01T01:00:00Z", "0"]]) {
      expect(warned(stamp, hours, "hidden")).toBe(false);
    }
  });
  it("appends how long ago, once per element, and leaves the absolute time in place", () => {
    const doc = parse(`<main>
      <span data-found-at="2026-11-01T13:05:00Z">01/11/2026 às 13:05</span>
      <span data-found-at="2026-10-30T13:05:00Z">30/10/2026 às 13:05</span>
      <span>01/11/2026</span>
      <span data-found-at="">—</span>
      <span data-found-at="not a time">—</span>
    </main>`);
    expect(upgradeFoundAt(doc as unknown as ParentNode, NOW)).toBe(2);
    const spans = doc.querySelectorAll("span").map((s) => s.textContent.trim());
    expect(spans).toEqual(["01/11/2026 às 13:05 (há 2 h)", "30/10/2026 às 13:05 (há 2 dias)",
      "01/11/2026", "—", "—"]);
    expect(doc.querySelectorAll(`[${FOUND_AGO_ATTR}]`)).toHaveLength(2);
    expect(upgradeFoundAt(doc as unknown as ParentNode, NOW)).toBe(0);     // idempotent
    expect(doc.querySelector("span")!.textContent).toBe("01/11/2026 às 13:05 (há 2 h)");
    const later = new Date("2026-11-01T22:17:00Z");
    updateCollectionAge(doc as unknown as ParentNode, later);
    updateCollectionAge(doc as unknown as ParentNode, later);
    expect(doc.querySelector("span")!.textContent).toBe("01/11/2026 às 13:05 (há 9 h 12)");
    expect(doc.querySelectorAll("span")[4].textContent).toBe("—");
  });
});
