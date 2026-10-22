const PETALS = [0, 45, 90, 135, 180, 225, 270, 315];

/** A small eight-petal lotus between two hairlines. Decorative. */
export function LotusDivider() {
  return (
    <div aria-hidden="true" className="mx-auto mt-24 flex max-w-[420px] items-center gap-4 px-6">
      <span className="h-px flex-1 bg-line" />
      <svg width="44" height="44" viewBox="-22 -22 44 44" fill="none" stroke="var(--primary)" strokeWidth="1.2">
        {PETALS.map((angle) => (
          <ellipse key={angle} cx="0" cy="-10" rx="3.8" ry="9" transform={`rotate(${angle})`} />
        ))}
        <circle r="2.6" fill="var(--primary)" stroke="none" />
      </svg>
      <span className="h-px flex-1 bg-line" />
    </div>
  );
}
