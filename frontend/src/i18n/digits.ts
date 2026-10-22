import type { Lang } from "./dictionary";

const DEVANAGARI = ["०", "१", "२", "३", "४", "५", "६", "७", "८", "९"];

/** 12 -> "१२" in Nepali, "12" in English; "2026-03-01" -> "२०२६-०३-०१". The numerals follow the language of the page. */
export function digits(n: number | string, lang: Lang): string {
  const text = String(n);
  return lang === "ne" ? [...text].map((c) => DEVANAGARI[Number(c)] ?? c).join("") : text;
}
