import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { HowItWorks } from "@/components/home/HowItWorks";
import { LotusDivider } from "@/components/home/LotusDivider";
import { PhotoSearch } from "@/components/home/PhotoSearch";
import { PromiseSection } from "@/components/home/PromiseSection";
import { Ridge } from "@/components/home/Ridge";
import { WontDo } from "@/components/home/WontDo";
import { Wordmark } from "@/components/home/Wordmark";
import { dictionary, hasLang } from "@/i18n/dictionary";

export async function generateMetadata({ params }: PageProps<"/[lang]">): Promise<Metadata> {
  const { lang } = await params;
  return {
    alternates: { canonical: `/${lang}`, languages: { ne: "/ne", en: "/en" } },
  };
}

export default async function Home({ params }: PageProps<"/[lang]">) {
  const { lang } = await params;
  if (!hasLang(lang)) notFound();
  const t = dictionary[lang];
  return (
    <>
      <section className="mx-auto flex max-w-[980px] flex-col items-center gap-4 px-6 pb-2 pt-10 text-center">
        <Ridge />
        <h1 className="m-0 font-display text-[clamp(56px,9vw,120px)] font-normal leading-[1.1] tracking-[-0.03em]">
          {t.greeting}
        </h1>
        <p className="m-0 text-[22px] font-light text-muted-2">{t.home.sub}</p>
      </section>
      <PhotoSearch lang={lang} t={t.home} />
      <LotusDivider />
      <PromiseSection t={t.home} />
      <HowItWorks lang={lang} t={t.home} />
      <WontDo t={t.home} />
      <Wordmark />
    </>
  );
}
