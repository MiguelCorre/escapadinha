// The site built from the fixtures with the two third-party settings filled in (D34): a fake
// Cloudflare Web Analytics token and a fake search widget src, clearly marked as test values.
// The beacon is on every page with the token; the widget box is on route and destination pages
// only, behind a button (the script's src only in data-src: nothing from the partner loads
// before the visitor presses it).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, inject, it } from "vitest";
import { parse } from "node-html-parser";
import {
  CONFIGURED_HOME_EXPIRED_MAX, FAKE_ANALYTICS_TOKEN as FAKE_TOKEN, FAKE_POST_URL,
  FAKE_SEARCH_WIDGET as FAKE_WIDGET,
} from "./build-site";
import { SEARCH_BUTTON } from "../src/lib/search-widget";
import { builtPagesIn, pageSource, text } from "./html";

// Built by the global setup (test/build-site.ts), after the plain fixture build.
const distDir = inject("configuredDistDir");

const doc = (path: string) => parse(pageSource(path, distDir), { comment: false });
const pages = () => builtPagesIn(distDir);
const WIDGET_PAGES = /^\/(voos|destinos)\/[^/]+\/$/;

describe("with a home page cap below the route count (D60)", () => {
  it("the home page shows that many expired cards, one per route, and says how many routes there are", () => {
    const home = doc("/");
    const cards = home.querySelectorAll("#titulo-expiradas ~ div [data-deal]");
    expect(cards).toHaveLength(CONFIGURED_HOME_EXPIRED_MAX);
    const routes = Number(home.querySelector("[data-expired-routes]")!.getAttribute("data-expired-routes"));
    expect(routes).toBeGreaterThan(CONFIGURED_HOME_EXPIRED_MAX);
    expect(home.querySelector('a[href="/promos/"]')).not.toBeNull();
    // /promos/ still lists every expired promotion of every route.
    expect(doc("/promos/").querySelectorAll("[data-route-group]")).toHaveLength(routes);
  });
});

describe("with an analytics token", () => {
  it("every page loads the official Cloudflare Web Analytics beacon with it, deferred", () => {
    for (const path of pages()) {
      const scripts = doc(path).querySelectorAll('script[src="https://static.cloudflareinsights.com/beacon.min.js"]');
      expect(scripts, path).toHaveLength(1);
      expect(scripts[0].hasAttribute("defer"), path).toBe(true);
      expect(JSON.parse(scripts[0].getAttribute("data-cf-beacon")!), path).toEqual({ token: FAKE_TOKEN });
    }
  });
});

