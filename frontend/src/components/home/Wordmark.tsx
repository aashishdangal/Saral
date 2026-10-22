/** The brand at display size, cropped by the bottom edge. Decorative: the header already names the site. */
export function Wordmark() {
  return (
    <div
      aria-hidden="true"
      className="-mb-[0.1em] select-none overflow-hidden whitespace-nowrap px-10 pt-6 text-[clamp(96px,21vw,300px)] leading-[0.85] tracking-[-0.05em]"
    >
      <span className="font-display">सरल</span>
      <span className="font-extralight"> AI</span>
    </div>
  );
}
