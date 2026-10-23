import type { ReactNode } from "react";
import type { AskResponse } from "@/api/types";
import type { Dictionary, Lang } from "@/i18n/dictionary";
import { SourceReceipt } from "@/components/sources/SourceReceipt";
import { digits } from "@/i18n/digits";

type Props = { lang: Lang; t: Dictionary["ask"]; data: AskResponse; report: ReactNode };

/**
 * An answered question: the claims, each followed by numbered links to the sources that back it,
 * and the sources themselves as receipts (office, page, and the date we collected it).
 * On a wide screen the receipts sit in a column beside the answer.
 */
export function Answer({ lang, t, data, report }: Props) {
  return (
    <div className="grid items-start gap-8 lg:grid-cols-[minmax(0,1fr)_380px]">
      <section aria-labelledby="answer-h">
        <h2 id="answer-h" className="m-0 mb-4 font-display text-[28px] font-normal">
          {t.answerH}
        </h2>
        <div className="flex flex-col gap-4 text-[19px] leading-[1.8]">
          {data.claims.map((claim, i) => (
            <p key={i} className="m-0">
              {claim.text}
              {claim.source_ids.map((id) => (
                <a
                  key={id}
                  href={`#source-${id}`}
                  aria-label={t.cited.replace("{n}", digits(id, lang))}
                  className="ml-1 inline-flex min-w-6 items-center justify-center rounded-full bg-chip px-1.5 align-super text-[12px] font-bold leading-5 text-on-chip no-underline"
                >
                  {digits(id, lang)}
                </a>
              ))}
            </p>
          ))}
        </div>
        <p className="mb-0 mt-6 text-sm text-muted">{t.confirmNote}</p>
        {report}
      </section>

      <aside aria-labelledby="sources-h" className="lg:sticky lg:top-6">
        <h2 id="sources-h" className="m-0 mb-1 font-display text-[22px] font-normal">
          {t.sourcesH}
        </h2>
        <p className="m-0 mb-3 text-sm text-muted">{t.sourcesNote}</p>
        <ol className="m-0 flex list-none flex-col gap-3 p-0">
          {data.sources.map((s) => (
            <SourceReceipt
              key={s.source_id}
              lang={lang}
              id={`source-${s.source_id}`}
              eyebrow={`${digits(s.source_id, lang)} · ${s.office_name}`}
              title={s.title ?? s.source_url}
              url={s.source_url}
              collected={s.crawl_date}
              collectedLabel={t.collected}
              openLabel={t.openSource}
              openHint={s.office_name}
            />
          ))}
        </ol>
      </aside>
    </div>
  );
}
