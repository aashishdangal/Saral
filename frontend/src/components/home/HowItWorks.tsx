import type { Dictionary, Lang } from "@/i18n/dictionary";
import { digits } from "@/i18n/digits";

/** Four short steps under thin rules. Numerals follow the page language. */
export function HowItWorks({ lang, t }: { lang: Lang; t: Dictionary["home"] }) {
  return (
    <section aria-labelledby="how-h" className="mx-auto flex max-w-[1120px] flex-col gap-8 px-10 pb-28">
      <h2 id="how-h" className="m-0 font-display text-4xl font-normal">
        {t.howH}
      </h2>
      <div role="list" className="grid grid-cols-[repeat(auto-fit,minmax(220px,1fr))] gap-8">
        {t.steps.map((step, i) => (
          <div key={step.title} role="listitem" className="flex flex-col gap-2 border-t border-ink pt-4">
            <span className="font-display text-2xl text-accent">{digits(i + 1, lang)}</span>
            <span className="font-display text-2xl leading-[1.3]">{step.title}</span>
            <span className="text-base leading-[1.6] text-muted">{step.text}</span>
          </div>
        ))}
      </div>
    </section>
  );
}
