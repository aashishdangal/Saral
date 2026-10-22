type MarkProps = {
  label: string;
  size?: number;
  className?: string;
};

/**
 * The danphe (Himalayan monal) logo mark. Placeholder artwork: a hand-drawn vector until the
 * real mascot is generated. Colours follow the theme: body and plume stems use --primary,
 * details use --mark, and the tile is a light tint of --primary over --panel.
 */
export function Mark({ label, size = 40, className }: MarkProps) {
  const body = { fill: "var(--primary)" };
  const stem = { stroke: "var(--primary)" };
  const detail = { fill: "var(--mark)" };
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 240 240"
      role="img"
      aria-label={label}
      className={className}
      style={{ borderRadius: size * 0.27, flex: "none", display: "block" }}
    >
      <rect
        width="240"
        height="240"
        style={{ fill: "color-mix(in srgb, var(--primary) 14%, var(--panel))" }}
      />
      {/* crest: three plumes with round racket tips */}
      <path d="M118 80 L88 38" style={stem} strokeWidth="9" strokeLinecap="round" fill="none" />
      <path d="M118 80 L118 26" style={stem} strokeWidth="9" strokeLinecap="round" fill="none" />
      <path d="M118 80 L148 38" style={stem} strokeWidth="9" strokeLinecap="round" fill="none" />
      <circle cx="86" cy="34" r="13" style={detail} />
      <circle cx="118" cy="22" r="13" style={detail} />
      <circle cx="150" cy="34" r="13" style={detail} />
      {/* body climbing out of the lower-left corner, with a copper chest */}
      <circle cx="84" cy="214" r="102" style={body} />
      <ellipse cx="96" cy="182" rx="62" ry="40" style={detail} />
      {/* head, eyes, beak */}
      <circle cx="118" cy="116" r="50" style={body} />
      <circle cx="101" cy="110" r="7" style={detail} />
      <circle cx="135" cy="110" r="7" style={detail} />
      <path
        d="M110 124 Q118 148 126 124 Z"
        style={{ fill: "var(--mark)", stroke: "var(--mark)" }}
        strokeWidth="7"
        strokeLinejoin="round"
      />
    </svg>
  );
}