describe("with a search widget", () => {
  it("uses a supplied search link only on its own date and discloses the commission", () => {
    const paris = doc("/voos/lisboa-paris/");
    const href = "https://example.com/parceiro/calendario";
    expect(paris.querySelectorAll("input[data-partner-link]").map((i) => i.getAttribute("data-partner-link"))).toEqual([href]);
    for (const selector of ["[data-cheapest] [data-cta]", "[data-partner-choice]"]) {
      const box = paris.querySelector(selector)!;
      const link = box.querySelector("a")!;
      expect(link.getAttribute("href")).toBe(href);
      expect(link.getAttribute("rel")).toBe("sponsored nofollow noopener");
      expect(text(box)).toContain("Publicidade:");
      expect(text(link)).toContain("Aviasales");
    }
    expect(paris.querySelector("input[data-partner-link][data-airline-link]")).toBeNull();
    expect(paris.querySelector('[data-calendar-search] a[href="#titulo-pesquisa"]')).not.toBeNull();
  });

  it("is on route and destination pages behind a button: nothing from the partner before a click", () => {
    const withWidget = pages().filter((p) => WIDGET_PAGES.test(p));
    expect(withWidget.length).toBeGreaterThan(10);
    for (const path of withWidget) {
      const page = doc(path);
      const boxes = page.querySelectorAll("[data-search-widget]");
      expect(boxes, path).toHaveLength(1);
      expect(boxes[0].getAttribute("data-src"), path).toBe(FAKE_WIDGET);
      // The visitor's explicit action: a real button with the partner's name.
      const button = boxes[0].querySelector("button[data-search-widget-load]")!;
      expect(button.getAttribute("type"), path).toBe("button");
      expect(button.classList.contains("btn"), path).toBe(true);
      expect(text(button), path).toBe(SEARCH_BUTTON);
      const slot = boxes[0].querySelector("[data-search-widget-slot]")!;
      expect(slot.childNodes.filter((n) => n.toString().trim()).length, path).toBe(0);   // empty until pressed
      // The partner's URL appears once, as data: no script, iframe, link or preconnect loads it.
      const source = pageSource(path, distDir);
      expect(source.split(FAKE_WIDGET.replaceAll("&", "&amp;")).length - 1
        + source.split(FAKE_WIDGET).length - 1, path).toBe(1);
      // (Booking links are <a href>: a click, like the button.)
      for (const el of page.querySelectorAll("script, iframe, img, link, source, object, embed")) {
        for (const attr of ["src", "href", "srcset", "data"]) {
          expect(el.getAttribute(attr) ?? "", path).not.toMatch(/tp\.media|tpwgts|tpembd|tpemd|tpscr|aviasales/);
        }
      }
      // The loader ships with it (click only, no IntersectionObserver), and the affiliate
      // disclosure and the cookie note sit next to it.
      const code = page.querySelectorAll("script").map((s) => s.getAttribute("src")?.startsWith("/")
        ? readFileSync(join(distDir, s.getAttribute("src")!), "utf8") : s.textContent);
      const loader = code.filter((c) => c.includes("data-search-widget"));
      expect(loader.length, path).toBeGreaterThan(0);
      expect(loader.some((c) => c.includes("click")), path).toBe(true);
      expect(loader.some((c) => /IntersectionObserver|"scroll"|pointerdown/.test(c)), path).toBe(false);
      const section = page.querySelector("[data-search-widget-section]")!;
      expect(section.textContent, path).toContain("Publicidade:");
      expect(section.textContent, path).toContain("só aparece depois de carregares no botão");
      expect(section.querySelector('a[href="/privacidade/"]'), path).not.toBeNull();
    }
  });

  it("is nowhere else: not on the home page, promotions or any other page", () => {
    const others = pages().filter((p) => !WIDGET_PAGES.test(p));
    expect(others).toEqual(expect.arrayContaining(["/", "/promos/412-porto-milao/", "/promos/397-lisboa-paris/", "/explorar/"]));
    for (const path of others) {
      const source = pageSource(path, distDir);
      expect(source.includes("tp.media"), path).toBe(false);
      expect(source.includes("data-search-widget"), path).toBe(false);
    }
  });
});

describe("a promotion published on Instagram (D36)", () => {
  it("links its post, once, next to its booking button", () => {
    const page = doc("/promos/412-porto-milao/");
    const links = page.querySelectorAll("[data-post-link] a");
    expect(links.map((a) => a.getAttribute("href"))).toEqual([FAKE_POST_URL]);
    expect(text(links[0])).toBe("Ver no Instagram");
    // The booking button twice (D66: the phone's early one under the price, and the one under
    // the details), plus one link per date of the promotion's dates list (D53: this build's live
    // promotion has two dates; the member's link is build-site.ts's GROUP_MEMBER_LINK).
    // (Counted in the promotion's own article: the route's other low prices follow it, D67.)
    // Three direct links to the airline. Only the other date uses the partner.
    const buttons = page.querySelectorAll('article[data-deal="412"] a[rel~="nofollow"]');
    expect(buttons).toHaveLength(4);
    expect(buttons.filter((a) => a.getAttribute("rel")!.includes("sponsored"))).toHaveLength(1);
    expect(buttons.filter((a) => a.getAttribute("href") === "https://example.com/companhia/412")).toHaveLength(3);
  });

  // The offer named no airline; the recheck that gave the price shown, and its baggage, did.
  it("compares the bag with the limits of the airline of the price shown", () => {
    const link = doc("/promos/412-porto-milao/").querySelectorAll('a[href="/dicas/bagagem-de-mao/#medidas"]');
    expect(link.map(text)).toEqual(["Comparar as medidas da mala"]);
  });

  it("an unpublished or expired promotion has no post link", () => {
    const plain = parse(pageSource("/promos/412-porto-milao/", inject("distDir")), { comment: false });
    expect(plain.querySelectorAll("[data-post-link]")).toHaveLength(0);
    expect(doc("/promos/397-lisboa-paris/").querySelectorAll("[data-post-link]")).toHaveLength(0);
  });
});
