import { readdirSync, readFileSync } from "node:fs";
import { defineConfig } from "vitest/config";

// Three projects (D115), a file's own contents say which:
// - "unit": needs no built site, so it starts at once;
// - "site": reads built pages (test/html.ts) or uses inject(), after test/build-site.ts built the
//   three sites. Its files share their worker's modules (isolate: false), so each page is parsed
//   once per worker, not once per file: a page from html.ts is read, never changed;
// - "browser": acts on a built page inside jsdom (test/dom.ts), each file in a world of its own.
const files = readdirSync("test", { recursive: true, encoding: "utf8" })
  .map((name) => `test/${name.replaceAll("\\", "/")}`).filter((name) => name.endsWith(".test.ts"));
const projectOf = (name: string): string => {
  const source = readFileSync(name, "utf8");
  if (source.startsWith("// @vitest-environment jsdom")) return "browser";
  return /\binject\(|from "(\.\.?\/)+(html|build-site)"/.test(source) ? "site" : "unit";
};
const project = (name: string, options: object = {}) =>
  ({ extends: true as const, test: { name, include: files.filter((file) => projectOf(file) === name), ...options } });
const globalSetup = ["test/build-site.ts"];

export default defineConfig({
  test: {
    testTimeout: 30_000,
    hookTimeout: 180_000,
    projects: [project("unit"), project("site", { globalSetup, isolate: false }), project("browser", { globalSetup })],
  },
});
