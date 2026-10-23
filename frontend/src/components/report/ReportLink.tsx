import Link from "next/link";
import type { Lang } from "@/i18n/dictionary";
import { localizedPath } from "@/i18n/paths";

type Props = { lang: Lang; label: string; about?: string; from?: string; className?: string };

/** A link to the report form that carries what is being reported and where the visitor came from. */
export function ReportLink({ lang, label, about, from, className }: Props) {
  const query = new URLSearchParams();
  if (about) query.set("about", about);
  if (from) query.set("from", from);
  const qs = query.toString();
  return (
    <Link href={`${localizedPath(lang, "/report")}${qs ? `?${qs}` : ""}`} className={className ?? "text-base text-accent underline"}>
      {label}
    </Link>
  );
}
