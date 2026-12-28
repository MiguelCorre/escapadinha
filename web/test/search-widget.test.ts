// The partner's search form loads only on an explicit action (D34): the page carries the script's
// src in a data attribute and a button; the loader adds the <script> when the button is pressed,
// once. Nothing is created, appended or fetched before: not on load, scroll, hover or focus.
import { describe, expect, it } from "vitest";
import { BUTTON, mountSearchWidget, SEARCH_BUTTON, SLOT, widgetCities } from "../src/lib/search-widget";

const SRC = "https://tp.media/content?fake=test-only&promo_id=0";

interface FakeScript { tag: string; src?: string; async?: boolean; charset?: string }

function fakePage() {
  const appended: FakeScript[] = [];
  const created: string[] = [];
  const attrs = new Map<string, string>([["data-src", SRC]]);
  const clicks: (() => void)[] = [];
  const otherListeners: string[] = [];
  let focused = false;
  const button = {
    hidden: false,
    addEventListener: (type: string, fn: () => void) => {
      if (type === "click") clicks.push(fn);
      else otherListeners.push(type);
    },
  };
  const slotAttrs = new Map<string, string>();
  const slot = {
    appendChild: (node: FakeScript) => { appended.push(node); return node; },
    setAttribute: (name: string, value: string) => void slotAttrs.set(name, value),
    focus: () => { focused = true; },
  };
  const box = {
    getAttribute: (name: string) => attrs.get(name) ?? null,
    querySelector: (selector: string) => (selector === BUTTON ? button : selector === SLOT ? slot : null),
  };
  const env = { document: { createElement: (tag: string): FakeScript => { created.push(tag); return { tag }; } } };
  const click = () => clicks.forEach((fn) => fn());
  return { box, button, env, appended, created, attrs, slotAttrs, clicks, otherListeners, click,
    focused: () => focused };
}

describe("search widget loader", () => {
  it("uses the page's cities on the configured form, without modifying tracking or another product", () => {
    const form = "https://tpwgts.com/content?promo_id=7879&trs=1&shmarker=2&origin=LIS&currency=eur";
    const url = new URL(widgetCities(form, "OPO", "PAR"));
    expect(Object.fromEntries(url.searchParams)).toEqual({ promo_id: "7879", trs: "1", shmarker: "2",
      origin: "OPO", currency: "eur", destination: "PAR" });
    expect(new URL(widgetCities(form, null, "OPO")).searchParams.has("origin")).toBe(false);
    expect(widgetCities(form, "OPO", "PAR&origin=FAO")).toBe(form);
    expect(widgetCities(form, "OPO&marker=9", "PAR")).toBe(form);
    expect(widgetCities(SRC, "OPO", "PAR")).toBe(SRC);
  });

  it("allows another explicit attempt after the external script failed, never on a timeout alone", () => {
    const p = fakePage();
    const status = { textContent: "" };
    const node = p.box.querySelector;
    const box = { ...p.box, querySelector: (q: string) => q === "[data-search-status]" ? status : node(q) };
    const events: Record<string, () => void> = {};
    let timeout: () => void = () => {};
    const env = {
      document: { createElement: () => ({ remove() {}, addEventListener(name: string, fn: () => void) { events[name] = fn; } }) },
      setTimeout(fn: () => void) { timeout = fn; return 42; }, clearTimeout() {},
    };
    mountSearchWidget(box as never, env as never);
    p.click();
    timeout();
    expect(status.textContent).toContain("demorar");
    p.click();
    expect(p.appended).toHaveLength(1);
    events.error();
    expect(p.button.hidden).toBe(false);
    expect(status.textContent).toContain("Não foi possível");
    p.click();
    expect(p.appended).toHaveLength(2);
    events.load();
    expect(status.textContent).toBe("");
  });

  it("creates and requests nothing from the partner until the button is pressed", () => {
    const p = fakePage();
    mountSearchWidget(p.box as never, p.env as never);
    expect(p.created).toEqual([]);                  // no <script>, so no request to the partner
    expect(p.appended).toEqual([]);
    expect(p.clicks).toHaveLength(1);               // only a click listener: no scroll, hover...
    expect(p.otherListeners).toEqual([]);
    expect(p.button.hidden).toBe(false);
  });

  it("adds the partner's script once the button is pressed, and only once", () => {
    const p = fakePage();
    mountSearchWidget(p.box as never, p.env as never);
    p.click();
    expect(p.appended).toEqual([{ tag: "script", src: SRC, async: true, charset: "utf-8" }]);
    expect(p.slotAttrs.get("data-loaded")).toBe("true");
    expect(p.button.hidden).toBe(true);
    expect(p.focused()).toBe(true);                 // keyboard focus moves to the form's slot
    p.click();
    expect(p.appended).toHaveLength(1);
  });

  it("does nothing on a box without a script src or without its button", () => {
    const p = fakePage();
    p.attrs.delete("data-src");
    mountSearchWidget(p.box as never, p.env as never);
    expect(p.clicks).toEqual([]);
    const q = fakePage();
    q.box.querySelector = () => null;
    mountSearchWidget(q.box as never, q.env as never);
    expect(q.clicks).toEqual([]);
    expect(q.created).toEqual([]);
  });

  it("names the partner on the button the privacy page quotes", () => {
    expect(SEARCH_BUTTON).toBe("Pesquisar voos no Aviasales");
  });
});
