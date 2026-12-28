// The Function's live check is a port of the pipeline's (D26, D29): the shared cases in
// contract/review/v1/fixtures/live-check-cases.json run here and in tests/test_live_check_cases.py.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { CheckError, liveCheck, recheckPayload } from "../../functions/_lib/review/live-check";
import { CONTRACT, deal, FakeNet, item, NOW, PRICES, pricesPayload } from "./helpers";

const CASES = JSON.parse(readFileSync(resolve(CONTRACT, "fixtures/live-check-cases.json"), "utf8"));

function target(c: any) {
  const d = { ...CASES.defaults.deal, ...(c.deal ?? {}) };
  return {
    price_eur: d.price_eur, departure_date: d.departure_date, return_date: d.return_date, direct: d.direct,
    // Only when the case has them: a deal without them is an older snapshot (`direct` only).
    ...("transfers" in d ? { transfers: d.transfers, return_transfers: d.return_transfers } : {}),
    ...("typical_low_eur" in d ? { typical_low_eur: d.typical_low_eur } : {}),
    live_check: { query: { origin: d.origin, destination: d.destination,
      departure_at: d.departure_date.slice(0, 7) }, rules: d.rules,
      arrival_iata: d.arrival_iata, airline_code: d.airline_code,
      ...("tolerance_pct" in d ? { tolerance_pct: d.tolerance_pct, threshold: d.threshold, min_saving: d.min_saving } : {}) },
  };
}

/** it.each rows: [name, case]. */
const named = (cases: any[]): [string, any][] => cases.map((c) => [c.name, c]);

function payload(c: any) {
  return c.payload ?? { success: true, currency: "eur",
    data: c.items.map((i: any) => ({ ...CASES.defaults.item, ...i })) };
}

describe("live check: shared cases with the pipeline", () => {
  it.each(named(CASES.cases))("%s", (_, c: any) => {
    const now = new Date(c.now ?? CASES.defaults.now);
    expect(recheckPayload(target(c), payload(c), now)).toEqual(c.expected);
  });

  it.each(named(CASES.failures.cases))("provider failure: %s", async (_, c: any) => {
    const net = new FakeNet().on(PRICES, () => {
      if (c.network_error) throw new TypeError("network down");
      if (c.http_status) return new Response(c.body, { status: c.http_status,
        headers: c.retry_after ? { "Retry-After": c.retry_after } : {} });
      return Response.json(c.payload);
    });
    const run = liveCheck(deal(7) as any, { token: c.token ?? "tp-token", fetch: net.fetch, now: () => NOW });
    await expect(run).rejects.toThrow(CheckError);
    await expect(run).rejects.toThrow(c.expected);
    if (c.token === "") expect(net.calls).toEqual([]);          // no request without a token
  });
});

describe("live check request", () => {
  it("asks the provider exactly the snapshot's query, token in the header", async () => {
    const net = new FakeNet().on(PRICES, () => Response.json(pricesPayload(item(58))));
    const d = deal(7) as any;
    const result = await liveCheck(d, { token: "tp-secret", fetch: net.fetch, now: () => NOW });
    expect(result).toEqual({ valid: true, price_eur: 58, reason: "continua a 58 €", checked_at: "2026-10-14T09:30:00Z" });
    const [call] = net.calls;
    const url = new URL(call.url);
    expect(`${url.origin}${url.pathname}`).toBe(PRICES);
    expect(Object.fromEntries(url.searchParams)).toEqual({ origin: "LIS", destination: "LON", departure_at: "2026-11",
      one_way: "false", currency: "eur", sorting: "price", unique: "false", limit: "1000", direct: "true", market: "pt" });
    expect(call.headers.get("X-Access-Token")).toBe("tp-secret");
    expect(call.url).not.toContain("tp-secret");
  });

  // D39: the query the pipeline builds from the route's rules (shared cases `queries`) goes out
  // as is, `direct=true` included, so the Function prices the same nonstop fares as the recheck.
  it.each(named(CASES.queries.cases))("sends the shared query: %s", async (_, c: any) => {
    const net = new FakeNet().on(PRICES, () => Response.json(pricesPayload()));
    const d = deal(7);
    await liveCheck({ ...d, live_check: { ...d.live_check, query: c.expected, rules: c.rules } } as any,
      { token: "tp-secret", fetch: net.fetch, now: () => NOW });
    const [call] = net.calls;
    const wire = Object.fromEntries(Object.entries(c.expected).map(([k, v]) => [k, String(v)]));
    expect(Object.fromEntries(new URL(call.url).searchParams)).toEqual(wire);
  });

  it("keeps the technical detail off the message, on the error", async () => {
    const net = new FakeNet().on(PRICES, () => Response.json({ success: false, error: "bad token" }));
    const error = await liveCheck(deal(7) as any, { token: "t", fetch: net.fetch, now: () => NOW }).catch((e) => e);
    expect(error).toBeInstanceOf(CheckError);
    expect(error.message).toBe("Não foi possível verificar o preço agora: o Travelpayouts devolveu um erro.");
    expect(error.detail).toBe("API error: bad token");
  });
});
