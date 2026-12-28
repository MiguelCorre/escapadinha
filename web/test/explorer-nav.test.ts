import { describe, expect, it } from "vitest";
import { ChangedBuild, jumpLabel, originLoader, requestedFields } from "../src/lib/explorer-nav";
import { page, text } from "./html";

describe("going straight to the matching destinations on a phone", () => {
  it("uses the actual number of destinations, or leads to alternatives", () => {
    expect(jumpLabel(0)).toBe("Ver alternativas");
    expect(jumpLabel(1)).toBe("Ver 1 destino");
    expect(jumpLabel(84)).toBe("Ver 84 destinos");
    const doc = page("/explorar/");
    const count = doc.querySelectorAll("#explorer-results > li").length;
    const jump = doc.querySelector("[data-results-jump]")!;
    expect(text(jump)).toBe(jumpLabel(count));
    expect(jump.getAttribute("aria-controls")).toBe("explorer-results");
    expect(doc.querySelector("#destinos-encontrados")!.getAttribute("tabindex")).toBe("-1");
    expect(doc.querySelector("[data-back-filters]")!.getAttribute("href")).toBe("#explorer");
    const retry = doc.querySelector("[data-retry]")!;
    expect(retry.getAttribute("form")).toBe("explorer");
    expect(retry.getAttribute("type")).toBe("submit");
    expect(retry.hasAttribute("hidden")).toBe(true);
    const more = doc.querySelector("[data-more-filters]")!;
    expect(more.getAttribute("aria-expanded")).toBe("false");
    const extra = doc.querySelector("#" + more.getAttribute("aria-controls"))!;
    expect(extra.querySelector('[name="ida"]')).not.toBeNull();
    expect(extra.querySelector('[name="diretos"]')).not.toBeNull();
    expect(extra.querySelector('[name="origem"]')).toBeNull();
  });

  it("does not lose an ambiguous request if an empty duplicate comes first", () => {
    const keys = ["origem", "mes", "ida", "diretos"];
    const query = new URLSearchParams("origem=&origem=OPO&mes=&ida=&ida=&diretos=0&utm_medium=story");
    expect([...requestedFields(keys, query)]).toEqual(["origem", "ida", "diretos"]);
    expect([...requestedFields(keys, new URLSearchParams("mes=&utm_source=instagram"))]).toEqual([]);
  });
});

describe("loading prices after the page opens", () => {
  const origin = { iata: "OPO", file: "/explorar/dados/OPO.json" };
  const generated_at = "2026-12-27T23:49:51Z";
  const good = { generated_at, origin: "OPO", places: { origin: "OPO" }, rows: [], calendar: [] };

  it("shares the request but discards a failure even after the visitor leaves this origin", async () => {
    let calls = 0;
    const load = originLoader(generated_at, async (path, init) => {
      expect(path).toBe(origin.file);
      expect(init?.cache).toBe("no-cache");
      return ++calls === 1 ? new Response("", { status: 503 }) : Response.json(good);
    });
    const first = load(origin);
    expect(load(origin)).toBe(first);
    await expect(first).rejects.toThrow("503");
    await expect(load(origin)).resolves.toEqual(good);
    await expect(load(origin)).resolves.toEqual(good);
    expect(calls).toBe(2);
  });

  it("requires a page refresh for a newer export and rejects mismatched airports", async () => {
    for (const change of [{ generated_at: "2026-12-28T00:01:00Z" }, { generated_at: undefined }]) {
      const load = originLoader(generated_at, async () => Response.json({ ...good, ...change }));
      await expect(load(origin)).rejects.toBeInstanceOf(ChangedBuild);
    }
    for (const change of [{ origin: "LIS" }, { places: { origin: "LIS" } }, { calendar: null }]) {
      const load = originLoader(generated_at, async () => Response.json({ ...good, ...change }));
      await expect(load(origin)).rejects.toThrow("origin");
    }
  });
});
