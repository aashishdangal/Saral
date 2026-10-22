import passport from "../../content/services/passport.json";
import type { Lang } from "@/i18n/dictionary";

/** The words of a service page in one language. */
export type ServiceText = {
  title: string;
  office: string;
  needs: string[];
  steps: string[];
  fees: { label: string; amount: string }[];
  where: string;
};

export type Service = {
  slug: string;
  /** "YYYY-MM-DD" the day a person checked this page against the sources, or null for a draft. */
  verifiedOn: string | null;
  /** The official pages the facts came from. */
  sources: { url: string; collected: string; ne: string; en: string }[];
  ne: ServiceText;
  en: ServiceText;
};

/** Gaps in a draft are written as this marker. A verified page may not contain it. */
export const TODO_MARKER = "TODO_VERIFY";

// Add each new service file here and to the list below. Hand-written, one file per service.
const services: Service[] = [passport as Service];

export const serviceSlugs = (): string[] => services.map((s) => s.slug);

export function getService(slug: string): Service | undefined {
  return services.find((s) => s.slug === slug);
}

export const isVerified = (s: Service): boolean => s.verifiedOn !== null;

export const textOf = (s: Service, lang: Lang): ServiceText => s[lang];
