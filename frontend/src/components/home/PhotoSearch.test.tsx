import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { dictionary } from "@/i18n/dictionary";

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));

import { PhotoSearch } from "./PhotoSearch";

const t = dictionary.en.home;
type Entry = Pick<IntersectionObserverEntry, "isIntersecting" | "boundingClientRect">;
let notify: (entry: Entry) => void = () => {};

class FakeObserver {
  constructor(cb: (entries: Entry[]) => void) {
    notify = (entry) => cb([entry]);
  }
  observe() {}
  unobserve() {}
  disconnect() {}
}

function setReducedMotion(reduced: boolean) {
  window.matchMedia = vi.fn().mockReturnValue({ matches: reduced }) as unknown as typeof window.matchMedia;
}

const scrolledPast = { isIntersecting: false, boundingClientRect: { top: -200 } as DOMRect };
const stillBelow = { isIntersecting: false, boundingClientRect: { top: 900 } as DOMRect };
const onScreen = { isIntersecting: true, boundingClientRect: { top: 40 } as DOMRect };

/** Photo 2 (passport) is the one shown first. */
const passport = t.photos[1];

function placeholderOf(id: string) {
  return (document.getElementById(id) as HTMLInputElement).placeholder;
}

describe("PhotoSearch", () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    push.mockClear();
    setReducedMotion(false);
    vi.stubGlobal("IntersectionObserver", FakeObserver);
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("starts on the passport photo with its first question as the placeholder", () => {
    render(<PhotoSearch lang="en" t={t} />);
    expect(placeholderOf("hero-q")).toBe(`${t.tryWord}‘${passport.questions[0]}’`);
    expect(screen.getByText(passport.caption)).toBeInTheDocument();
  });

  it("gives every slide its own decorative photo from /photos/", () => {
    const { container } = render(<PhotoSearch lang="en" t={t} />);
    const imgs = Array.from(container.querySelectorAll("img"));
    expect(imgs).toHaveLength(t.photos.length);
    const names = ["patan", "boudha", "phewa"];
    imgs.forEach((img, i) => {
      // next/image routes the file through its optimiser, which keeps the original path in `url=`.
      expect(decodeURIComponent(img.getAttribute("src") ?? "")).toContain(`/photos/${names[i]}.webp`);
      expect(img).toHaveAttribute("alt", "");
    });
  });

  it("loads only the first-shown photo eagerly", () => {
    const { container } = render(<PhotoSearch lang="en" t={t} />);
    const imgs = Array.from(container.querySelectorAll("img"));
    expect(imgs.map((img) => img.getAttribute("loading"))).toEqual(["lazy", null, "lazy"]);
    // `priority` also makes next/image preload the file; the missing loading="lazy" is what we can see here.
  });

  it("cycles through the photo's questions every four seconds and wraps around", () => {
    render(<PhotoSearch lang="en" t={t} />);
    const expected = (i: number) => `${t.tryWord}‘${passport.questions[i % 3]}’`;
    for (const i of [1, 2, 0]) {
      act(() => void vi.advanceTimersByTime(4000));
      expect(placeholderOf("hero-q")).toBe(expected(i));
    }
  });

  it("does not cycle when the visitor prefers reduced motion", () => {
    setReducedMotion(true);
    render(<PhotoSearch lang="en" t={t} />);
    // One cycle is enough: three would wrap back to the first question and prove nothing.
    act(() => void vi.advanceTimersByTime(4000));
    expect(placeholderOf("hero-q")).toBe(`${t.tryWord}‘${passport.questions[0]}’`);
  });

  it("switches to the next photo's own questions and restarts the cycle", async () => {
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    render(<PhotoSearch lang="en" t={t} />);
    act(() => void vi.advanceTimersByTime(4000)); // now on the second passport question
    await user.click(screen.getByRole("button", { name: t.nextPhoto }));
    expect(screen.getByText(t.photos[2].caption)).toBeInTheDocument();
    expect(placeholderOf("hero-q")).toBe(`${t.tryWord}‘${t.photos[2].questions[0]}’`);
  });

  it("wraps from the first photo back to the last", async () => {
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    render(<PhotoSearch lang="en" t={t} />);
    await user.click(screen.getByRole("button", { name: t.prevPhoto })); // passport -> ward office
    await user.click(screen.getByRole("button", { name: t.prevPhoto })); // ward office -> street
    expect(screen.getByText(t.photos[2].caption)).toBeInTheDocument();
  });

  it("marks the current photo's dot as pressed and lets a dot pick a photo", async () => {
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    render(<PhotoSearch lang="en" t={t} />);
    expect(screen.getByRole("button", { name: t.photos[1].caption })).toHaveAttribute("aria-pressed", "true");
    await user.click(screen.getByRole("button", { name: t.photos[0].caption }));
    expect(screen.getByRole("button", { name: t.photos[0].caption })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: t.photos[1].caption })).toHaveAttribute("aria-pressed", "false");
  });

  it("asks the question in the visitor's language, trimmed and URL-encoded", async () => {
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    render(<PhotoSearch lang="ne" t={dictionary.ne.home} />);
    await user.type(document.getElementById("hero-q") as HTMLInputElement, "  राहदानी कसरी? ");
    await user.keyboard("{Enter}");
    expect(push).toHaveBeenCalledWith(`/ne/ask?q=${encodeURIComponent("राहदानी कसरी?")}`);
  });

  it("does not search for an empty question and puts the cursor in the box instead", async () => {
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    render(<PhotoSearch lang="en" t={t} />);
    await user.click(screen.getAllByRole("button", { name: t.ask })[0]);
    expect(push).not.toHaveBeenCalled();
    expect(document.getElementById("hero-q")).toHaveFocus();
  });

  it("stops a question longer than the API accepts", () => {
    render(<PhotoSearch lang="en" t={t} />);
    expect(document.getElementById("hero-q")).toHaveAttribute("maxlength", "2000");
  });

  describe("the bottom pill", () => {
    const pill = () => document.getElementById("dock-q")!.closest("[inert], div[class*='fixed']") as HTMLElement;

    it("is hidden and unreachable until the main search box has scrolled past", () => {
      render(<PhotoSearch lang="en" t={t} />);
      expect(pill()).toHaveAttribute("aria-hidden", "true");
      expect(pill()).toHaveAttribute("inert");
    });

    it("appears when the main search box has scrolled off the top", () => {
      render(<PhotoSearch lang="en" t={t} />);
      act(() => notify(scrolledPast));
      expect(pill()).toHaveAttribute("aria-hidden", "false");
      expect(pill()).not.toHaveAttribute("inert");
    });

    it("stays hidden while the main box is still below the screen", () => {
      render(<PhotoSearch lang="en" t={t} />);
      act(() => notify(stillBelow));
      expect(pill()).toHaveAttribute("aria-hidden", "true");
    });

    it("hides again when the main box is back on screen", () => {
      render(<PhotoSearch lang="en" t={t} />);
      act(() => notify(scrolledPast));
      act(() => notify(onScreen));
      expect(pill()).toHaveAttribute("aria-hidden", "true");
    });

    it("shares its text with the main search box", async () => {
      const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
      render(<PhotoSearch lang="en" t={t} />);
      act(() => notify(scrolledPast));
      await user.type(document.getElementById("dock-q") as HTMLInputElement, "passport");
      expect((document.getElementById("hero-q") as HTMLInputElement).value).toBe("passport");
    });
  });
});
