import type { Dictionary } from "@/i18n/dictionary";

/** The product's one promise, set large: what the sources don't say, Saral doesn't say. */
export function PromiseSection({ t }: { t: Dictionary["home"] }) {
  return (
    <section className="mx-auto flex max-w-[900px] flex-col items-center gap-5 px-6 pb-28 pt-12 text-center">
      <p className="m-0 font-display text-[clamp(36px,5.4vw,68px)] leading-[1.2] tracking-[-0.02em]">{t.quote}</p>
      <p className="m-0 max-w-[520px] text-[17px] font-light leading-[1.7] text-muted-2">{t.quoteNote}</p>
    </section>
  );
}
