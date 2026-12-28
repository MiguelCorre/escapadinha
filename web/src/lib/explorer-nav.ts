import { count } from "./format";
import type { IslandConfig, OriginFile } from "./explorer-data";

export class ChangedBuild extends Error {}

/** Reuse a successful response within this page, never across generations.
 * Forget a failed request even if the visitor has already changed airports. */
export function originLoader(generatedAt: string, request = fetch) {
  const cache = new Map<string, Promise<OriginFile>>();
  return ({ iata, file }: Pick<IslandConfig["origins"][number], "iata" | "file">) => {
    if (!cache.has(iata)) {
      cache.set(iata, request(file, { cache: "no-cache" }).then(async (response) => {
        if (!response.ok) throw new Error(String(response.status));
        const data = await response.json() as OriginFile;
        if (data.generated_at !== generatedAt) throw new ChangedBuild();
        if (data.origin !== iata || data.places?.origin !== iata
          || !Array.isArray(data.rows) || !Array.isArray(data.calendar)) throw new Error("origin");
        return data;
      }).catch((error) => {
        cache.delete(iata);
        throw error;
      }));
    }
    return cache.get(iata)!;
  };
}

export function jumpLabel(total: number): string {
  return total ? "Ver " + count(total, "destino", "destinos") : "Ver alternativas";
}

/** Unrecognised tracking fields are fine. A duplicate known parameter, even
 * with a blank first value, must not silently restore a different departure. */
export function requestedFields(keys: Iterable<string>, query: URLSearchParams): Set<string> {
  const requested = new Set<string>();
  for (const key of keys) {
    const values = query.getAll(key);
    if (values.length > 1 || values[0]) requested.add(key);
  }
  return requested;
}
