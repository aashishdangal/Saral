import type { Metadata } from "next";
import { ThemeProvider } from "next-themes";
import "@fontsource/tiro-devanagari-hindi/devanagari-400.css";
import "@fontsource/tiro-devanagari-hindi/latin-400.css";
import "@fontsource/mukta/devanagari-200.css";
import "@fontsource/mukta/devanagari-300.css";
import "@fontsource/mukta/devanagari-400.css";
import "@fontsource/mukta/devanagari-700.css";
import "@fontsource/mukta/latin-200.css";
import "@fontsource/mukta/latin-300.css";
import "@fontsource/mukta/latin-400.css";
import "@fontsource/mukta/latin-700.css";
import "./globals.css";
import { SiteShell } from "@/components/site/SiteShell";
import { DEFAULT_LANG, dictionary } from "@/i18n/dictionary";

// 019b makes this follow the visitor's language choice; until then the site is Nepali.
const t = dictionary[DEFAULT_LANG];

export const metadata: Metadata = {
  title: t.pageTitle,
  description: t.pageDescription,
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang={DEFAULT_LANG} suppressHydrationWarning>
      <body className="flex min-h-screen flex-col">
        <ThemeProvider
          attribute="data-theme"
          defaultTheme="system"
          enableSystem
          themes={["light", "dark"]}
          disableTransitionOnChange
        >
          <SiteShell t={t}>{children}</SiteShell>
        </ThemeProvider>
      </body>
    </html>
  );
}
