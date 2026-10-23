import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Suspense } from "react";
import { ReportEntry } from "@/components/report/ReportEntry";
import { dictionary, hasLang } from "@/i18n/dictionary";

export async function generateMetadata({ params }: PageProps<"/[lang]/report">): Promise<Metadata> {
  const { lang } = await params;
  if (!hasLang(lang)) return {};
  return {
    title: `${dictionary[lang].report.pageTitle} · ${dictionary[lang].siteName}`,
    robots: { index: false },
    alternates: { canonical: `/${lang}/report`, languages: { ne: "/ne/report", en: "/en/report" } },
  };
}

export default async function ReportPage({ params }: PageProps<"/[lang]/report">) {
  const { lang } = await params;
  if (!hasLang(lang)) notFound();
  const t = dictionary[lang].report;
  return (
    <div className="mx-auto w-full max-w-[1120px] px-6 pb-10 pt-8">
      <h1 className="m-0 mb-3 font-display text-[clamp(32px,4.5vw,48px)] font-normal leading-[1.2] tracking-[-0.02em]">
        {t.title}
      </h1>
      <p className="m-0 mb-6 max-w-[720px] text-lg leading-[1.7] text-muted-2">{t.lede}</p>
      {/* The "what are you reporting" details come from the link's query string, known only in the browser. */}
      <Suspense fallback={null}>
        <ReportEntry lang={lang} t={t} />
      </Suspense>
    </div>
  );
}
