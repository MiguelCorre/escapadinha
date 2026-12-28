// What keeps the built sites of the tests honest (site-cache.ts, D115): a site is stored only under
// the sources it was built from.
import { existsSync, mkdirSync, mkdtempSync, readdirSync, rmSync, utimesSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { cachedSites, sources } from "./site-cache";

let cache: string;
beforeEach(() => { cache = mkdtempSync(join(tmpdir(), "pn-sites-")); });
afterEach(() => rmSync(cache, { recursive: true, force: true }));

const build = async (dir: string) => {
  mkdirSync(dir);
  writeFileSync(join(dir, "index.html"), "built");
};
/** A stored folder, last used `hours` ago. */
const stored = (name: string, hours: number) => {
  mkdirSync(join(cache, name));
  const then = Date.now() / 1000 - hours * 3600;
  utimesSync(join(cache, name), then, then);
};

describe("the test sites' cache", () => {
  it("builds once per content of the sources", async () => {
    const dir = await cachedSites(() => "aaa", build, cache);
    expect(readdirSync(dir)).toEqual(["index.html"]);
    expect(await cachedSites(() => "aaa", () => Promise.reject(new Error("built again")), cache)).toBe(dir);
  });

  it("stores nothing when a source changes during the build", async () => {
    let source = "aaa";
    const edited = cachedSites(() => source, async (dir) => { await build(dir); source = "bbb"; }, cache);
    await expect(edited).rejects.toThrow(/changed while/);
    expect(readdirSync(cache)).toEqual([]);
  });

  it("keeps the last two sites and another run's build, and nothing that was cut short", async () => {
    stored("old", 3);
    stored("last", 2);
    stored("half.old", 0);
    stored("killed.123", 4);
    stored("running.456", 0);
    await cachedSites(() => "new", build, cache);
    expect(readdirSync(cache).sort()).toEqual(["last", "new", "running.456"]);
  });

  it("depends on every source, on the installed packages and on no test", () => {
    const files = sources();
    expect(files).toEqual(expect.arrayContaining(["web/src/pages/index.astro", "web/package-lock.json",
      "web/node_modules/.package-lock.json", "web/test/build-site.ts", "contract/site/v1/fixtures/meta.json"]));
    expect(files.filter((file) => file.endsWith(".test.ts") || !existsSync(join("..", file)))).toEqual([]);
  });
});
