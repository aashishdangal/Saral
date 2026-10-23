"use client";

import Image from "next/image";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type FormEvent } from "react";
import type { Dictionary, Lang } from "@/i18n/dictionary";
import { localizedPath } from "@/i18n/paths";
import { SearchForm } from "@/components/search/SearchForm";

type PhotoSearchProps = { lang: Lang; t: Dictionary["home"] };

const CYCLE_MS = 4000;
// The slot shown first: the one whose example questions are about passports, the most common question.
// It is also the only photo loaded eagerly.
const START_PHOTO = 1;

// One file per slot, in the same order as dictionary `home.photos`. Optimised by
// frontend/scripts/optimize-photos.mjs.
const PHOTO_SRC = ["/photos/patan.webp", "/photos/boudha.webp", "/photos/phewa.webp"];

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
              // The flat colour shows while the photo is still downloading, so slow mobile data
              // never reveals a blank white box.
              style={{ background: `var(--photo-${i + 1})`, opacity: i === slide ? 1 : 0 }}
            >
              {/* Decorative, so no alt text. Only the photo shown first is preloaded; the rest are lazy. */}
              <Image
                src={PHOTO_SRC[i]}
                alt=""
                fill
                // Mirrors the section: max-w-[1120px] container with px-6 (24px each side) padding.
                sizes="(min-width: 1168px) 1120px, calc(100vw - 48px)"
                priority={i === START_PHOTO}
                className="object-cover"
              />
            </div>
          ))}

          {/* Scrim: fades the page colour in from the top, so the search pill stays readable over
              bright sky. It uses --panel, so it lightens in the light theme and darkens in the dark
              theme, always matching the pill's own text colour. */}
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-x-0 top-0 h-56 bg-gradient-to-b from-[color-mix(in_srgb,var(--panel)_85%,transparent)] to-transparent"
          />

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
