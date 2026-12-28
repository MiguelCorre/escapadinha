// Limits for one item under the seat, on flights operated by the named carrier.
// Recheck the linked sources with the article. The overhead locker is a different product.
// `kg: null`: no weight limit confirmed on the carrier's own page, and the page says so.
/** The oldest day one of the three pages was read: Ryanair and easyJet refuse automated reads. */
export const LIMITS_READ = "2026-10-14";
export const personalItems = [
  { code: "FR", name: "Ryanair", cm: [40, 30, 20], kg: null,
    source: "https://help.ryanair.com/hc/pt/articles/12888036565521-Pol%C3%ADtica-de-bagagem-da-Ryanair" },
  { code: "U2", name: "easyJet", cm: [45, 36, 20], kg: null,
    source: "https://www.easyjet.com/pt/ajuda/bagagem/malas-de-cabine" },
  { code: "TP", name: "TAP", cm: [40, 30, 15], kg: 2,
    source: "https://www.flytap.com/pt-pt/informacoes/bagagem/bagagem-mao" },
] as const;

export const fields = ["height", "width", "depth", "weight"] as const;
type Field = typeof fields[number];
type Bag = { sides: number[]; weight: number | null };
type Limit = { cm: readonly number[]; kg: number | null };
type Parsed = { bag: Bag } | { error: Field };

// All arithmetic uses hundredths of the displayed unit. Never round a protruding
// wheel or an extra gram down to fit. A blank weight is explicitly unknown.
export function readBag(input: Record<Field, string>): Parsed {
  const values: number[] = [];
  for (const field of fields) {
    const raw = input[field].trim();
    if (field === "weight" && !raw) break;
    if (!/^\d{1,3}([.,]\d{1,2})?$/.test(raw)) return { error: field };
    const [whole, fraction = ""] = raw.split(/[.,]/);
    const value = Number(whole) * 100 + Number(fraction.padEnd(2, "0"));
    if (!value) return { error: field };
    values.push(value);
  }
  return { bag: { sides: values.slice(0, 3).sort((a, b) => b - a), weight: values[3] ?? null } };
}

/** Compare corresponding sides after rotating a closed bag, without squeezing it.
 * A smaller volume or a shorter side cannot compensate for a longer one. */
export function bagFit(bag: Bag, limit: Limit) {
  const excess = limit.cm.map((cm, i) => Math.max(0, bag.sides[i] - cm * 100));
  const weight = bag.weight != null && limit.kg != null ? Math.max(0, bag.weight - limit.kg * 100) : null;
  return { excess, weight, over: excess.some(Boolean) || !!weight };
}
