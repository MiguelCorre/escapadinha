import { describe, expect, it } from "vitest";
import { carrierSearch } from "../src/lib/carrier-search";
import { page, text } from "./html";

describe("Official searches on domestic routes", () => {
  it("only links to checked routes and preserves the direction, including the islands", () => {
    expect(carrierSearch("TER-LIS")).toEqual([
      { name: "Azores Airlines", href: "https://flights.azoresairlines.pt/pt/voos-de-terceira-para-lisboa" },
      { name: "TAP Air Portugal", href: "https://www.flytap.com/pt_pt/voos-de-terceira-para-lisboa" },
    ]);
    expect(carrierSearch("LIS-TER").map((a) => a.href)).toSatisfy((urls: string[]) =>
      urls.length === 2 && urls.every((s) => s.endsWith("lisboa-para-terceira")));
    expect(carrierSearch("PDL-SJZ")[0].href).toMatch(/ponta-delgada-para-ilha-de-sao-jorge$/);
    expect(carrierSearch("FNC-PXO")[0].href).toBe("https://www.bintercanarias.com/pt/voos-baratos/fnc/pxo");
    for (const key of ["PXO-FNC", "LIS-CDG", "//example.com", "constructor", "__proto__"])
      expect(carrierSearch(key)).toEqual([]);
  });

  it("keeps the airline's search separate from the observed price and booking links", () => {
    const area = page("/voos/lisboa-madeira/").querySelector("[data-carrier-search]")!;
    expect(area.hasAttribute("open")).toBe(false);
    expect(text(area)).toContain("não dão comissão");
    expect(text(area)).not.toMatch(/€|desconto|reservar/i);
    expect(area.querySelector("script,iframe,[data-obs],[data-cta]")).toBeNull();
    const link = area.querySelector("a")!;
    expect(link.getAttribute("href")).toBe("https://www.flytap.com/pt_pt/voos-de-lisboa-para-funchal");
    expect(link.getAttribute("rel")).toContain("noreferrer");
    expect(page("/voos/lisboa-paris/").querySelector("[data-carrier-search]")).toBeNull();
  });
});
