import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { dayMonthYear, measurement } from "../src/lib/format";
import { bagFit, LIMITS_READ, personalItems, readBag } from "../src/lib/luggage";
import { page, text } from "./html";

const [ryanair, easyjet, tap] = personalItems;
function compare(height: string, width: string, depth: string, weight = "") {
  const parsed = readBag({ height, width, depth, weight });
  if ("error" in parsed) throw new Error(parsed.error);
  return personalItems.map((item) => bagFit(parsed.bag, item));
}

describe("the small underseat bag", () => {
  it("can turn the bag but cannot compensate an excess with unused volume", () => {
    const [fr, ej, tp] = compare("20", "40", "30");
    expect(fr).toEqual({ over: false, excess: [0, 0, 0], weight: null });
    expect(ej.over).toBe(false);
    expect(tp.excess).toEqual([0, 0, 500]);
    expect(compare("41", "10", "10")[0].over).toBe(true);
    expect(compare("45", "36", "20", "90")[1].over).toBe(false);     // no confirmed weight limit
    expect(compare("40", "30", "15", "2")[2].over).toBe(false);
    expect(compare("40", "30", "15", "2,01")[2].over).toBe(true);           // the weight alone
    expect([ryanair.code, easyjet.code, tap.code]).toEqual(["FR", "U2", "TP"]);
  });
  it("distinguishes a missing weight, a weight without a known limit and a measured excess", () => {
    expect(compare("39", "29", "15")[2].weight).toBeNull();
    const [fr, ej, tp] = compare("40,10", "30.5", "15", "2,05");
    expect(fr.excess).toEqual([10, 50, 0]);
    expect(fr.weight).toBeNull();
    expect(ej.weight).toBeNull();
    expect(tp.weight).toBe(5);
    expect(measurement(5, "kg")).toBe("0,05\u00a0kg");
    expect(measurement(150, "cm")).toBe("1,5\u00a0cm");
  });
  it.each(["", "0", "1.001", "-10", "1e2", "30 cm", "NaN", "1,2.3"])(
    "rejects an invalid dimension %s", (depth) => {
      expect(readBag({ height: "40", width: "30", depth, weight: "" })).toEqual({ error: "depth" });
    });
  it("keeps all limits and the three official sources readable without a script", () => {
    const bag = page("/dicas/bagagem-de-mao/");
    const tool = bag.querySelector("#medidas")!;
    expect(tool.querySelectorAll("form[hidden] input").length).toBe(4);
    for (const carrier of personalItems) {
      const row = tool.querySelector(`[data-airline-limit=${carrier.code}]`)!;
      expect(row.textContent).toContain(carrier.cm.join(" × "));
      expect(row.textContent!.match(/\d+ kg/g)).toEqual(carrier.kg === null ? null : [`${carrier.kg} kg`]);
      expect(row.querySelector("a")!.getAttribute("href")).toBe(carrier.source);
    }
    expect(text(tool)).toContain(`Limites consultados a ${dayMonthYear(LIMITS_READ)}.`);
    // A reader cannot be told that a page was read after the article was last checked against it.
    const front = readFileSync(resolve(dirname(fileURLToPath(import.meta.url)), "../src/content/tips/bagagem-de-mao.mdx"), "utf8");
    expect(front).toContain(`last_checked: ${LIMITS_READ}`);
    expect(bag.querySelector('a[href="#medidas"]')).toBeTruthy();
    expect(page("/dicas/voos-baratos/").querySelector("[data-bag-sizer]")).toBeNull();
  });
});
