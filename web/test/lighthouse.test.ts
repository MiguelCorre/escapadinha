// What Lighthouse CI measures (lighthouserc.cjs): pages the fixture build has, each on exactly one
// of the machines web.yml starts.
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { afterEach, describe, expect, it, vi } from "vitest";
import { builtPages } from "./html";

const require = createRequire(import.meta.url);
const FILE = require.resolve("../lighthouserc.cjs");

function measured(shard?: string): string[] {
  vi.stubEnv("LHCI_SHARD", shard);
  delete require.cache[FILE];
  return require(FILE).ci.collect.url.map((url: string) => new URL(url).pathname);
}
afterEach(() => vi.unstubAllEnvs());

describe("Lighthouse", () => {
  it("measures the explorer, a ponte page and nothing that is not built", () => {
    const pages = measured();
    expect(pages).toEqual(expect.arrayContaining(["/", "/explorar/", "/pontes/1-dezembro-2026/porto/"]));
    expect(pages.filter((path) => !builtPages().includes(path))).toEqual([]);
  });

  it("measures every page once over the machines of the workflow", () => {
    const workflow = readFileSync("../.github/workflows/web.yml", "utf8");
    const shards = JSON.parse(/shard: (\[.*\])/.exec(workflow)![1]) as number[];
    expect(workflow).toContain(`LHCI_SHARD: \${{ matrix.shard }}/${shards.length}`);
    expect(shards.flatMap((shard) => measured(`${shard}/${shards.length}`)).sort()).toEqual(measured().sort());
  });
});
