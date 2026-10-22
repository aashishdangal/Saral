/**
 * Every user-visible string lives here, in both languages.
 * Nepali is the default. A test fails if a key exists in one language and not the other.
 * The language is part of the URL (/ne/..., /en/...); see proxy.ts and negotiate.ts.
 */
const ne = {
  siteName: "सरल AI",
  greeting: "नमस्ते, नेपाल",
  pageTitle: "सरल AI — सरकारी सेवाबारे सजिलो उत्तर",
  pageDescription:
    "सरकारी सेवाबारे सोध्नुहोस्। उत्तर आधिकारिक सरकारी स्रोतबाट मात्र आउँछ, र हरेक उत्तरसँग स्रोत देखाइन्छ।",
  strip: "सरल सरकारी वेबसाइट होइन · उत्तर आधिकारिक सरकारी स्रोतबाट मात्र",
  skipToContent: "मुख्य सामग्रीमा जानुहोस्",
  themeToggle: "थिम परिवर्तन गर्नुहोस्",
  languageLabel: "भाषा",
  disclaimer:
    "सरल सरकारी निकाय होइन। यहाँको जानकारी सरकारी वेबसाइटबाट संकलन गरिएको हो र पुरानो हुन सक्छ — काम गर्नुअघि सम्बन्धित कार्यालयमा पुष्टि गर्नुहोस्।",
  markLabel: "सरल AI को डाँफे चिह्न",
};

/** Every language must provide every key: leaving one out is a compile error. */
export type Dictionary = { [K in keyof typeof ne]: string };

const en: Dictionary = {
  siteName: "Saral AI",
  greeting: "Namaste, Nepal",
  pageTitle: "Saral AI — plain answers about government services",
  pageDescription:
    "Ask about government services. Answers come only from official government sources, and every answer shows its source.",
  strip: "Saral is not a government website · Answers come only from official government sources",
  skipToContent: "Skip to main content",
  themeToggle: "Switch theme",
  languageLabel: "Language",
  disclaimer:
    "Saral is not a government body. Information is collected from government websites and may be out of date — confirm with the relevant office before you act.",
  markLabel: "Saral AI danphe mark",
};

export type Lang = "ne" | "en";
export const dictionary: Record<Lang, Dictionary> = { ne, en };

export const DEFAULT_LANG: Lang = "ne";
export const LANGS: readonly Lang[] = ["ne", "en"];

export function hasLang(value: unknown): value is Lang {
  return typeof value === "string" && (LANGS as readonly string[]).includes(value);
}
