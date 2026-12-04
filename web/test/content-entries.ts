// The content entries as a fixture build sees them: real (src/content/) and test-only
// (test/fixtures/content/). Which real entries are reviewed is read from the files, so Miguel's
// approving one never breaks a test (D33, D74).
import { readdirSync, readFileSync } from "node:fs";
import { parseFrontmatter } from "@astrojs/internal-helpers/frontmatter";
import { contentPath, isVisible, type ContentKind } from "../src/lib/content";

/** Every entry of a collection with its front matter as the site reads it and whether the
 * fixture build shows it. */
export function entries<T extends { reviewed: boolean; fixture: boolean }>(kind: ContentKind,
  schema: { parse: (front: unknown) => T }) {
  return ["../src/content", "./fixtures/content"].flatMap((folder) => {
    const dir = new URL(`${folder}/${kind}/`, import.meta.url);
    return readdirSync(dir).filter((f) => f.endsWith(".mdx")).map((f) => {
      const data = schema.parse(parseFrontmatter(readFileSync(new URL(f, dir), "utf8")).frontmatter);
      const id = f.replace(/\.mdx$/, "");
      return { id, path: contentPath(kind, id), data, built: isVisible(data, { dev: false, fixtureBuild: true }) };
    });
  });
}
