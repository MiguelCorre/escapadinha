// pt-PT formats, the same as src/escapadinha/i18n_pt.py (examples from its docstrings and the
// design system). Prices carry a no-break space before "€" so "49 €" never wraps.
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { daysBetween, daysInMonth, lisbonDay, weekday } from "../src/lib/dates";
import {
  baggageText,
  dateRange,
  dayMonthYear,
  discount,
  discountParts,
  discountPercent,
  eur,
  eurParts,
  eurPlain,
  foundAt,
  foundBy,
  fromPlace,
  atPlace,
  atPlaces,
  capitalized,
  listJoin,
  ponteTitle,
  lisbonTimestamp,
  timeAgo,
  longDate,
  longDateYear,
  monthList,
  monthYear,
  nights,
  numericDate,
  numericDayMonth,
  shortDate,
  publishedText,
  survivalText,
} from "../src/lib/format";

const NBSP = " ";

describe("pt-PT formats", () => {
  it("prints euros with comma decimals and no cents when whole", () => {
    expect(eur(49)).toBe(`49${NBSP}€`);
    expect(eur(49.5)).toBe(`49,50${NBSP}€`);
    expect(eur(1299)).toBe(`1299${NBSP}€`);
  });

  it("prints short dates with the weekday", () => {
    expect(shortDate("2026-11-06")).toBe("sex, 6 nov");
    expect(shortDate("2026-12-09")).toBe("qua, 9 dez");
  });

  it("prints numeric dates", () => {
    expect(numericDate("2026-10-07")).toBe("07/10/2026");
  });

  it("prints date ranges in prose", () => {
    expect(dateRange("2026-11-06", "2026-11-09")).toBe("6 a 9 de novembro");
    expect(dateRange("2026-11-27", "2026-12-04")).toBe("27 de novembro a 4 de dezembro");
    expect(dateRange("2026-12-30", "2027-01-03")).toBe("30 de dezembro de 2026 a 3 de janeiro de 2027");
  });

  it("prints a day with its full weekday, and a month with its year", () => {
    expect(longDate("2026-11-30")).toBe("segunda-feira, 30 de novembro");
    expect(longDate("2027-02-13")).toBe("sábado, 13 de fevereiro");
    expect(longDateYear("2026-12-01")).toBe("terça-feira, 1 de dezembro de 2026");
    expect(monthYear("2026-10")).toBe("outubro de 2026");
  });

  it("prints a day with its year, and a list of months in prose", () => {
    expect(dayMonthYear("2026-10-14")).toBe("14 de outubro de 2026");
    expect(dayMonthYear("2027-01-05")).toBe("5 de janeiro de 2027");
    expect(monthList([4, 5, 9])).toBe("abril, maio e setembro");
    expect(monthList([12, 1])).toBe("dezembro e janeiro");
    expect(monthList([7])).toBe("julho");
  });

  it("says how long ago an instant was, never negative (D46)", () => {
    const now = new Date("2026-10-24T12:00:00Z");
    expect(timeAgo("2026-10-24T11:40:00Z", now)).toBe("há 20 min");
    expect(timeAgo("2026-10-24T10:55:00Z", now)).toBe("há 1 h 05");
    expect(timeAgo("2026-10-22T12:01:00Z", now)).toBe("há 47 h 59");
    expect(timeAgo("2026-10-22T12:00:00Z", now)).toBe("há 2 dias");
    expect(timeAgo("2026-10-21T10:00:00Z", now)).toBe("há 3 dias");
    expect(timeAgo("2026-10-24T11:00:00Z", now)).toBe("há 1 h");
    expect(timeAgo("2026-10-24T11:59:01Z", now)).toBe("há menos de 1 min");
    expect(timeAgo("2026-10-24T12:05:00Z", now)).toBe("há menos de 1 min");
  });

  it("shows instants in Lisbon time, summer and winter", () => {
    // 21:17 UTC in October (WEST, UTC+1) is 22:17 in Lisbon; in January Lisbon is on UTC.
    expect(lisbonTimestamp("2026-10-12T21:17:55Z")).toBe("12/10/2026 às 22:17");
    expect(lisbonTimestamp("2027-01-05T09:04Z")).toBe("05/01/2027 às 09:04");
    expect(lisbonTimestamp("2026-10-12T23:30:00Z")).toBe("13/10/2026 às 00:30");
  });

  it("names an origin with its article, and a ponte page after it", () => {
    expect(fromPlace("Porto", "o")).toBe("desde o Porto");
    expect(fromPlace("Madeira", "a")).toBe("desde a Madeira");
    expect(fromPlace("Lisboa", null)).toBe("desde Lisboa");
    expect(fromPlace("Faro")).toBe("desde Faro");
    expect(ponteTitle("Ponte de 1 de dezembro", { name: "Terceira", article: "a" }))
      .toBe("Ponte de 1 de dezembro desde a Terceira");
  });

  it("contracts a preposition with a place's article, the pt-PT way (D66)", () => {
    const madeira = { name: "Madeira", article: "a" }, porto = { name: "Porto", article: "o" };
    const maldivas = { name: "Maldivas", article: "as" }, lisboa = { name: "Lisboa", article: null };
    const acores = { name: "Açores", article: "os" };
    // feminine, masculine, plural, none
    expect(["de", "em", "para", "desde", "a partir de"].map((p) => atPlace(p as never, madeira)))
      .toEqual(["da Madeira", "na Madeira", "para a Madeira", "desde a Madeira", "a partir da Madeira"]);
    expect(["de", "em", "para", "desde", "a partir de"].map((p) => atPlace(p as never, porto)))
      .toEqual(["do Porto", "no Porto", "para o Porto", "desde o Porto", "a partir do Porto"]);
    expect([atPlace("de", maldivas), atPlace("em", maldivas), atPlace("para", maldivas)])
      .toEqual(["das Maldivas", "nas Maldivas", "para as Maldivas"]);
    expect([atPlace("de", acores), atPlace("em", acores)]).toEqual(["dos Açores", "nos Açores"]);
    expect(["de", "em", "para", "desde", "a partir de"].map((p) => atPlace(p as never, lisboa)))
      .toEqual(["de Lisboa", "em Lisboa", "para Lisboa", "desde Lisboa", "a partir de Lisboa"]);
    expect(atPlace("em", { name: "Paris" })).toBe("em Paris");
  });

  it("joins places with \"e\" before the last, each with its article (D66)", () => {
    const madeira = { name: "Madeira", article: "a" }, terceira = { name: "Terceira", article: "a" };
    const lisboa = { name: "Lisboa", article: null }, porto = { name: "Porto", article: "o" };
    expect(atPlaces("desde", [madeira, terceira])).toBe("desde a Madeira e a Terceira");
    expect(atPlaces("desde", [lisboa, porto, { name: "Faro" }])).toBe("desde Lisboa, o Porto e Faro");
    expect(atPlaces("de", [lisboa, porto])).toBe("de Lisboa e do Porto");
    expect(atPlaces("desde", [porto])).toBe("desde o Porto");
    expect(atPlaces("desde", [])).toBe("");
    expect(listJoin(["a", "b", "c"])).toBe("a, b e c");
    expect(capitalized("desde o Porto")).toBe("Desde o Porto");
  });

  it("counts nights", () => {
    expect(nights(1)).toBe("1 noite");
    expect(nights(3)).toBe("3 noites");
  });

  it("prints the baggage line only when known, never a guess (D43)", () => {
    expect(baggageText(true)).toBe("com mala de porão incluída");
    expect(baggageText(false)).toBe("sem mala de porão");
    expect(baggageText(false, true)).toBe("sem mala de porão, só uma mala pequena debaixo do banco");
    expect(baggageText(null, true)).toBeNull();
    expect(baggageText(null)).toBeNull();
    expect(baggageText(undefined)).toBeNull();
  });

  it("prints the review pages' survival line like the pipeline, a rate and a count (D56)", () => {
    expect(survivalText("Ryanair", "média", 83, 14, 342))
      .toBe("Destas promoções (Ryanair, confiança média), 83% desapareceram em 24 h (últimos 14 dias, 342)");
    expect(survivalText("Aviasales", null, 5, 7, 1200))
      .toBe(`Destas promoções (Aviasales), 5% desapareceram em 24 h (últimos 7 dias, 1${NBSP}200)`);
  });

  it("prints when a price was found: the Lisbon hour when known, else the day (D59)", () => {
    expect(foundAt("2026-11-01T13:05:00Z", "2026-11-01")).toBe("01/11/2026 às 13:05");   // WET
    expect(foundAt("2026-07-01T13:05:00Z", "2026-07-01")).toBe("01/07/2026 às 14:05");   // WEST
    // The 2026 autumn change (25 October, 02:00 WEST → 01:00 WET) at 00:30Z and 01:30Z.
    expect(foundAt("2026-10-25T00:30:00Z", "2026-10-25")).toBe("25/10/2026 às 01:30");
    expect(foundAt("2026-10-25T01:30:00Z", "2026-10-25")).toBe("25/10/2026 às 01:30");
    expect(foundAt(null, "2026-11-01")).toBe("01/11/2026");
    expect(foundAt(undefined, "2026-11-01")).toBe("01/11/2026");
    expect(foundAt(null, null)).toBeNull();
  });

  it("says who found a price: a traveller, or the airline's own update (D70)", () => {
    expect(foundBy(false, "Ryanair")).toBe("Encontrado por um viajante a");
    expect(foundBy(true, "Ryanair")).toBe("Preço publicado pela Ryanair a");
    expect(foundBy(true, null)).toBe("Preço publicado pela companhia aérea a");
  });

  it("prints the promotion pages' line on the approved promotions: a count, a rate and hours (#79)", () => {
    expect(publishedText(36, 28, 24))
      .toBe("Das últimas 36 promoções aprovadas, 28% ainda estavam ativas 24 horas depois.");
    expect(publishedText(1200, 0, 48))
      .toBe(`Das últimas 1${NBSP}200 promoções aprovadas, 0% ainda estavam ativas 48 horas depois.`);
  });

  it("prints a discount with a true minus sign", () => {
    expect(discount(0.4397)).toBe("−44%");
    expect(discount(0.322)).toBe("−32%");
    expect(discountPercent(44)).toBe("−44%");
  });

  it("gives prices and discounts in parts, so components never parse the text", () => {
    expect(eurParts(49.5)).toEqual({ amount: "49,50", currency: "€", text: `49,50${NBSP}€` });
    expect(eurParts(86)).toEqual({ amount: "86", currency: "€", text: eur(86) });
    expect(discountParts(0.4397)).toEqual({ sign: "−", value: "44%", text: "−44%" });
  });

  it("prints the recheck's plain-space price and day/month like the pipeline", () => {
    expect(eurPlain(49.5)).toBe("49,50 €");
    expect(numericDayMonth("2026-10-05")).toBe("05/10");
  });
});

