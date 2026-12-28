// `npm run lhci`: one visit per page. A page that scores within the noise of the limit, or under
// it, gets three visits, and the median decides (lighthouserc.cjs).
import { spawnSync } from "node:child_process";
import { readFileSync, rmSync } from "node:fs";

const FAILURES = ".lighthouseci/assertion-results.json";
const lighthouse = (env) =>
  spawnSync("npx --yes @lhci/cli@0.15.1 autorun --config=lighthouserc.cjs", {
    shell: true,
    stdio: "inherit",
    env: { ...process.env, ...env },
  }).status === 0;

/** The pages of the last run that did not reach their score, as `/a/,/b/`. */
function unclear() {
  const urls = JSON.parse(readFileSync(FAILURES, "utf8")).map(({ url }) => new URL(url).pathname);
  return [...new Set(urls)].join(",");
}

rmSync(FAILURES, { force: true });
process.exit(lighthouse({ LHCI_VISITS: "1" }) || lighthouse({ LHCI_VISITS: "3", LHCI_PAGES: unclear() }) ? 0 : 1);
