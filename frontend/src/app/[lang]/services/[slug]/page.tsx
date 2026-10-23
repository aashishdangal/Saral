import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { ServicePage } from "@/components/service/ServicePage";
import { getService, isVerified, serviceSlugs } from "@/content/services";
import { dictionary, hasLang, LANGS } from "@/i18n/dictionary";

export function generateStaticParams() {
  return LANGS.flatMap((lang) => serviceSlugs().map((slug) => ({ lang, slug })));
}

export async function generateMetadata({ params }: PageProps<"/[lang]/services/[slug]">): Promise<Metadata> {
  const { lang, slug } = await params;
  const service = getService(slug);
  if (!hasLang(lang) || !service) return {};
  return {
    title: `${service[lang].title} · ${dictionary[lang].siteName}`,
    // A draft must not be found through a search engine.
    robots: isVerified(service) ? undefined : { index: false },
    alternates: {
      canonical: `/${lang}/services/${slug}`,
      languages: { ne: `/ne/services/${slug}`, en: `/en/services/${slug}` },
    },
  };
}

export default async function ServiceRoute({ params }: PageProps<"/[lang]/services/[slug]">) {
  const { lang, slug } = await params;
  const service = getService(slug);
  if (!hasLang(lang) || !service) notFound();
  return <ServicePage lang={lang} t={dictionary[lang].service} service={service} reportLabel={dictionary[lang].report.link} />;
}
