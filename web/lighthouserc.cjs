// Lighthouse CI on the fixture build (web/dist): one page of each type, mobile, at least 0.9 on
// performance, accessibility and SEO. One run per page (D115): over 234 reports of six pull
// requests the lowest score was 0.95 and three runs of a page never differed by more than 0.04.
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
const atLeast90 = ["error", { minScore: 0.9 }];

module.exports = {
  ci: {
    collect: {
      staticDistDir: "./dist",
      url: PAGES.filter((_, i) => i % shards === shard - 1).map((path) => `http://localhost${path}`),
      numberOfRuns: 1,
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
        "categories:performance": atLeast90,
        "categories:accessibility": atLeast90,
        "categories:seo": atLeast90,
      },
    },
    upload: { target: "filesystem", outputDir: "./.lighthouseci/reports" },
  },
};
