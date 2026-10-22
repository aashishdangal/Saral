import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { dictionary, hasLang } from "@/i18n/dictionary";

export async function generateMetadata({ params }: PageProps<"/[lang]">): Promise<Metadata> {
  const { lang } = await params;
  return {
    alternates: { canonical: `/${lang}`, languages: { ne: "/ne", en: "/en" } },
  };
}

// Placeholder until the real Home page (019c).
export default async function Home({ params }: PageProps<"/[lang]">) {
  const { lang } = await params;
  if (!hasLang(lang)) notFound();
  const t = dictionary[lang];
  return (
    <section className="mx-auto max-w-[980px] px-6 py-16 text-center">
      <h1 className="m-0 font-display text-[clamp(56px,9vw,120px)] font-normal leading-[1.1] tracking-[-0.03em]">
        {t.greeting}
      </h1>
    </section>
  );
}
