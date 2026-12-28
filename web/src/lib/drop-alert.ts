/** Persist both observations so an old share opens the comparison it named. */
export function dropPath(path: string, current: number, previous: number) {
  return `${path}?descida=${current}&anterior=${previous}#descida`;
}

/** A route may be reused by tomorrow's fare. Only the exact pair of observations
 * in the Atom link identifies the comparison the reader asked for. */
export function changedAlert(query: URLSearchParams, current?: string, previous?: string): boolean {
  if (!query.has("descida") && !query.has("anterior")) return false;
  return !current || !previous
    || query.getAll("descida").length !== 1 || query.getAll("anterior").length !== 1
    || query.get("descida") !== current || query.get("anterior") !== previous;
}
