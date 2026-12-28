// The same illustration goes on the article, in its list and in the share card.
export const ILLUSTRATED_TIPS = new Set([
  "aeroportos-secundarios", "bagagem-de-mao", "check-in-online",
  "direitos-dos-passageiros", "documentos-para-viajar", "esim-ou-roaming",
  "seguro-de-viagem", "transportes-aeroportos", "voos-baratos",
]);

/** URL of the static, price-free social image for one published article. */
export function articleImage(path: string): string {
  if (!/^\/(dicas|roteiros)\/[a-z0-9-]+\/$/.test(path)) throw new Error(`Invalid article path: ${path}`);
  return `/img/artigos${path.slice(0, -1)}.jpg`;
}
