import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { MouseEvent, ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";

let pathname = "/ne/report";
vi.mock("next/navigation", () => ({ usePathname: () => pathname }));
// A plain anchor that still runs onClick but does not navigate, so jsdom has nowhere to go.
vi.mock("next/link", () => ({
  default: ({ onClick, children, ...rest }: { onClick?: (e: MouseEvent) => void; children: ReactNode }) => (
    <a
      {...rest}
      onClick={(e) => {
        onClick?.(e);
        e.preventDefault();
      }}
    >
      {children}
    </a>
  ),
}));

import { LanguageToggle } from "./LanguageToggle";

describe("LanguageToggle", () => {
  it("links to the same page in each language", () => {
    pathname = "/ne/report";
    render(<LanguageToggle lang="ne" label="Language" />);
    expect(screen.getByRole("link", { name: "नेपाली" })).toHaveAttribute("href", "/ne/report");
    expect(screen.getByRole("link", { name: "English" })).toHaveAttribute("href", "/en/report");
  });

  it("marks only the current language as current", () => {
    pathname = "/en";
    render(<LanguageToggle lang="en" label="Language" />);
    expect(screen.getByRole("link", { name: "English" })).toHaveAttribute("aria-current", "true");
    expect(screen.getByRole("link", { name: "नेपाली" })).not.toHaveAttribute("aria-current");
  });

  it("labels each link with its own language for screen readers", () => {
    pathname = "/ne";
    render(<LanguageToggle lang="ne" label="Language" />);
    expect(screen.getByRole("link", { name: "English" })).toHaveAttribute("lang", "en");
    expect(screen.getByRole("link", { name: "नेपाली" })).toHaveAttribute("lang", "ne");
  });

  it("is a labelled group", () => {
    render(<LanguageToggle lang="ne" label="Language" />);
    expect(screen.getByRole("group", { name: "Language" })).toBeInTheDocument();
  });

  it("saves the choice when a language is clicked", async () => {
    pathname = "/ne";
    document.cookie = "saral-lang=; Max-Age=0; Path=/";
    render(<LanguageToggle lang="ne" label="Language" />);
    await userEvent.click(screen.getByRole("link", { name: "English" }));
    expect(document.cookie).toContain("saral-lang=en");
  });
});
