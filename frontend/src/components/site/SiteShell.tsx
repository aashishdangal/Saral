import Link from "next/link";
import type { ReactNode } from "react";
import type { Dictionary } from "@/i18n/dictionary";
import { Mark } from "./Mark";
import { ThemeToggle } from "./ThemeToggle";

type ShellProps = { t: Dictionary; children: ReactNode };

/**
 * The frame every page sits in: the "not a government website" strip, a rounded panel with the
 * dhaka band, the header with the logo mark, and the footer disclaimer.
 * Rendered on the server; only the theme toggle is a client component.
 */
export function SiteShell({ t, children }: ShellProps) {
  return (
    <>
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:rounded-full focus:bg-primary focus:px-4 focus:py-2 focus:text-on-primary"
      >
        {t.skipToContent}
      </a>
      <p className="px-4 py-2 text-center text-[13px] text-muted">{t.strip}</p>
      <div className="mx-6 mb-6 flex flex-1 flex-col overflow-hidden rounded-[28px] bg-panel">
        <div className="dhaka-band" aria-hidden="true" />
        <header className="flex flex-wrap items-center justify-between gap-3 px-10 py-[18px]">
          <Link href="/" aria-label={t.siteName} className="flex items-center gap-2.5 text-ink no-underline">
            <Mark label={t.markLabel} size={40} />
            <span className="text-[26px] leading-none">
              <span className="font-display">सरल</span>
              <span className="font-light tracking-[-0.02em]"> AI</span>
            </span>
          </Link>
          <nav className="flex flex-wrap items-center gap-2.5">
            <ThemeToggle label={t.themeToggle} />
          </nav>
        </header>
        <main id="main" className="flex-1">
          {children}
        </main>
        <footer className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 border-t border-line px-10 py-6">
          <p className="m-0 flex-[1_1_520px] text-sm leading-[1.7] text-muted-2">{t.disclaimer}</p>
        </footer>
      </div>
    </>
  );
}
