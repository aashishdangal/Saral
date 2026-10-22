import type { Source } from "@/api/types";

/** Pages that may help when there is no answer. Shown as plain links, not as evidence. */
export function HelpLinks({ heading, links, openLabel }: { heading: string; links: Source[]; openLabel: string }) {
  if (links.length === 0) return null;
  return (
    <div className="mt-5">
      <h3 className="m-0 mb-2 text-base font-bold">{heading}</h3>
      <ul className="m-0 flex list-none flex-col gap-2 p-0">
        {links.map((l) => (
          <li key={l.source_url}>
            <a href={l.source_url} target="_blank" rel="noopener noreferrer" className="text-base text-accent underline">
              {l.title ?? l.office_name}
              <span className="sr-only"> — {l.office_name}. {openLabel}</span>
            </a>
          </li>
        ))}
      </ul>
    </div>
  );
}
