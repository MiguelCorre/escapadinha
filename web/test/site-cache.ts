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
const HOUR = 3_600_000;            // no build takes that long: an older partial folder was left behind

const NOT_READ = [/^web\/(node_modules|dist|\.astro|\.lighthouseci|functions)\//, /^web\/src\/data\//, /^web\/test\/.*\.test\.ts$/,
  /^assets\/photos\//];
const ROOTS = ["web", "assets", "contract/site", "docs/design/tokens.json"];

function filesIn(path: string): string[] {
  if (NOT_READ.some((skip) => skip.test(path) || skip.test(`${path}/`))) return [];
  const full = join(REPO, path);
  if (!statSync(full).isDirectory()) return [path];
  return readdirSync(full).sort().flatMap((name) => filesIn(`${path}/${name}`));
}

/** Every file the test builds can read, relative to the repository; for the packages, npm's list
 * of what is installed. */
export const sources = (): string[] => [...ROOTS.flatMap(filesIn), "web/node_modules/.package-lock.json"];

/** Hash of the sources, and of the Node that runs the builds. */
export function siteKey(): string {
  const hash = createHash("sha256").update(process.version);
  for (const path of sources()) hash.update(`\0${path}\0`).update(readFileSync(join(REPO, path)));
  return hash.digest("hex").slice(0, 20);
}

/** The folder with the sites of the sources as they are now (`key()`), made by `build` (into a
 * folder of its own, moved into place once complete) unless an earlier run did. A build reads
 * its files over many seconds: when `key()` is another one after it, nothing is stored and the
 * run fails, or the next one would test the wrong site and call a broken page good. */
export async function cachedSites(key: () => string, build: (dir: string) => Promise<void>, cache = CACHE): Promise<string> {
  const now = key();
  const dir = join(cache, now);
  if (existsSync(dir)) return dir;
  const partial = `${dir}.${process.pid}`;
  try {
    await build(partial);
    if (key() !== now) throw new Error("a source changed while the test sites were built: run the tests again");
    if (!existsSync(dir)) renameSync(partial, dir);      // else another run finished first
  } finally {
    rmSync(partial, { recursive: true, force: true });
  }
  tidy(cache, now);
  return dir;
}

/** Deletes all but the `KEPT` last sites, and what a killed run left. A site gets another name
 * first, so one that is only half deleted is never read. */
function tidy(cache: string, now: string): void {
  const age = (name: string) => Date.now() - statSync(join(cache, name)).mtimeMs;
  // Another program may have a file of it open: the next build tries again.
  const attempt = (step: () => void) => { try { step(); } catch { /* see above */ } };
  const names = readdirSync(cache).filter((name) => name !== now && !name.endsWith(".old"));
  const old = names.filter((name) => !name.includes(".")).sort((a, b) => age(a) - age(b)).slice(KEPT - 1);
  const cut = names.filter((name) => name.includes(".") && age(name) > HOUR);
  for (const name of [...old, ...cut]) attempt(() => renameSync(join(cache, name), join(cache, `${name}.old`)));
  for (const name of readdirSync(cache).filter((left) => left.endsWith(".old"))) {
    attempt(() => rmSync(join(cache, name), { recursive: true, force: true }));
  }
}
