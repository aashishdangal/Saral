"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { MAX_DETAILS, REPORT_REASONS, submitReport, type ReportOutcome, type ReportReason } from "@/api/report";
import type { Dictionary, Lang } from "@/i18n/dictionary";
import { digits } from "@/i18n/digits";
import { localizedPath } from "@/i18n/paths";

type Props = {
  lang: Lang;
  t: Dictionary["report"];
  /** What the visitor is reporting, in words (a question or a service name). Optional. */
  about: string;
  /** The site path they came from, already checked by safeFromPath. Empty when none. */
  from: string;
};

type Errors = { reason?: string; details?: string };
type Phase = { name: "editing" } | { name: "sending" } | { name: "sent" } | { name: "failed"; outcome: ReportOutcome };

const FIELD = "rounded-2xl border border-line bg-panel px-3.5 text-[17px] text-ink";

export function ReportForm({ lang, t, about, from }: Props) {
  const [reason, setReason] = useState<ReportReason | null>(null);
  const [details, setDetails] = useState("");
  const [email, setEmail] = useState("");
  const [errors, setErrors] = useState<Errors>({});
  const [phase, setPhase] = useState<Phase>({ name: "editing" });
  const groupRef = useRef<HTMLFieldSetElement>(null);
  const detailsRef = useRef<HTMLTextAreaElement>(null);
  const abortRef = useRef<AbortController | null>(null);

  // Leaving the page cancels a send in flight.
  useEffect(() => () => abortRef.current?.abort(), []);

  const validate = (): Errors => {
    const found: Errors = {};
    if (!reason) found.reason = t.reasonRequired;
    else if (reason === "other" && !details.trim()) found.details = t.detailRequired;
    return found;
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (phase.name === "sending") return;
    const found = validate();
    setErrors(found);
    if (found.reason) return groupRef.current?.querySelector("input")?.focus();
    if (found.details) return detailsRef.current?.focus();

    const controller = new AbortController();
    abortRef.current = controller;
    setPhase({ name: "sending" });
    const outcome = await submitReport(
      { reason: reason!, details: details.trim(), ...(email.trim() && { email: email.trim() }), page: from, lang },
      { signal: controller.signal },
    );
    if (controller.signal.aborted) return;
    setPhase(outcome.kind === "sent" ? { name: "sent" } : { name: "failed", outcome });
  };

  const another = () => {
    setReason(null);
    setDetails("");
    setEmail("");
    setErrors({});
    setPhase({ name: "editing" });
  };

  if (phase.name === "sent") {
    return (
      <section role="status" className="max-w-[720px] rounded-3xl border border-line bg-surface p-6">
        <h2 className="m-0 font-display text-[28px] font-normal text-ok">{t.sentH}</h2>
        <p className="m-0 mt-3 text-lg leading-[1.7]">{t.sentMsg}</p>
        <div className="mt-5 flex flex-wrap gap-2">
          <Link
            href={from || localizedPath(lang)}
            className="inline-flex min-h-11 items-center rounded-full bg-primary px-6 text-base font-bold text-on-primary no-underline"
          >
            {from ? t.back : t.home}
          </Link>
          <button
            type="button"
            onClick={another}
            className="min-h-11 cursor-pointer rounded-full border border-ink bg-transparent px-6 text-base text-ink"
          >
            {t.again}
          </button>
        </div>
      </section>
    );
  }

  const sending = phase.name === "sending";
  return (
    <form onSubmit={submit} noValidate className="flex max-w-[720px] flex-col gap-6">
      {about && (
        <div className="flex flex-col gap-1 rounded-2xl border border-line bg-surface px-4 py-3.5">
          <span className="text-[13px] text-muted">{t.aboutH}</span>
          <span className="text-[17px]">{about}</span>
        </div>
      )}

      <fieldset ref={groupRef} aria-describedby={errors.reason ? "reason-err" : undefined} className="m-0 border-0 p-0">
        <legend className="mb-2.5 p-0 text-base font-bold">{t.whatH}</legend>
        <div className="flex flex-wrap gap-2">
          {REPORT_REASONS.map((r) => (
            <label key={r} className="cursor-pointer">
              <input
                type="radio"
                name="reason"
                value={r}
                checked={reason === r}
                onChange={() => {
                  setReason(r);
                  setErrors({});
                }}
                className="peer sr-only"
              />
              <span className="inline-flex min-h-11 items-center rounded-full border border-line px-4 text-base peer-checked:border-primary peer-checked:bg-primary peer-checked:text-on-primary peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-accent">
                {t.reasons[r]}
              </span>
            </label>
          ))}
        </div>
        {errors.reason && (
          <p id="reason-err" className="m-0 mt-2 text-[15px] font-bold text-accent">
            {errors.reason}
          </p>
        )}
      </fieldset>

      <div className="flex flex-col gap-2">
        <label htmlFor="report-details" className="text-base font-bold">
          {t.detailL}
        </label>
        <textarea
          id="report-details"
          ref={detailsRef}
          rows={5}
          maxLength={MAX_DETAILS}
          value={details}
          onChange={(e) => setDetails(e.target.value)}
          placeholder={t.detailPh}
          aria-invalid={errors.details ? true : undefined}
          aria-describedby={errors.details ? "details-err" : undefined}
          className={FIELD + " resize-y py-3"}
        />
        {errors.details && (
          <p id="details-err" className="m-0 text-[15px] font-bold text-accent">
            {errors.details}
          </p>
        )}
        <span className="text-sm text-muted">
          {digits(details.length, lang)} / {digits(MAX_DETAILS, lang)}
        </span>
      </div>

      <div className="flex flex-col gap-2">
        <label htmlFor="report-email" className="text-base font-bold">
          {t.contactL}
        </label>
        <input
          id="report-email"
          type="email"
          autoComplete="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          aria-describedby="report-email-note"
          className={FIELD + " min-h-12"}
        />
        <span id="report-email-note" className="text-sm text-muted">
          {t.contactNote}
        </span>
      </div>

      <p className="m-0 text-sm text-muted">{t.sendsNote}</p>

      <div role="alert">
        {phase.name === "failed" && <p className="m-0 text-base font-bold text-accent">{failureText(t, phase.outcome, lang)}</p>}
      </div>

      <button
        type="submit"
        disabled={sending}
        className="min-h-12 cursor-pointer self-start rounded-full border-0 bg-primary px-8 text-base font-bold text-on-primary disabled:cursor-wait disabled:opacity-60"
      >
        {sending ? t.sending : t.submit}
      </button>
    </form>
  );
}

function failureText(t: Dictionary["report"], outcome: ReportOutcome, lang: Lang): string {
  switch (outcome.kind) {
    case "rate-limited":
      return t.rateText.replace("{seconds}", digits(outcome.retryAfterSeconds, lang));
    case "unavailable":
      return t.unavailableText;
    case "timeout":
      return t.timeoutText;
    case "offline":
      return t.offlineText;
    default:
      return t.errorText;
  }
}
