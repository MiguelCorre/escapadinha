// The built sites of the tests, kept in node_modules/.cache/pn-test-sites/<key>/ (D115). The key
// is the content of every file a build can read, so a run that changed only a test, or nothing,
// builds nothing, and a changed source always builds again. What is left out is listed below, never
// what goes in: a new source file counts by itself.
import { createHash } from "node:crypto";
import { existsSync, readdirSync, readFileSync, renameSync, rmSync, statSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const WEB_DIR = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const REPO = resolve(WEB_DIR, "..");
const CACHE = join(WEB_DIR, "node_modules/.cache/pn-test-sites");
const KEPT = 2;                    // the last sources and the ones before: back and forth is free

const NOT_READ = [/^web\/(node_modules|dist|\.astro|\.lighthouseci|functions)\//, /^web\/src\/data\//, /^web\/test\/.*\.test\.ts$/,
  /^assets\/photos\//];
const ROOTS = ["web", "assets", "contract/site", "docs/design/tokens.json"];

function filesIn(path: string): string[] {
  if (NOT_READ.some((skip) => skip.test(path) || skip.test(`${path}/`))) return [];
  const full = join(REPO, path);
  if (!statSync(full).isDirectory()) return [path];
  return readdirSync(full).sort().flatMap((name) => filesIn(`${path}/${name}`));
}

/** Hash of every file the test builds can read, and of the Node that runs them. */
export function siteKey(): string {
  const hash = createHash("sha256").update(process.version);
  for (const path of ROOTS.flatMap(filesIn)) hash.update(`\0${path}\0`).update(readFileSync(join(REPO, path)));
  return hash.digest("hex").slice(0, 20);
}

/** The folder with the sites of `key`, made by `build` (into a folder of its own, moved into
 * place once complete) unless an earlier run did. */
export async function cachedSites(key: string, build: (dir: string) => Promise<void>): Promise<string> {
  const dir = join(CACHE, key);
  if (existsSync(dir)) return dir;
  const partial = `${dir}.${process.pid}`;
  try {
    await build(partial);
    if (!existsSync(dir)) renameSync(partial, dir);      // else another run finished first
  } finally {
    rmSync(partial, { recursive: true, force: true });
  }
  const old = readdirSync(CACHE).filter((name) => name !== key && !name.includes("."))
    .sort((a, b) => statSync(join(CACHE, b)).mtimeMs - statSync(join(CACHE, a)).mtimeMs);
  for (const name of old.slice(KEPT - 1)) rmSync(join(CACHE, name), { recursive: true, force: true });
  return dir;
}
