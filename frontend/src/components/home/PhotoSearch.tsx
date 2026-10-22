"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type FormEvent } from "react";
import type { Dictionary, Lang } from "@/i18n/dictionary";
import { localizedPath } from "@/i18n/paths";

type PhotoSearchProps = { lang: Lang; t: Dictionary["home"] };

const CYCLE_MS = 4000;
const START_PHOTO = 1; // the passport photo: the most common question
const MAX_QUESTION = 2000; // the API refuses longer questions

/**
 * The big photo with the search box inside it, and the pill that slides up from the bottom of the
 * screen once the main search box has scrolled out of view.
 *
 * Each photo has its own example questions. The placeholder cycles through the current photo's
 * questions, so the placeholder is the onboarding: it shows what can be asked. Both search boxes
 * share one value, so text typed in one appears in the other.
 */
export function PhotoSearch({ lang, t }: PhotoSearchProps) {
  const router = useRouter();
  const [slide, setSlide] = useState(START_PHOTO);
  const [step, setStep] = useState(0);
  const [value, setValue] = useState("");
  const [docked, setDocked] = useState(false);
  const composerRef = useRef<HTMLDivElement>(null);
  const heroInput = useRef<HTMLInputElement>(null);

  const count = t.photos.length;
  const photo = t.photos[slide];
  const question = photo.questions[step % photo.questions.length];
  const placeholder = `${t.tryWord}‘${question}’`;

  // Cycle the placeholder, unless the visitor asked for less motion.
  useEffect(() => {
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
    const id = setInterval(() => setStep((s) => s + 1), CYCLE_MS);
    return () => clearInterval(id);
  }, []);

  // Show the bottom pill once the main search box has scrolled off the top of the screen.
  useEffect(() => {
    const el = composerRef.current;
    if (!el || typeof IntersectionObserver === "undefined") return;
    const observer = new IntersectionObserver(([entry]) => {
      setDocked(!entry.isIntersecting && entry.boundingClientRect.top < 0);
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  const go = (n: number) => {
    setSlide(((n % count) + count) % count);
    setStep(0);
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const q = value.trim();
    if (!q) {
      heroInput.current?.focus();
      return;
    }
    router.push(`${localizedPath(lang, "/ask")}?q=${encodeURIComponent(q)}`);
  };

  return (
    <>
      <section
        role="group"
        aria-roledescription="carousel"
        aria-label={t.galleryLabel}
        className="mx-auto mt-8 flex max-w-[1120px] flex-col items-center gap-3.5 px-6"
      >
        <div className="relative h-[680px] w-full overflow-hidden rounded-[32px] bg-surface">
          {t.photos.map((p, i) => (
            <div
              key={p.caption}
              aria-hidden="true"
              className="absolute inset-0 transition-opacity duration-[600ms]"
              style={{ background: `var(--photo-${i + 1})`, opacity: i === slide ? 1 : 0 }}
            />
          ))}

          <div
            ref={composerRef}
            className="absolute left-7 right-7 top-7 rounded-full bg-[color-mix(in_srgb,var(--panel)_38%,transparent)] p-1.5"
          >
            <SearchForm
              id="hero-q"
              inputRef={heroInput}
              value={value}
              onChange={setValue}
              onSubmit={submit}
              placeholder={placeholder}
              label={t.askLabel}
              submitLabel={t.ask}
              size="large"
            />
          </div>
        </div>

        <div className="flex items-center gap-2">
          <CircleButton label={t.prevPhoto} onClick={() => go(slide - 1)}>
            <path d="M19 12H5" />
            <path d="M11 6l-6 6 6 6" />
          </CircleButton>
          {t.photos.map((p, i) => (
            <button
              key={p.caption}
              type="button"
              aria-label={p.caption}
              aria-pressed={i === slide}
              onClick={() => go(i)}
              className="flex h-11 w-11 cursor-pointer items-center justify-center border-0 bg-transparent"
            >
              <span
                className={
                  "block h-2.5 rounded-full " + (i === slide ? "w-7 bg-ink" : "w-2.5 bg-[color-mix(in_srgb,var(--ink)_30%,transparent)]")
                }
              />
            </button>
          ))}
          <CircleButton label={t.nextPhoto} onClick={() => go(slide + 1)}>
            <path d="M5 12h14" />
            <path d="M13 6l6 6-6 6" />
          </CircleButton>
        </div>
        <p aria-live="polite" className="m-0 text-sm text-muted">
          {photo.caption}
        </p>
      </section>

      <div
        aria-hidden={!docked}
        inert={!docked}
        className={
          "fixed bottom-5 left-1/2 z-30 w-[min(720px,calc(100%-32px))] -translate-x-1/2 transition-[transform,opacity,visibility] duration-[480ms] ease-[cubic-bezier(0.16,1,0.3,1)] " +
          (docked ? "visible translate-y-0 opacity-100" : "invisible translate-y-[160%] opacity-0")
        }
      >
        <SearchForm
          id="dock-q"
          value={value}
          onChange={setValue}
          onSubmit={submit}
          placeholder={placeholder}
          label={t.askLabel}
          submitLabel={t.ask}
          size="small"
        />
      </div>
    </>
  );
}

type SearchFormProps = {
  id: string;
  value: string;
  onChange: (value: string) => void;
  onSubmit: (event: FormEvent) => void;
  placeholder: string;
  label: string;
  submitLabel: string;
  size: "large" | "small";
  inputRef?: React.Ref<HTMLInputElement>;
};

function SearchForm({ id, value, onChange, onSubmit, placeholder, label, submitLabel, size, inputRef }: SearchFormProps) {
  const large = size === "large";
  return (
    <form
      onSubmit={onSubmit}
      className={
        "flex items-center gap-2.5 rounded-full border border-ink bg-panel " +
        (large ? "py-2 pl-7 pr-2" : "py-1.5 pl-6 pr-1.5 shadow-[0_10px_40px_rgba(0,0,0,0.25)]")
      }
    >
      <label htmlFor={id} className="sr-only">
        {label}
      </label>
      <input
        id={id}
        ref={inputRef}
        name="q"
        type="text"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        maxLength={MAX_QUESTION}
        autoComplete="off"
        enterKeyHint="search"
        className={
          "min-w-0 flex-1 border-0 bg-transparent font-light text-ink outline-none placeholder:text-muted " +
          (large ? "py-3.5 text-xl" : "py-3 text-lg")
        }
      />
      <button
        type="submit"
        aria-label={submitLabel}
        className={
          "flex shrink-0 cursor-pointer items-center justify-center rounded-full border-0 bg-primary text-on-primary " +
          (large ? "h-[52px] w-[52px]" : "h-12 w-12")
        }
      >
        <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M5 12h14" />
          <path d="M13 6l6 6-6 6" />
        </svg>
      </button>
    </form>
  );
}

function CircleButton({ label, onClick, children }: { label: string; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      type="button"
      aria-label={label}
      onClick={onClick}
      className="flex h-11 w-11 cursor-pointer items-center justify-center rounded-full border border-line bg-transparent text-ink"
    >
      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        {children}
      </svg>
    </button>
  );
}
