// Run on a real, local site and the matching JSON export. Explicit paths only.
// Reuse the Vitest rules, including text split across tags, attributes and JSON-LD.
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { loadSiteData } from "../src/lib/site-data.ts";
import { traceableAmounts, untraceable } from "../test/trace.ts";

const [site, data] = process.argv.slice(2);
if (!site || !data || process.argv.length !== 4) {
  console.error("Usage: npm run audit:prices -- <site-dir> <data-dir>");
  process.exit(2);
}

const amounts = traceableAmounts(loadSiteData(data));
const report = { pages: 0, withPrices: 0, checked: 0, failures: 0, examples: [] };
for (const path of readdirSync(site, { recursive: true }).sort()) {
  if (!path.endsWith(".html")) continue;
  const { checked, problems } = untraceable(readFileSync(join(site, path), "utf8"), amounts);
  report.pages++;
  if (checked) report.withPrices++;
  report.checked += checked;
  report.failures += problems.length;
  for (const problem of problems) {
    if (report.examples.length < 20) report.examples.push({ path, problem });
  }
}
console.log(JSON.stringify(report, null, 2));
if (!report.pages || (!report.checked && amounts.obs.size)) {
  console.error("No HTML pages or expected prices found. Check the build and export paths.");
  process.exitCode = 1;
}
if (report.failures) process.exitCode = 1;
