// The site's one ornament (D79): the wave pavement of Portuguese squares ("mar largo"), drawn as
// bands that swell and thin like the stone ones, each thinner than the one above, so one colour
// runs out into the other. Pure geometry, no colour here: Calcada.astro paints it with the
// tokens. One tile repeats sideways, so the drawing costs a few hundred bytes.

export interface WaveOptions {
  /** Thickness of each band in px, top to bottom. */
  bands: number[];
  /** Distance between the tops of two bands, in px. */
  step: number;
  /** Height of a crest above the middle line, in px. */
  amplitude: number;
  /** Length of one wave, in px: the tile's width. */
  period: number;
  /** How much a band swells and thins along the wave, as a share of its thickness (0 to 1). */
  swell: number;
}

export interface Waves {
  width: number;
  height: number;
  /** One closed path per band, top to bottom. */
  paths: string[];
}

const DEFAULTS: WaveOptions = { bands: [13, 11, 8.5, 6.5, 4.5, 3, 1.5], step: 16, amplitude: 8, period: 136, swell: 0.62 };
/** Half waves per path: three waves, the tile and one more on each side. */
const HALVES = 6;
const n = (value: number) => Number(value.toFixed(1));

/** Half waves from the current point, first towards `sign` (1 = down): each a cubic with level
 * tangents at both ends, the usual fit of half a cosine. `length` < 0 goes backwards. */
function halfWaves(length: number, amplitude: number, sign: number): string {
  let out = "";
  for (let i = 0; i < HALVES; i++) {
    const dy = 2 * amplitude * (i % 2 === 0 ? sign : -sign);
    out += `c${n(length * 0.3642)} 0 ${n(length * 0.6358)} ${n(dy)} ${n(length)} ${n(dy)}`;
  }
  return out;
}

export function waves(options: Partial<WaveOptions> = {}): Waves {
  const { bands, step, amplitude, period, swell } = { ...DEFAULTS, ...options };
  const half = period / 2;
  const paths = bands.map((thickness, i) => {
    // The lower edge is the upper one shifted sideways: that is what makes a band swell.
    const lag = (Math.asin(Math.min(1, (swell * thickness) / (2 * amplitude))) / Math.PI) * period;
    const y = i * step;
    const right = -period + HALVES * half;
    // The first band's upper edge is the straight edge of the area above.
    const top = i === 0 ? `M${-period} 0H${right}V${n(y)}` : `M${-period} ${n(y)}${halfWaves(half, amplitude, 1)}`;
    return `${top}L${n(right + lag)} ${n(y + thickness)}${halfWaves(-half, amplitude, 1)}z`;
  });
  return { width: period, height: Math.ceil((bands.length - 1) * step + 2 * amplitude + bands[bands.length - 1]) + 2, paths };
}