describe("day arithmetic (dates.ts), shared by every module", () => {
  it("counts days and weekdays on ISO days, unaffected by the clock change", () => {
    expect(daysBetween("2026-10-31", "2026-11-03")).toBe(3);
    expect(daysBetween("2027-03-26", "2027-03-29")).toBe(3);
    expect(weekday("2026-11-30")).toBe(0);                  // Monday
    expect(weekday("2026-11-29")).toBe(6);                  // Sunday
    expect(daysInMonth(2028, 2)).toBe(29);
  });

  it("gives an instant's Lisbon calendar day", () => {
    expect(lisbonDay("2026-07-01T22:59:00Z")).toBe("2026-07-01");
    expect(lisbonDay("2026-07-01T23:30:00Z")).toBe("2026-07-02");   // summer: UTC+1
    expect(lisbonDay("2026-12-01T23:30:00Z")).toBe("2026-12-01");   // winter: UTC
  });
});

describe("pt-PT words live in format.ts only", () => {
  it("no other module or page spells out month or weekday names", () => {
    const words = /["'`](janeiro|fevereiro|dezembro|segunda(-feira)?|terça(-feira)?|domingo)["'`]/;
    const src = fileURLToPath(new URL("../src/", import.meta.url));
    const files = readdirSync(src, { recursive: true, encoding: "utf8" })
      .filter((f) => /\.(ts|astro)$/.test(f) && !f.endsWith("format.ts"));
    expect(files.length).toBeGreaterThan(10);
    for (const file of files) {
      const code = readFileSync(join(src, file), "utf8").replace(/\/\/.*$/gm, "");   // not comments
      expect(code, file).not.toMatch(words);
    }
  });
});
