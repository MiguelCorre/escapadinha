// `npm run lhci`: one visit per page. When a page scores within the noise of the limit, or under
// it, every page of this run gets three visits and the median decides (lighthouserc.cjs).
import { spawnSync } from "node:child_process";

const lighthouse = (visits) =>
  spawnSync("npx --yes @lhci/cli@0.15.1 autorun --config=lighthouserc.cjs", {
    shell: true,
    stdio: "inherit",
    env: { ...process.env, LHCI_VISITS: String(visits) },
  }).status === 0;

process.exit(lighthouse(1) || lighthouse(3) ? 0 : 1);
