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
        caption: "पाटन दरबार क्षेत्र, ललितपुर · फोटो: Tobias Federle / Unsplash",
        questions: [
          "राष्ट्रिय परिचयपत्र कहाँ दर्ता गर्ने?",
          "सामाजिक सुरक्षा कोषमा कसरी दर्ता हुने?",
          "वडा कार्यालयमा के के सेवा पाइन्छ?",
        ],
      },
      {
        caption: "बौद्धनाथ स्तूप, काठमाडौं · फोटो: Raimond Klavins / Unsplash",
        questions: [
          "राहदानी कसरी बनाउने?",
          "राहदानी नवीकरणमा के के कागजात चाहिन्छ?",
          "राहदानी बन्न कति समय लाग्छ?",
        ],
      },
      {
        caption: "फेवा ताल, पोखरा · फोटो: Meera Pankhania / Unsplash",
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

  ask: {
    pageTitle: "प्रश्न",
    questionLabel: "तपाईंको प्रश्न",
    askAnother: "अर्को प्रश्न सोध्नुहोस्…",
    ask: "सोध्नुहोस्",
    noQuestionH: "के जान्न चाहनुहुन्छ?",
    noQuestionText: "सरकारी सेवाबारे आफ्नो प्रश्न तल लेख्नुहोस्।",
    loading: "स्रोतहरू खोज्दै…",
    loadingSlow: "सेवा ब्यूँझिँदै छ, यसले केही सेकेन्ड लाग्न सक्छ। कृपया पर्खनुहोस्।",
    answerH: "उत्तर",
    cited: "स्रोत {n}",
    sourcesH: "स्रोतहरू",
    sourcesNote: "यो उत्तर तलका आधिकारिक पृष्ठबाट मात्र बनेको हो।",
    collected: "संकलन मिति",
    openSource: "स्रोत पृष्ठ खोल्नुहोस्",
    confirmNote: "काम गर्नुअघि सम्बन्धित कार्यालयमा पुष्टि गर्नुहोस्।",
    abstainH: "यसको उत्तर हामीसँग छैन",
    helpH: "यी पृष्ठ हेर्नुहोस्",
    rateH: "अहिले धेरै अनुरोध आएका छन्",
    rateText: "कृपया लगभग {seconds} सेकेन्डपछि फेरि प्रयास गर्नुहोस्।",
    unavailableH: "सेवा अहिले उपलब्ध छैन",
    unavailableText: "केही बेरमै फेरि प्रयास गर्नुहोस्।",
    timeoutH: "धेरै समय लाग्यो",
    timeoutText: "उत्तर आउन ढिलो भयो। फेरि प्रयास गर्नुहोस्।",
    offlineH: "सम्पर्क हुन सकेन",
    offlineText: "इन्टरनेट जडान जाँचेर फेरि प्रयास गर्नुहोस्।",
    errorH: "केही गडबड भयो",
    errorText: "हाम्रो तर्फबाट समस्या आयो। फेरि प्रयास गर्नुहोस्।",
    retry: "फेरि प्रयास गर्नुहोस्",
  },

  service: {
    crumbServices: "सेवाहरू",
    verified: "मानव-प्रमाणित",
    verifiedOn: "प्रमाणित मिति",
    draftH: "यो मस्यौदा हो",
    draftText: "यो पृष्ठको जानकारी अझै कसैले स्रोतसँग मिलाएर प्रमाणित गरेको छैन। यसमा भरोसा नगर्नुहोस्; सम्बन्धित कार्यालयमा सोध्नुहोस्।",
    needH: "के चाहिन्छ",
    howH: "कसरी गर्ने",
    feeH: "दस्तुर",
    whereH: "कहाँ जाने",
    sourcesH: "स्रोत",
    noSources: "यो मस्यौदामा अझै कुनै स्रोत थपिएको छैन।",
    collected: "संकलन मिति",
    openSource: "स्रोत पृष्ठ खोल्नुहोस्",
    note: "यो पृष्ठ हातले लेखिएको हो र प्रकाशनअघि मानिसले प्रमाणित गरेको हो।",
    askH: "यो सेवाबारे प्रश्न छ?",
    askLink: "सोध्नुहोस्",
  },

  report: {
    pageTitle: "गलत जानकारी रिपोर्ट",
    link: "गलत जानकारी रिपोर्ट गर्नुहोस्",
    title: "गलत जानकारी रिपोर्ट गर्नुहोस्",
    lede: "तपाईंले देखेको गल्ती बताउनुहोस्। यसले हामीलाई स्रोत र उत्तर सुधार्न मद्दत गर्छ।",
    aboutH: "रिपोर्ट गरिँदै",
    whatH: "के गलत छ?",
    reasons: {
      wrong_fee: "दस्तुर गलत",
      wrong_documents: "कागजात गलत",
      outdated: "पुरानो जानकारी",
      wrong_office: "कार्यालय गलत",
      other: "अन्य",
    },
    reasonRequired: "कृपया के गलत छ भनी एउटा छान्नुहोस्।",
    detailL: "विवरण (थाहा भए सच्याइसहित)",
    detailPh: "जस्तै: आधिकारिक वेबसाइटमा अहिले … लेखिएको छ",
    detailRequired: "“अन्य” छान्नुभएकाले कृपया विवरण लेख्नुहोस्।",
    contactL: "इमेल (ऐच्छिक)",
    contactNote: "यो इमेल यस रिपोर्टबारे जवाफ दिन मात्र प्रयोग गरिन्छ।",
    sendsNote: "तपाईंको सन्देशसँगै रिपोर्ट गरिएको पृष्ठको ठेगाना पठाइन्छ।",
    submit: "पठाउनुहोस्",
    sending: "पठाउँदै…",
    sentH: "धन्यवाद",
    sentMsg: "तपाईंको रिपोर्ट प्राप्त भयो। हामी स्रोत जाँच्छौं र आवश्यक परे सच्याउँछौं।",
    again: "अर्को रिपोर्ट",
    back: "फर्कनुहोस्",
    home: "गृहपृष्ठमा जानुहोस्",
    rateText: "अहिले धेरै अनुरोध आएका छन्। लगभग {seconds} सेकेन्डपछि फेरि प्रयास गर्नुहोस्।",
    unavailableText: "सेवा अहिले उपलब्ध छैन। केही बेरमै फेरि प्रयास गर्नुहोस्।",
    timeoutText: "पठाउन धेरै समय लाग्यो। फेरि प्रयास गर्नुहोस्।",
    offlineText: "सम्पर्क हुन सकेन। इन्टरनेट जडान जाँचेर फेरि प्रयास गर्नुहोस्।",
    errorText: "हाम्रो तर्फबाट समस्या आयो। तपाईंको रिपोर्ट पठाइएको छैन; फेरि प्रयास गर्नुहोस्।",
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
        caption: "Patan Durbar Square, Lalitpur · Photo: Tobias Federle / Unsplash",
        questions: [
          "Where do I register for a National ID?",
          "How do I register with the Social Security Fund?",
          "What services does a ward office offer?",
        ],
      },
      {
        caption: "Boudhanath Stupa, Kathmandu · Photo: Raimond Klavins / Unsplash",
        questions: [
          "How do I get a passport?",
          "What documents do I need to renew a passport?",
          "How long does a passport take?",
        ],
      },
      {
        caption: "Phewa Lake, Pokhara · Photo: Meera Pankhania / Unsplash",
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

  ask: {
    pageTitle: "Question",
    questionLabel: "Your question",
    askAnother: "Ask another question…",
    ask: "Ask",
    noQuestionH: "What would you like to know?",
    noQuestionText: "Write your question about a government service below.",
    loading: "Searching the sources…",
    loadingSlow: "The service is waking up, which can take a few seconds. Please wait.",
    answerH: "Answer",
    cited: "Source {n}",
    sourcesH: "Sources",
    sourcesNote: "This answer is built only from the official pages below.",
    collected: "Collected on",
    openSource: "Open the source page",
    confirmNote: "Confirm with the relevant office before you act.",
    abstainH: "We don’t have an answer to this",
    helpH: "These pages may help",
    rateH: "Too many requests right now",
    rateText: "Please try again in about {seconds} seconds.",
    unavailableH: "The service is unavailable",
    unavailableText: "Please try again in a little while.",
    timeoutH: "That took too long",
    timeoutText: "The answer is late. Please try again.",
    offlineH: "Couldn’t connect",
    offlineText: "Check your internet connection and try again.",
    errorH: "Something went wrong",
    errorText: "The problem is on our side. Please try again.",
    retry: "Try again",
  },

  service: {
    crumbServices: "Services",
    verified: "Human-verified",
    verifiedOn: "Verified on",
    draftH: "This is a draft",
    draftText: "Nobody has checked this page against its sources yet. Don’t rely on it; ask the relevant office.",
    needH: "What you need",
    howH: "How to do it",
    feeH: "Fees",
    whereH: "Where to go",
    sourcesH: "Sources",
    noSources: "No sources have been added to this draft yet.",
    collected: "Collected on",
    openSource: "Open the source page",
    note: "This page is hand-written and verified by a person before publishing.",
    askH: "Questions about this service?",
    askLink: "Ask",
  },

  report: {
    pageTitle: "Report wrong information",
    link: "Report wrong information",
    title: "Report wrong information",
    lede: "Tell us what you found wrong. It helps us fix our sources and answers.",
    aboutH: "You are reporting",
    whatH: "What is wrong?",
    reasons: {
      wrong_fee: "Wrong fee",
      wrong_documents: "Wrong documents",
      outdated: "Out of date",
      wrong_office: "Wrong office",
      other: "Something else",
    },
    reasonRequired: "Please choose what is wrong.",
    detailL: "Details (with the correction, if you know it)",
    detailPh: "e.g. The official website now says …",
    detailRequired: "You chose “Something else”, so please write some details.",
    contactL: "Email (optional)",
    contactNote: "Used only to reply about this report. Optional.",
    sendsNote: "We send your message together with the address of the page you are reporting.",
    submit: "Send",
    sending: "Sending…",
    sentH: "Thank you",
    sentMsg: "We received your report. We’ll check the source and fix it if needed.",
    again: "Another report",
    back: "Go back",
    home: "Go to the home page",
    rateText: "Too many requests right now. Please try again in about {seconds} seconds.",
    unavailableText: "The service is unavailable. Please try again in a little while.",
    timeoutText: "Sending took too long. Please try again.",
    offlineText: "Couldn’t connect. Check your internet connection and try again.",
    errorText: "The problem is on our side. Your report was not sent; please try again.",
  },
};

export type Lang = "ne" | "en";
export const dictionary: Record<Lang, Dictionary> = { ne, en };

export const DEFAULT_LANG: Lang = "ne";
export const LANGS: readonly Lang[] = ["ne", "en"];

export function hasLang(value: unknown): value is Lang {
  return typeof value === "string" && (LANGS as readonly string[]).includes(value);
}
