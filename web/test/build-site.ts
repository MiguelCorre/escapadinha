// The three sites the HTML tests read, built by the globalSetup of the "site" project
// (vitest.config.ts) and kept between runs while no source changes (site-cache.ts, D115):
// - the committed fixtures (contract/site/v1/fixtures): inject("distDir");
// - the same fixtures with the third-party settings filled in with fake values (D34: analytics
//   token and search widget) and the live promotion published on Instagram with a fake post URL
//   (D36): inject("configuredDistDir"). It also connects an insurance programme (fake brand and
//   link, D37), so the block that renders nothing on the fixtures renders there, and drops the
//   activities link (configured, link not created yet: nothing rendered, a warning);
// - the synthetic dataset the size of the real data (#14): inject("scale").
// The builds' output is kept for the tests of their warnings (inject("buildLog"),
// "configuredBuildLog").
import { spawn } from "node:child_process";
import { cpSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import type { TestProject } from "vitest/node";
import type { Offer, PriceDrop } from "../src/lib/contract";
import { cachedSites, siteKey } from "./site-cache";
import { writeSyntheticData } from "./synthetic-data";

const WEB_DIR = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const FIXTURES = resolve(WEB_DIR, "../contract/site/v1/fixtures");

/** Clearly fake values for the configured build: never a real token or widget. */
export const FAKE_ANALYTICS_TOKEN = "fakeTestToken0000000000000000000";
export const FAKE_SEARCH_WIDGET = "https://tp.media/content?fake=test-only&promo_id=0";
/** The live promotion published on Instagram (D36): its post link on the page. */
export const FAKE_POST_URL = "https://www.instagram.com/p/fake-test-only/";
/** An insurance programme connected in the configured build (D37). */
export const FAKE_INSURANCE_BRAND = "Seguradora de Teste";
export const FAKE_INSURANCE_LINK = "https://example.com/parceiro/seguro-de-teste";
/** A hotel programme connected in the configured build (D73): a link for Milan (the live
 * promotion 412's city) and for Paris (a live grouped promotion and expired ones), none for
 * the other hubs. */
export const FAKE_HOTELS_BRAND = "Estadias de Teste";
export const FAKE_HOTEL_LINKS: Record<string, string> = {
  MIL: "https://example.com/parceiro/destino-milao",
  PAR: "https://example.com/parceiro/destino-paris",
};
/** The home page's cap on expired cards in the configured build (D60). */
export const CONFIGURED_HOME_EXPIRED_MAX = 2;
/** A reviewed school-holiday calendar in the configured build (D61): a break with fixture low
 * prices inside its window, one already past, one with none; two networks. */
export const SCHOOL_BREAKS = [
  { slug: "teste-dezembro-2026-continente", name: "Férias de teste", network: "continente",
    start: "2026-12-05", end: "2026-12-20", window: { start: "2026-12-04", end: "2026-12-21" } },
  { slug: "teste-outubro-2026-continente", name: "Férias de teste", network: "continente",
    start: "2026-10-01", end: "2026-10-05", window: { start: "2026-09-30", end: "2026-10-06" } },
  { slug: "teste-maio-2027-madeira", name: "Férias de teste", network: "madeira",
    start: "2027-05-03", end: "2027-05-07", window: { start: "2027-05-02", end: "2027-05-08" } },
];
export const SCHOOL_NETWORKS = [
  { key: "continente", name: "Continente", source: "https://example.com/despacho-de-teste", source_name: "Despacho de teste" },
  { key: "madeira", name: "Madeira", source: "https://example.com/joram-de-teste", source_name: "Despacho de teste da Madeira" },
];
/** Page scripts (calendar-choice, budget-form): Saturdays in December from Lisboa to Barcelona on
 * the airline's own terms (75 €, 49 €, 80 €: the middle one is the cheaper week of the other two),
 * and one Monday with a partner search. The month's other days have no link. */
export const CALENDAR_ROUTE = "LIS-BCN";
export const AIRLINE_WEEKS = { "2026-12-05": 72964, "2026-12-12": 72959, "2026-12-19": 73591 };
export const airlineLinkOn = (dep: string) =>
  `https://www.ryanair.com/pt/pt/trip/flights/select?adults=1&dateOut=${dep}&originIata=LIS&destinationIata=BCN`;
export const PARTNER_DAY = { obs: 72960, dep: "2026-12-14", link: "https://example.com/parceiro/barcelona-14-dez" };
/** The second live date of the live promotion in the configured build (D53). */
export const GROUP_MEMBER_ID = 1008;
export const GROUP_MEMBER_OBS = 999001;
export const GROUP_MEMBER_PRICE = 71;
export const GROUP_MEMBER_LINK = "https://example.com/parceiro/site-deal-1008";
/** The member's last recheck (D53): a euro up, within the tolerance, on its own observation. */
export const GROUP_MEMBER_LATEST_OBS = 999002;
export const GROUP_MEMBER_LATEST_PRICE = 72;

/** An observed price drop on the configured build's Lisboa-Barcelona route (D85): no committed
 * fixture has one. The current fare is the fixture's own cheapest offer; the older prices are
 * test values, with gaps in the reference week. */
export const DROP_ROUTE = "LIS-BCN";
export const DROP_PREVIOUS_OBS = 999101;
export const DROP_PREVIOUS_PRICE = 70;
const DROP_WEEK: [string, { obs: number; price: number } | null][] = [
  ["2026-10-25", { obs: 999102, price: 98 }], ["2026-10-26", null],
  ["2026-10-27", { obs: 999103, price: 84 }], ["2026-10-28", { obs: DROP_PREVIOUS_OBS, price: DROP_PREVIOUS_PRICE }],
  ["2026-10-29", null], ["2026-10-30", { obs: 999104, price: 84 }], ["2026-10-31", null],
];

/** The contract's `drop` for a route whose cheapest offer is `current`. */
export function observedDrop(cheapest: Offer): PriceDrop {
  const current: Offer = { ...cheapest, baggage: false, times: ["09:20", "18:45"] };
  const at = (day: string) => `${day}T15:00:00Z`;
  return {
    current, previous: { ...current, obs: DROP_PREVIOUS_OBS, price: DROP_PREVIOUS_PRICE, fetched_at: at("2026-10-28") },
    days: DROP_WEEK.filter(([, quote]) => quote).length,
    percent: Math.floor(100 * (1 - current.price / DROP_PREVIOUS_PRICE)),
    source: "ryanair", seen_at: current.fetched_at,
    week: DROP_WEEK.map(([day, quote]) => ({ day, quote: quote && { ...quote, seen_at: at(day) } })),
    booking_link: "https://www.ryanair.com/pt/pt/trip/flights/select?teste=descida",
  };
}

interface Build { synced: Promise<void>; done: Promise<void> }

/** `astro build` of `dataDir` into `<dir>/<name>`, its output in `<name>.log`, the seconds it took
 * in `<name>.seconds`. Its own cache folder: two builds must not share the content store. */
function build(dir: string, name: string, dataDir: string): Build {
  const started = performance.now();
  let synced = () => {};
  const child = spawn(
    process.execPath,
    // --force: Astro's content cache ignores front matter schema changes (D37).
    [join(WEB_DIR, "node_modules/astro/bin/astro.mjs"), "build", "--force", "--outDir", join(dir, name)],
    { cwd: WEB_DIR, env: { ...process.env, SITE_DATA_DIR: dataDir, SITE_ARTICLE_PHOTOS: "{}",
      ASTRO_CACHE_DIR: join(dir, `${name}.cache`), ASTRO_TELEMETRY_DISABLED: "1" } },
  );
  let log = "";
  for (const stream of [child.stdout, child.stderr]) {
    stream.setEncoding("utf8").on("data", (text: string) => {
      log += text;
      if (log.includes("Synced content")) synced();
    });
  }
  const done = new Promise<void>((finished, failed) => {
    child.on("error", failed).on("close", (code) => {
      if (code !== 0) return failed(new Error(`astro build (${name}) failed:\n${log}`));
      writeFileSync(join(dir, `${name}.log`), log);
      writeFileSync(join(dir, `${name}.seconds`), String((performance.now() - started) / 1000));
      rmSync(join(dir, `${name}.cache`), { recursive: true, force: true });
      finished();
    });
  });
  return { done, synced: Promise.race([done, new Promise<void>((resolve) => { synced = resolve; })]) };
}

async function buildSites(dir: string): Promise<void> {
  mkdirSync(dir, { recursive: true });
  configureData(join(dir, "configured-data"));
  writeFileSync(join(dir, "scale.json"), JSON.stringify(writeSyntheticData(join(dir, "scale-data"))));
  // The first build writes the content modules in web/.astro/, which the others find unchanged
  // and leave alone: from there on they run side by side.
  const first = build(dir, "dist", FIXTURES);
  await first.synced;
  const others = [build(dir, "configured", join(dir, "configured-data")), build(dir, "scale", join(dir, "scale-data"))];
  // Every build is over before a failure is reported: the folder is deleted then.
  for (const result of await Promise.allSettled([first, ...others].map((b) => b.done))) {
    if (result.status === "rejected") throw result.reason;
  }
}

export default async function setup(project: TestProject) {
  const dir = await cachedSites(siteKey(), buildSites);
  const read = (file: string) => readFileSync(join(dir, file), "utf8");
  project.provide("distDir", join(dir, "dist"));
  project.provide("buildLog", read("dist.log"));
  project.provide("configuredDistDir", join(dir, "configured"));
  project.provide("configuredBuildLog", read("configured.log"));
  project.provide("scale", { distDir: join(dir, "scale"), dataDir: join(dir, "scale-data"),
    seconds: Number(read("scale.seconds")), data: join(dir, "scale.json") });
}

/** The fixtures with fake third parties and the states no committed fixture has, into `configuredData`. */
function configureData(configuredData: string): void {
  cpSync(FIXTURES, configuredData, { recursive: true });
  const routesFile = join(configuredData, "routes.json");
  const routes = JSON.parse(readFileSync(routesFile, "utf8"));
  const paris = routes.routes.find((r: { key: string }) => r.key === "LIS-PAR");
  const first = paris.calendar.find((d: { obs: number }) => d.obs === paris.cheapest.obs);
  first.partner_link = "https://example.com/parceiro/calendario";
  for (const day of paris.calendar) day.found_at = "2026-11-01T10:35:10Z";
  const dropped = routes.routes.find((r: { key: string }) => r.key === DROP_ROUTE);
  dropped.drop = observedDrop(dropped.cheapest);
  const barcelona = routes.routes.find((r: { key: string }) => r.key === CALENDAR_ROUTE);
  for (const day of barcelona.calendar) {
    if (day.obs === PARTNER_DAY.obs) day.partner_link = PARTNER_DAY.link;
    if (Object.values(AIRLINE_WEEKS).includes(day.obs)) Object.assign(day, {
      airline: "FR", arrival_airport: "BCN", stops: 0, baggage: false, times: ["07:10", "21:35"],
      airline_link: airlineLinkOn(day.dep) });
  }
  writeFileSync(routesFile, JSON.stringify(routes));
  const meta = JSON.parse(readFileSync(join(configuredData, "meta.json"), "utf8"));
  writeFileSync(join(configuredData, "meta.json"), JSON.stringify({
    ...meta, analytics_token: FAKE_ANALYTICS_TOKEN, search_widget: FAKE_SEARCH_WIDGET,
    detector: { ...meta.detector, max_unchecked_hours: 6 },
    home_expired_max: CONFIGURED_HOME_EXPIRED_MAX,     // D60: below the fixtures' route count
    files: { ...meta.files, school_holidays: "school-holidays.json" },
  }));
  // D61: a reviewed calendar, so the break pages and the explorer's filter build here (the
  // committed fixture is the real draft: unreviewed, no break).
  const origins = JSON.parse(readFileSync(join(configuredData, "origins.json"), "utf8")).origins;
  writeFileSync(join(configuredData, "school-holidays.json"), JSON.stringify({
    version: 1, reviewed: true, last_checked: "2026-11-05", networks: SCHOOL_NETWORKS,
    breaks: SCHOOL_BREAKS.map((b) => ({
      ...b, origins: origins.map((o: { iata: string; slug: string }) => ({ iata: o.iata, path: `/ferias-escolares/${b.slug}/${o.slug}/` })),
    })),
  }));
  const promotions = JSON.parse(readFileSync(join(configuredData, "promotions.json"), "utf8"));
  for (const p of promotions.promotions) {
    if (p.live) Object.assign(p, { status: "published", post_url: FAKE_POST_URL });
    if (p.id === 403) p.expired.reason += " e já não é promoção face ao preço habitual (58,50 €)";
  }
  // D53: the live promotion gets a second live date (a dearer trip a week later) in the same
  // group: one page, two dates, the member's own old URL is no page.
  const lead = promotions.promotions.find((p: any) => p.live);
  const member = JSON.parse(JSON.stringify(lead));
  // Mixed group: the direct lead must not hide the next date's partner disclosure.
  Object.assign(lead, { link_kind: "airline", seller: "Companhia de teste",
    booking_link: "https://example.com/companhia/412" });
  lead.latest = { ...lead.offer, ...lead.latest, airline: "FR" };
  lead.offer.airline = null;
  Object.assign(member, { id: GROUP_MEMBER_ID, status: "approved", post_url: null, images: null,
    booking_link: GROUP_MEMBER_LINK, also_seen: [] });
  Object.assign(member.offer, { obs: GROUP_MEMBER_OBS, price: GROUP_MEMBER_PRICE,
    departure: "2027-02-19", return: "2027-02-22", found_date: "2026-11-01" });
  member.latest = { obs: GROUP_MEMBER_LATEST_OBS, price: GROUP_MEMBER_LATEST_PRICE };   // rose 1 € since
  const group = { id: 1, path: lead.path, lead: false, dates: [lead.id, member.id] };
  lead.promotion = { ...group, lead: true };
  member.promotion = { ...group };
  promotions.promotions.push(member);
  writeFileSync(join(configuredData, "promotions.json"), JSON.stringify(promotions));
  const affiliates = JSON.parse(readFileSync(join(configuredData, "affiliates.json"), "utf8"));
  affiliates.programmes.insurance = { brand: FAKE_INSURANCE_BRAND };
  affiliates.links = affiliates.links.filter((l: { programme: string }) => l.programme !== "activities");
  affiliates.links.push({ article: "itineraries/paris-em-3-dias", programme: "insurance", url: FAKE_INSURANCE_LINK });
  affiliates.programmes.hotels = { brand: FAKE_HOTELS_BRAND };
  affiliates.destinations = Object.entries(FAKE_HOTEL_LINKS)
    .map(([destination, url]) => ({ destination, programme: "hotels", url }));
  writeFileSync(join(configuredData, "affiliates.json"), JSON.stringify(affiliates));
}

declare module "vitest" {
  export interface ProvidedContext {
    distDir: string;
    configuredDistDir: string;
    buildLog: string;
    configuredBuildLog: string;
    scale: { distDir: string; dataDir: string; seconds: number; data: string };
  }
}
