import type { Dictionary } from "@/i18n/dictionary";

/** What Saral will not do, laid out on the same column grid as "How Saral works". */
export function WontDo({ t }: { t: Dictionary["home"] }) {
  return (
    <section aria-labelledby="wont-h" className="mx-auto flex max-w-[1120px] flex-col gap-8 px-10 pb-24">
      <h2 id="wont-h" className="m-0 font-display text-4xl font-normal">
        {t.wontH}
      </h2>
      <div role="list" className="grid grid-cols-[repeat(auto-fit,minmax(220px,1fr))] gap-8">
        {t.wonts.map((text) => (
          <div key={text} role="listitem" className="flex flex-col gap-2 border-t border-line pt-4">
            <span aria-hidden="true" className="font-display text-[28px] leading-none text-accent">
              ×
            </span>
            <span className="text-lg leading-[1.6]">{text}</span>
          </div>
        ))}
      </div>
    </section>
  );
}
