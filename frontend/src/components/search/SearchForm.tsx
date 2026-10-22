import type { FormEvent, Ref } from "react";

/** The API refuses questions longer than this. */
export const MAX_QUESTION = 2000;

/** The pill-shaped question box shared by Home (large, inside the photo, and small, docked) and the ask page. */
type SearchFormProps = {
  id: string;
  value: string;
  onChange: (value: string) => void;
  onSubmit: (event: FormEvent) => void;
  placeholder: string;
  label: string;
  submitLabel: string;
  size: "large" | "small";
  inputRef?: Ref<HTMLInputElement>;
};

export function SearchForm({ id, value, onChange, onSubmit, placeholder, label, submitLabel, size, inputRef }: SearchFormProps) {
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
