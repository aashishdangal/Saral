import Link from "next/link";
import { ReportLink } from "@/components/report/ReportLink";
import { SourceReceipt } from "@/components/sources/SourceReceipt";
import { isVerified, textOf, type Service } from "@/content/services";
import type { Dictionary, Lang } from "@/i18n/dictionary";
import { digits } from "@/i18n/digits";
import { localizedPath } from "@/i18n/paths";

type Props = { lang: Lang; t: Dictionary["service"]; service: Service; reportLabel: string };

function Section({ id, heading, children }: { id: string; heading: string; children: React.ReactNode }) {
  return (
    <section aria-labelledby={id} className="flex flex-col gap-3">
      <h2 id={id} className="m-0 font-display text-[26px] font-normal">
        {heading}
      </h2>
      {children}
    </section>
  );
}

const ROWS = "m-0 flex list-none flex-col border-t border-ink p-0";
const ROW = "flex gap-3 border-b border-line px-1 py-3 text-[17px]";

/**
 * One service: what you need, the steps, the fees, where to go, and the sources as receipts.
 * A page nobody has verified shows a draft notice instead of the "human-verified" badge.
 */
export function ServicePage({ lang, t, service, reportLabel }: Props) {
  const text = textOf(service, lang);
  const verified = isVerified(service);
  return (
    <div className="mx-auto w-full max-w-[1120px] px-6 pb-10 pt-8">
      <header className="mb-8 flex flex-col gap-2.5">
        <nav aria-label={t.crumbServices} className="text-sm text-muted">
          {t.crumbServices} › {text.title}
        </nav>
        <h1 className="m-0 font-display text-[clamp(36px,5vw,56px)] font-normal leading-[1.15] tracking-[-0.02em]">
          {text.title}
        </h1>
        <p className="m-0 text-base text-muted-2">{text.office}</p>
        {verified ? (
          <p className="m-0 inline-flex items-center gap-1.5 self-start rounded-full border border-ok px-3 py-1 text-[13px] text-ok">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M5 12l5 5L20 7" />
            </svg>
            {t.verified} · {t.verifiedOn} <time dateTime={service.verifiedOn!}>{digits(service.verifiedOn!, lang)}</time>
          </p>
        ) : (
          <div role="note" className="max-w-[720px] rounded-2xl border border-accent bg-surface p-4">
            <p className="m-0 font-bold">{t.draftH}</p>
            <p className="m-0 mt-1 text-base leading-[1.7] text-muted-2">{t.draftText}</p>
          </div>
        )}
      </header>

      <div className="grid items-start gap-10 lg:grid-cols-[minmax(0,1fr)_380px]">
        <div className="flex flex-col gap-8">
          <Section id="need-h" heading={t.needH}>
            <ul className={ROWS}>
              {text.needs.map((n, i) => (
                <li key={i} className={ROW}>
                  <span aria-hidden="true" className="font-bold text-accent">
                    ✓
                  </span>
                  <span>{n}</span>
                </li>
              ))}
            </ul>
          </Section>

          <Section id="how-h" heading={t.howH}>
            <ol className={ROWS}>
              {text.steps.map((s, i) => (
                <li key={i} className={ROW + " gap-3.5"}>
                  <span aria-hidden="true" className="font-display text-xl text-accent">
                    {digits(i + 1, lang)}
                  </span>
                  <span>{s}</span>
                </li>
              ))}
            </ol>
          </Section>

          <Section id="fee-h" heading={t.feeH}>
            <ul className={ROWS}>
              {text.fees.map((f, i) => (
                <li key={i} className={ROW + " justify-between"}>
                  <span>{f.label}</span>
                  <strong>{f.amount}</strong>
                </li>
              ))}
            </ul>
          </Section>

          <Section id="where-h" heading={t.whereH}>
            <p className="m-0 rounded-2xl border border-line bg-surface px-4 py-3.5 text-[17px] leading-[1.6]">{text.where}</p>
          </Section>
        </div>

        <aside className="flex flex-col gap-8 lg:sticky lg:top-6">
          <Section id="src-h" heading={t.sourcesH}>
            {service.sources.length === 0 ? (
              <p className="m-0 text-base text-muted-2">{t.noSources}</p>
            ) : (
              <ul className="m-0 flex list-none flex-col gap-3 p-0">
                {service.sources.map((s) => (
                  <SourceReceipt
                    key={s.url}
                    lang={lang}
                    title={s[lang]}
                    url={s.url}
                    eyebrow={new URL(s.url).hostname}
                    collected={s.collected}
                    collectedLabel={t.collected}
                    openLabel={t.openSource}
                    openHint={s[lang]}
                  />
                ))}
              </ul>
            )}
            <p className="m-0 text-sm leading-[1.6] text-muted">{t.note}</p>
          </Section>

          <div className="flex flex-wrap items-center justify-between gap-3">
            <span className="font-display text-xl">{t.askH}</span>
            <Link
              href={localizedPath(lang, "/ask")}
              className="inline-flex min-h-11 items-center rounded-full bg-primary px-6 text-[15px] font-bold text-on-primary no-underline"
            >
              {t.askLink}
            </Link>
            <ReportLink
              lang={lang}
              label={reportLabel}
              about={text.title}
              from={localizedPath(lang, `/services/${service.slug}`)}
            />
          </div>
        </aside>
      </div>
    </div>
  );
}
