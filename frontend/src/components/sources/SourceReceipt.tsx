import type { Lang } from "@/i18n/dictionary";
import { digits } from "@/i18n/digits";

type Props = {
  lang: Lang;
  /** Anchor id, so a citation can link here. */
  id?: string;
  /** The small line above the title, e.g. "1 · Department of Passports". */
  eyebrow?: string;
  title: string;
  url: string;
  /** "YYYY-MM-DD", the day we collected the page. */
  collected: string;
  collectedLabel: string;
  openLabel: string;
  /** Said to screen readers after the link text, so several "open" links are tellable apart. */
  openHint?: string;
};

/** One source, drawn as a paper receipt: where it is from, which page, when we collected it. */
export function SourceReceipt({ lang, id, eyebrow, title, url, collected, collectedLabel, openLabel, openHint }: Props) {
  return (
    <li
      id={id}
      className="scroll-mt-6 rounded-2xl border border-slip-edge bg-slip p-4 text-slip-ink target:outline-2 target:outline-accent"
    >
      {eyebrow && <p className="m-0 text-[13px] font-bold text-slip-mute-2">{eyebrow}</p>}
      <p className="m-0 mt-1 text-base leading-snug">{title}</p>
      <p className="m-0 mt-2 text-[13px] text-slip-mute">
        {collectedLabel}: <time dateTime={collected}>{digits(collected, lang)}</time>
      </p>
      <a
        href={url}
        target="_blank"
        rel="noopener noreferrer"
        className="mt-2 inline-block break-all text-sm font-bold text-slip-ink underline"
      >
        {openLabel}
        {openHint && <span className="sr-only"> — {openHint}</span>}
      </a>
    </li>
  );
}
