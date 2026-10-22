import { DEFAULT_LANG, dictionary } from "@/i18n/dictionary";

// Placeholder until the real Home page (019c).
export default function Home() {
  const t = dictionary[DEFAULT_LANG];
  return (
    <section className="mx-auto max-w-[980px] px-6 py-16 text-center">
      <h1 className="m-0 font-display text-[clamp(56px,9vw,120px)] font-normal leading-[1.1] tracking-[-0.03em]">
        {t.greeting}
      </h1>
    </section>
  );
}
