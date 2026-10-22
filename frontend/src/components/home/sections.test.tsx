import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { dictionary } from "@/i18n/dictionary";
import { HowItWorks } from "./HowItWorks";
import { WontDo } from "./WontDo";

describe("HowItWorks", () => {
  it("lists the four steps with Nepali numerals on a Nepali page", () => {
    render(<HowItWorks lang="ne" t={dictionary.ne.home} />);
    const items = within(screen.getByRole("list")).getAllByRole("listitem");
    expect(items).toHaveLength(4);
    expect(items[0]).toHaveTextContent("१");
    expect(items[3]).toHaveTextContent("४");
    expect(items[3]).toHaveTextContent(dictionary.ne.home.steps[3].title);
  });

  it("uses ordinary numerals on an English page", () => {
    render(<HowItWorks lang="en" t={dictionary.en.home} />);
    const items = within(screen.getByRole("list")).getAllByRole("listitem");
    expect(items[1]).toHaveTextContent("2");
    expect(items[1]).not.toHaveTextContent("२");
  });

  it("is a labelled section", () => {
    render(<HowItWorks lang="en" t={dictionary.en.home} />);
    expect(screen.getByRole("region", { name: dictionary.en.home.howH })).toBeInTheDocument();
  });
});

describe("WontDo", () => {
  it("lists every thing Saral won't do, each as a list item", () => {
    render(<WontDo t={dictionary.en.home} />);
    const items = within(screen.getByRole("list")).getAllByRole("listitem");
    expect(items.map((i) => i.textContent?.replace("×", ""))).toEqual([...dictionary.en.home.wonts]);
  });

  it("hides the decorative × from screen readers", () => {
    const { container } = render(<WontDo t={dictionary.en.home} />);
    for (const mark of container.querySelectorAll("span")) {
      if (mark.textContent === "×") expect(mark).toHaveAttribute("aria-hidden", "true");
    }
  });
});
