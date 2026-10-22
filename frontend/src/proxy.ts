import { NextResponse, type NextRequest } from "next/server";
import { LANG_COOKIE, pickLang } from "@/i18n/negotiate";
import { stripLang } from "@/i18n/paths";

/**
 * Every page lives under /ne or /en. A request without a language is redirected to the visitor's
 * saved choice, else their browser language, else Nepali.
 *
 * This only READS the saved choice; it never writes it. The language links on a page are
 * prefetched in the background, and a prefetch of /ne would otherwise overwrite the cookie of
 * someone reading /en. The choice is saved by LanguageToggle when a link is actually clicked.
 */
export function proxy(request: NextRequest) {
  const { pathname } = request.nextUrl;
  if (stripLang(pathname).lang) return NextResponse.next();

  const chosen = pickLang({
    cookie: request.cookies.get(LANG_COOKIE)?.value,
    acceptLanguage: request.headers.get("accept-language"),
  });
  const target = request.nextUrl.clone();
  target.pathname = `/${chosen}${pathname === "/" ? "" : pathname}`;
  const response = NextResponse.redirect(target);
  response.headers.set("Vary", "Accept-Language, Cookie");
  return response;
}

export const config = {
  // Skip Next's own files, and anything with a file extension (favicon, images, fonts).
  matcher: ["/((?!_next|.*\\..*).*)"],
};
