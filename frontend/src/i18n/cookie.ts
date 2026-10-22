import type { Lang } from "./dictionary";
import { LANG_COOKIE } from "./negotiate";

const ONE_YEAR = 60 * 60 * 24 * 365;

/** Remember the visitor's explicit language choice. Browser only; called when a language link is clicked. */
export function saveLang(lang: Lang): void {
  const secure = window.location.protocol === "https:" ? "; Secure" : "";
  document.cookie = `${LANG_COOKIE}=${lang}; Path=/; Max-Age=${ONE_YEAR}; SameSite=Lax${secure}`;
}
