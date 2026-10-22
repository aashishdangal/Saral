/**
 * Every user-visible string lives here, in both languages.
 * Nepali is the default. The language is part of the URL (/ne/..., /en/...); see proxy.ts and negotiate.ts.
 *
 * `en` is typed against the shape of `ne`: a missing key, or a key of the wrong kind, is a compile
 * error. A test also checks that lists have the same length in both languages.
 */
const ne = {
  siteName: "सरल AI",
  greeting: "नमस्ते, नेपाल",
  pageTitle: "सरल AI — सरकारी सेवाबारे सजिलो उत्तर",
  pageDescription:
    "सरकारी सेवाबारे सोध्नुहोस्। उत्तर आधिकारिक सरकारी स्रोतबाट मात्र आउँछ, र हरेक उत्तरसँग स्रोत देखाइन्छ।",
  strip: "सरल सरकारी वेबसाइट होइन · उत्तर आधिकारिक सरकारी स्रोतबाट मात्र",
  stripLabel: "सूचना",
  homeLink: "सरल AI — गृहपृष्ठ",
  skipToContent: "मुख्य सामग्रीमा जानुहोस्",
  themeToggle: "थिम परिवर्तन गर्नुहोस्",
  languageLabel: "भाषा",
  disclaimer:
    "सरल सरकारी निकाय होइन। यहाँको जानकारी सरकारी वेबसाइटबाट संकलन गरिएको हो र पुरानो हुन सक्छ — काम गर्नुअघि सम्बन्धित कार्यालयमा पुष्टि गर्नुहोस्।",
  markLabel: "सरल AI को डाँफे चिह्न",

  home: {
    sub: "सरकारसँग जे काम परे पनि, यहींबाट सुरु गर्नुहोस्।",
    askLabel: "तपाईंको प्रश्न",
    ask: "सोध्नुहोस्",
    tryWord: "सोधेर हेर्नुहोस्: ",
    galleryLabel: "तस्बिरहरू",
    prevPhoto: "अघिल्लो तस्बिर",
    nextPhoto: "अर्को तस्बिर",
    photos: [
      {
        caption: "फोटो १ · वडा कार्यालयको काउन्टर",
        questions: [
          "राष्ट्रिय परिचयपत्र कहाँ दर्ता गर्ने?",
          "सामाजिक सुरक्षा कोषमा कसरी दर्ता हुने?",
          "वडा कार्यालयमा के के सेवा पाइन्छ?",
        ],
      },
      {
        caption: "फोटो २ · राहदानी आवेदन",
        questions: [
          "राहदानी कसरी बनाउने?",
          "राहदानी नवीकरणमा के के कागजात चाहिन्छ?",
          "राहदानी बन्न कति समय लाग्छ?",
        ],
      },
      {
        caption: "फोटो ३ · नेपाली सहरको सडक",
        questions: [
          "चालक अनुमतिपत्र नवीकरण कसरी गर्ने?",
          "सवारी चालक परीक्षाको तयारी कसरी गर्ने?",
          "ट्राफिक जरिवाना कहाँ तिर्ने?",
        ],
      },
    ],
    quote: "स्रोतले नभनेको कुरा, हामी भन्दैनौं।",
    quoteNote: "उत्तर दिन प्रमाण पुगेन भने सरलले “थाहा छैन” भन्छ र सम्बन्धित कार्यालयका पृष्ठ देखाउँछ।",
    howH: "सरलले कसरी काम गर्छ",
    steps: [
      { title: "सोध्नुहोस्", text: "नेपाली वा अंग्रेजीमा आफ्नो प्रश्न लेख्नुहोस्।" },
      { title: "स्रोत खोज्छौं", text: "सरकारी वेबसाइटका आधिकारिक कागजातमा मात्र खोज्छौं।" },
      { title: "रसिदसहित उत्तर", text: "हरेक दाबीसँग स्रोत पृष्ठ र संकलन मिति देखिन्छ।" },
      {
        title: "थाहा नभए भन्छौं",
        text: "स्रोतले पुष्टि नगरे अनुमान गर्दैनौं; सम्बन्धित कार्यालयका पृष्ठ देखाउँछौं।",
      },
    ],
    wontH: "सरलले के गर्दैन",
    wonts: [
      "कानूनी वा चिकित्सकीय सल्लाह दिँदैन।",
      "फी, मिति वा चाहिने कागजातबारे अनुमान गर्दैन।",
      "आफूलाई सरकारी कार्यालयजस्तो देखाउँदैन।",
      "आधिकारिक सरकारी स्रोतभन्दा बाहिरबाट उत्तर दिँदैन।",
    ],
  },
};

