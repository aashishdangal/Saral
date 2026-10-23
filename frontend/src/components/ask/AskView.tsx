"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useState, type FormEvent, type ReactNode } from "react";
import { SearchForm } from "@/components/search/SearchForm";
import type { Dictionary, Lang } from "@/i18n/dictionary";
import { digits } from "@/i18n/digits";
import { localizedPath } from "@/i18n/paths";
import { ReportLink } from "@/components/report/ReportLink";
import { Answer } from "./Answer";
import { HelpLinks } from "./HelpLinks";
import { Notice } from "./Notice";
import { useAsk } from "./useAsk";
import type { AskOutcome } from "@/api/client";

type Props = { lang: Lang; t: Dictionary["ask"]; reportLabel: string };

/**
 * The ask page. The question lives in the URL (?q=), so a reload or a shared link asks it again.
 * The reply area is a polite live region, so a screen reader announces "searching" and then the result.
 */
export function AskView({ lang, t, reportLabel }: Props) {
  const router = useRouter();
  const question = (useSearchParams().get("q") ?? "").trim();
  const [attempt, setAttempt] = useState(0);
  const [draft, setDraft] = useState("");
  const state = useAsk(question, attempt);
  const retry = () => setAttempt((n) => n + 1);
  // A link to the report form that remembers which question is being reported.
  const report = (
    <ReportLink
      lang={lang}
      label={reportLabel}
      about={question}
      from={`${localizedPath(lang, "/ask")}?q=${encodeURIComponent(question)}`}
      className="mt-5 inline-block text-base text-accent underline"
    />
  );

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const q = draft.trim();
    if (!q) return;
    setDraft("");
    router.push(`${localizedPath(lang, "/ask")}?q=${encodeURIComponent(q)}`);
  };

  return (
    <div className="mx-auto flex w-full max-w-[1120px] flex-1 flex-col gap-8 px-6 pb-6 pt-8">
      {question ? (
        <h1 className="m-0 font-display text-[clamp(30px,4.5vw,52px)] font-normal leading-[1.25]">
          <span className="sr-only">{t.questionLabel}: </span>
          {question}
        </h1>
      ) : (
        <div>
          <h1 className="m-0 font-display text-[clamp(30px,4.5vw,52px)] font-normal">{t.noQuestionH}</h1>
          <p className="m-0 mt-2 text-lg text-muted-2">{t.noQuestionText}</p>
        </div>
      )}

      <div role="status" aria-live="polite" className="flex-1">
        {question && state.phase === "loading" && (
          <p className="m-0 text-lg text-muted-2">{state.slow ? t.loadingSlow : t.loading}</p>
        )}
        {state.phase === "done" && question && <Outcome lang={lang} t={t} outcome={state.outcome} retry={retry} report={report} />}
      </div>

      <div className="sticky bottom-5 z-20">
        <SearchForm
          id="ask-q"
          value={draft}
          onChange={setDraft}
          onSubmit={submit}
          placeholder={t.askAnother}
          label={t.questionLabel}
          submitLabel={t.ask}
          size="small"
        />
      </div>
    </div>
  );
}

function Outcome({
  lang,
  t,
  outcome,
  retry,
  report,
}: {
  lang: Lang;
  t: Dictionary["ask"];
  outcome: AskOutcome;
  retry: () => void;
  report: ReactNode;
}) {
  const again = { label: t.retry, onClick: retry };
  switch (outcome.kind) {
    case "answered":
      return <Answer lang={lang} t={t} data={outcome.data} report={report} />;
    case "abstained":
      return (
        <Notice heading={t.abstainH} text={outcome.data.reason}>
          <HelpLinks heading={t.helpH} links={outcome.data.help_links} openLabel={t.openSource} />
          {report}
        </Notice>
      );
    case "rate-limited":
      return (
        <Notice heading={t.rateH} text={t.rateText.replace("{seconds}", digits(outcome.retryAfterSeconds, lang))} action={again}>
          <HelpLinks heading={t.helpH} links={outcome.helpLinks} openLabel={t.openSource} />
        </Notice>
      );
    case "unavailable":
      return <Notice heading={t.unavailableH} text={t.unavailableText} action={again} />;
    case "timeout":
      return <Notice heading={t.timeoutH} text={t.timeoutText} action={again} />;
    case "offline":
      return <Notice heading={t.offlineH} text={t.offlineText} action={again} />;
    case "error":
      return (
        <Notice heading={t.errorH} text={t.errorText} action={again}>
          {report}
        </Notice>
      );
  }
}
