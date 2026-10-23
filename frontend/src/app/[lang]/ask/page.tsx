import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Suspense } from "react";
import { AskView } from "@/components/ask/AskView";
import { dictionary, hasLang } from "@/i18n/dictionary";

export async function generateMetadata({ params }: PageProps<"/[lang]/ask">): Promise<Metadata> {
  const { lang } = await params;
  if (!hasLang(lang)) return {};
  return {
    title: `${dictionary[lang].ask.pageTitle} · ${dictionary[lang].siteName}`,
    // A question page is personal and never worth indexing.
    robots: { index: false },
    alternates: { canonical: `/${lang}/ask`, languages: { ne: "/ne/ask", en: "/en/ask" } },
  };
}

export default async function AskPage({ params }: PageProps<"/[lang]/ask">) {
  const { lang } = await params;
  if (!hasLang(lang)) notFound();
  return (
    // useSearchParams reads the question in the browser; Suspense lets the rest of the page be prerendered.
    <Suspense fallback={null}>
      <AskView lang={lang} t={dictionary[lang].ask} reportLabel={dictionary[lang].report.link} />
    </Suspense>
  );
}
