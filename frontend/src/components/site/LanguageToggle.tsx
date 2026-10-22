"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { saveLang } from "@/i18n/cookie";
import { LANGS, type Lang } from "@/i18n/dictionary";
import { switchLangPath } from "@/i18n/paths";

const NAMES: Record<Lang, string> = { ne: "नेपाली", en: "English" };

type LanguageToggleProps = { lang: Lang; label: string };

/** Two links to the same page in each language. Clicking one saves the choice for the next visit. */
export function LanguageToggle({ lang, label }: LanguageToggleProps) {
  const pathname = usePathname();
  return (
    <div role="group" aria-label={label} className="flex rounded-full border border-line p-[3px]">
      {LANGS.map((l) => {
        const active = l === lang;
        return (
          <Link
            key={l}
            href={switchLangPath(pathname, l)}
            lang={l}
            hrefLang={l}
            onClick={() => saveLang(l)}
            aria-current={active ? "true" : undefined}
            className={
              "flex min-h-[38px] items-center rounded-full px-3 text-[15px] no-underline " +
              (active ? "bg-ink font-bold text-panel" : "text-muted")
            }
          >
            {NAMES[l]}
          </Link>
        );
      })}
    </div>
  );
}
