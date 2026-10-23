"use client";

import { useSearchParams } from "next/navigation";
import { safeFromPath } from "@/api/report";
import type { Dictionary, Lang } from "@/i18n/dictionary";
import { ReportForm } from "./ReportForm";

/** Reads what is being reported from the link (?about=...&from=/ne/ask?q=...) and hands it to the form. */
export function ReportEntry({ lang, t }: { lang: Lang; t: Dictionary["report"] }) {
  const params = useSearchParams();
  const about = (params.get("about") ?? "").slice(0, 300);
  const from = safeFromPath(params.get("from"));
  // Changing the link starts a fresh form.
  return <ReportForm key={`${about}|${from}`} lang={lang} t={t} about={about} from={from} />;
}
