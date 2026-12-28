// Official Portuguese route pages checked on 2026-12-27. These are navigation
// links, never observed prices, evidence that the route operates or tracking URLs.
// Keep the two directions separate: a valid URL in one direction guarantees nothing
// about its reverse. No URL is interpolated from the visitor's input.
const tap: Readonly<Record<string, string>> = {
  "FAO-FNC": "faro-para-funchal",
  "FAO-LIS": "faro-para-lisboa",
  "FAO-OPO": "faro-para-porto",
  "FNC-FAO": "funchal-para-faro",
  "FNC-LIS": "funchal-para-lisboa",
  "FNC-OPO": "funchal-para-porto",
  "LIS-FAO": "lisboa-para-faro",
  "LIS-FNC": "lisboa-para-funchal",
  "LIS-OPO": "lisboa-para-porto",
  "LIS-PDL": "lisboa-para-ponta-delgada",
  "LIS-PXO": "lisboa-para-porto-santo",
  "LIS-TER": "lisboa-para-terceira",
  "OPO-FAO": "porto-para-faro",
  "OPO-FNC": "porto-para-funchal",
  "OPO-LIS": "porto-para-lisboa",
  "OPO-PDL": "porto-para-ponta-delgada",
  "OPO-PXO": "porto-para-porto-santo",
  "OPO-TER": "porto-para-terceira",
  "PDL-LIS": "ponta-delgada-para-lisboa",
  "PDL-OPO": "ponta-delgada-para-porto",
  "TER-LIS": "terceira-para-lisboa",
  "TER-OPO": "terceira-para-porto",
};
const azores: Readonly<Record<string, string>> = {
  "FAO-PDL": "faro-para-ponta-delgada",
  "FNC-PDL": "funchal-para-ponta-delgada",
  "FNC-TER": "funchal-para-terceira",
  "LIS-HOR": "lisboa-para-horta",
  "LIS-PDL": "lisboa-para-ponta-delgada",
  "LIS-PIX": "lisboa-para-ilha-do-pico",
  "LIS-SMA": "lisboa-para-ilha-de-santa-maria",
  "LIS-TER": "lisboa-para-terceira",
  "OPO-PDL": "porto-para-ponta-delgada",
  "OPO-TER": "porto-para-terceira",
  "PDL-CVU": "ponta-delgada-para-corvo",
  "PDL-FAO": "ponta-delgada-para-faro",
  "PDL-FLW": "ponta-delgada-para-ilha-das-flores",
  "PDL-FNC": "ponta-delgada-para-funchal",
  "PDL-GRW": "ponta-delgada-para-graciosa",
  "PDL-HOR": "ponta-delgada-para-horta",
  "PDL-LIS": "ponta-delgada-para-lisboa",
  "PDL-OPO": "ponta-delgada-para-porto",
  "PDL-PIX": "ponta-delgada-para-ilha-do-pico",
  "PDL-SJZ": "ponta-delgada-para-ilha-de-sao-jorge",
  "PDL-SMA": "ponta-delgada-para-ilha-de-santa-maria",
  "PDL-TER": "ponta-delgada-para-terceira",
  "TER-FLW": "terceira-para-ilha-das-flores",
  "TER-GRW": "terceira-para-graciosa",
  "TER-HOR": "terceira-para-horta",
  "TER-LIS": "terceira-para-lisboa",
  "TER-OPO": "terceira-para-porto",
  "TER-PDL": "terceira-para-ponta-delgada",
  "TER-PIX": "terceira-para-ilha-do-pico",
  "TER-SJZ": "terceira-para-ilha-de-sao-jorge",
};

export interface CarrierSearch { name: string; href: string; }

export function carrierSearch(key: string): CarrierSearch[] {
  const links: CarrierSearch[] = [];
  if (Object.hasOwn(azores, key)) {
    links.push({ name: "Azores Airlines", href: `https://flights.azoresairlines.pt/pt/voos-de-${azores[key]}` });
  }
  if (Object.hasOwn(tap, key)) {
    links.push({ name: "TAP Air Portugal", href: `https://www.flytap.com/pt_pt/voos-de-${tap[key]}` });
  }
  if (key === "FNC-PXO") {
    links.push({ name: "Binter", href: "https://www.bintercanarias.com/pt/voos-baratos/fnc/pxo" });
  }
  return links;
}