/**
 * What `en` must look like: the same keys as `ne`, strings where `ne` has strings, lists where
 * `ne` has lists, and so on down. (Lengths of lists are checked by a test.)
 */
type Shape<T> = T extends string
  ? string
  : T extends readonly (infer U)[]
    ? readonly Shape<U>[]
    : { [K in keyof T]: Shape<T[K]> };

export type Dictionary = Shape<typeof ne>;

const en: Dictionary = {
  siteName: "Saral AI",
  greeting: "Namaste, Nepal",
  pageTitle: "Saral AI — plain answers about government services",
  pageDescription:
    "Ask about government services. Answers come only from official government sources, and every answer shows its source.",
  strip: "Saral is not a government website · Answers come only from official government sources",
  stripLabel: "Notice",
  homeLink: "सरल AI (Saral AI) — home page",
  skipToContent: "Skip to main content",
  themeToggle: "Switch theme",
  languageLabel: "Language",
  disclaimer:
    "Saral is not a government body. Information is collected from government websites and may be out of date — confirm with the relevant office before you act.",
  markLabel: "Saral AI danphe mark",

  home: {
    sub: "Whatever you need from the government, start here.",
    askLabel: "Your question",
    ask: "Ask",
    tryWord: "Try ",
    galleryLabel: "Photo gallery",
    prevPhoto: "Previous photo",
    nextPhoto: "Next photo",
    photos: [
      {
        caption: "Photo 1 · ward office counter",
        questions: [
          "Where do I register for a National ID?",
          "How do I register with the Social Security Fund?",
          "What services does a ward office offer?",
        ],
      },
      {
        caption: "Photo 2 · passport application",
        questions: [
          "How do I get a passport?",
          "What documents do I need to renew a passport?",
          "How long does a passport take?",
        ],
      },
      {
        caption: "Photo 3 · a Nepali town street",
        questions: [
          "How do I renew my driving licence?",
          "How do I prepare for the driving test?",
          "Where do I pay a traffic fine?",
        ],
      },
    ],
    quote: "If the sources don’t say it, we don’t.",
    quoteNote:
      "When there isn’t enough evidence to answer, Saral says “I don’t know” and points you to the relevant office pages.",
    howH: "How Saral works",
    steps: [
      { title: "Ask", text: "Type your question in Nepali or English." },
      { title: "We search", text: "Only official documents on government websites." },
      { title: "Answers with receipts", text: "Every claim shows its source page and when it was collected." },
      {
        title: "Or we say we don’t know",
        text: "If the sources don’t confirm it, we don’t guess — we point you to the right office pages.",
      },
    ],
    wontH: "What Saral won’t do",
    wonts: [
      "Give legal or medical advice.",
      "Guess at fees, dates or required documents.",
      "Pretend to be a government office.",
      "Answer from anything other than official government sources.",
    ],
  },
};

export type Lang = "ne" | "en";
export const dictionary: Record<Lang, Dictionary> = { ne, en };

export const DEFAULT_LANG: Lang = "ne";
export const LANGS: readonly Lang[] = ["ne", "en"];

export function hasLang(value: unknown): value is Lang {
  return typeof value === "string" && (LANGS as readonly string[]).includes(value);
}
