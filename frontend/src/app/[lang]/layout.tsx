import type { Metadata } from "next";
import { notFound } from "next/navigation";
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
import "../globals.css";
import { SiteShell } from "@/components/site/SiteShell";
import { dictionary, hasLang, LANGS } from "@/i18n/dictionary";

export function generateStaticParams() {
  return LANGS.map((lang) => ({ lang }));
}

export async function generateMetadata({ params }: LayoutProps<"/[lang]">): Promise<Metadata> {
  const { lang } = await params;
  if (!hasLang(lang)) return {};
  const t = dictionary[lang];
  return { title: t.pageTitle, description: t.pageDescription };
}

export default async function RootLayout({ children, params }: LayoutProps<"/[lang]">) {
  const { lang } = await params;
  if (!hasLang(lang)) notFound();
  return (
    <html lang={lang} suppressHydrationWarning>
      <body className="flex min-h-screen flex-col">
        <ThemeProvider
          attribute="data-theme"
          defaultTheme="system"
          enableSystem
          themes={["light", "dark"]}
          disableTransitionOnChange
        >
          <SiteShell lang={lang} t={dictionary[lang]}>
            {children}
          </SiteShell>
        </ThemeProvider>
      </body>
    </html>
  );
}
