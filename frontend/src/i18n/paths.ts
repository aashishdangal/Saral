import { hasLang, type Lang } from "./dictionary";

/** Split "/en/service/passport" into { lang: "en", rest: "/service/passport" }. */
export function stripLang(pathname: string): { lang: Lang | null; rest: string } {
  const match = /^\/([^/]+)(\/.*)?$/.exec(pathname);
  if (match && hasLang(match[1])) return { lang: match[1], rest: match[2] ?? "" };
  return { lang: null, rest: pathname === "/" ? "" : pathname };
}

/** The same page in another language: "/ne/service/passport" -> "/en/service/passport". */
export function switchLangPath(pathname: string, target: Lang): string {
  return `/${target}${stripLang(pathname).rest}`;
}

/** A link to a path inside the given language: localizedPath("ne", "/report") -> "/ne/report". */
export function localizedPath(lang: Lang, path = ""): string {
  return `/${lang}${path === "/" ? "" : path}`;
}
