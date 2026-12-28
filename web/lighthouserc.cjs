// Lighthouse CI on the fixture build (web/dist): one page of each type, mobile, at least 0.9 on
// performance, accessibility and SEO (D115). `npm run lhci` (scripts/lhci.mjs) visits each page
// once and asks for 0.94: over 234 reports of six pull requests, three visits of a page never
// differed by more than 0.04. Under that it visits three times, and the median must reach 0.9:
// the first page on a machine that just started can score 0.82 and 1 a minute later.
// LHCI_SHARD=2/4 measures the second quarter of the pages: web.yml runs the quarters side by side,
// each on a machine of its own, so no page is measured while another one loads.
const PAGES = [
  "/",
  "/promos/412-porto-milao/",
  "/promos/397-lisboa-paris/",
  "/voos/lisboa-paris/",
  "/partidas/lisboa/",
  "/partidas/porto/meses/",
  "/destinos/paris/",
  "/explorar/",
  "/pontes/1-dezembro-2026/porto/",
  "/roteiros/paris-em-3-dias/",
  "/dicas/dica-de-teste/",
  "/privacidade/",
  "/sobre/",
];
const [shard, shards] = (process.env.LHCI_SHARD || "1/1").split("/").map(Number);
const visits = Number(process.env.LHCI_VISITS || 1);
const enough = ["error", visits === 1 ? { minScore: 0.94 } : { minScore: 0.9, aggregationMethod: "median-run" }];

module.exports = {
  ci: {
    collect: {
      staticDistDir: "./dist",
      url: PAGES.filter((_, i) => i % shards === shard - 1).map((path) => `http://localhost${path}`),
      numberOfRuns: visits,
      settings: {
        onlyCategories: ["performance", "accessibility", "seo"],
        formFactor: "mobile",
        screenEmulation: { mobile: true, width: 412, height: 823, deviceScaleFactor: 1.75, disabled: false },
        throttlingMethod: "simulate",
        skipAudits: ["is-crawlable"],
      },
    },
    assert: {
      assertions: {
        "categories:performance": enough,
        "categories:accessibility": enough,
        "categories:seo": enough,
      },
    },
    upload: { target: "filesystem", outputDir: "./.lighthouseci/reports" },
  },
};
