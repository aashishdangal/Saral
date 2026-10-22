import type { ReactNode } from "react";

type Props = { heading: string; text?: string; action?: { label: string; onClick: () => void }; children?: ReactNode };

/** A calm message card used for every non-answer: "we don't know", rate limit, outage, timeout. */
export function Notice({ heading, text, action, children }: Props) {
  return (
    <section className="max-w-[720px] rounded-3xl border border-line bg-surface p-6">
      <h2 className="m-0 font-display text-[26px] font-normal">{heading}</h2>
      {text && <p className="m-0 mt-2 text-lg leading-[1.7] text-muted-2">{text}</p>}
      {children}
      {action && (
        <button
          type="button"
          onClick={action.onClick}
          className="mt-4 cursor-pointer rounded-full border-0 bg-primary px-6 py-3 text-base font-bold text-on-primary"
        >
          {action.label}
        </button>
      )}
    </section>
  );
}
