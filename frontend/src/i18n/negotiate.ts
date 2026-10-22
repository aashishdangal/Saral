import { DEFAULT_LANG, hasLang, type Lang } from "./dictionary";

/** Remembers the visitor's language between visits. A functional cookie: it holds only "ne" or "en". */
export const LANG_COOKIE = "saral-lang";

/**
 * Pick a language from an Accept-Language header such as "en-US,en;q=0.9,ne;q=0.8".
 * Returns the best supported language, or null when none of them is supported.
 */
export function parseAcceptLanguage(header: string | null | undefined): Lang | null {
  if (!header) return null;
  const ranked = header
    .split(",")
    .map((part) => {
      const [tag, ...params] = part.trim().split(";");
      const q = params.map((p) => p.trim()).find((p) => p.startsWith("q="));
      const weight = q ? Number(q.slice(2)) : 1;
      return { base: tag.trim().toLowerCase().split("-")[0], weight: Number.isFinite(weight) ? weight : 0 };
    })
    .filter((entry) => entry.weight > 0)
    .sort((a, b) => b.weight - a.weight);
  for (const { base } of ranked) if (hasLang(base)) return base;
  return null;
}

/** The saved choice wins, then the browser's preference, then the default (Nepali). */
export function pickLang(input: { cookie?: string | null; acceptLanguage?: string | null }): Lang {
  if (hasLang(input.cookie)) return input.cookie;
  return parseAcceptLanguage(input.acceptLanguage) ?? DEFAULT_LANG;
}
