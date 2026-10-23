import { render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { dictionary, LANGS } from "@/i18n/dictionary";

vi.mock("next/navigation", () => ({ usePathname: () => "/ne" }));
vi.mock("next-themes", () => ({ useTheme: () => ({ resolvedTheme: "light", setTheme: vi.fn() }) }));

import { SiteShell } from "./SiteShell";

describe.each(LANGS)("SiteShell (%s)", (lang) => {
  const t = dictionary[lang];
  const renderShell = () =>
    render(
      <SiteShell lang={lang} t={t}>
        <h1>page</h1>
      </SiteShell>,
    );

  it("puts the not-a-government-website strip inside a labelled landmark", () => {
    renderShell();
    const notice = screen.getByRole("complementary", { name: t.stripLabel });
    expect(notice).toHaveTextContent(t.strip);
  });

  it("names the logo link so that it contains the text a visitor can see", () => {
    renderShell();
    const home = screen.getByRole("link", { name: t.homeLink });
    // WCAG 2.5.3: someone who says what they see ("सरल AI") must be able to activate the link.
    expect(home.getAttribute("aria-label")).toContain("सरल AI");
    expect(home).toHaveAttribute("href", `/${lang}`);
  });

  it("starts with a skip link that targets the main content", () => {
    const { container } = renderShell();
    const first = container.querySelector("a");
    expect(first).toHaveTextContent(t.skipToContent);
    expect(first).toHaveAttribute("href", "#main");
    expect(container.querySelector("main#main")).not.toBeNull();
  });

  it("has a banner, a main area and a footer landmark", () => {
    renderShell();
    expect(screen.getByRole("banner")).toBeInTheDocument();
    expect(screen.getByRole("main")).toBeInTheDocument();
    expect(screen.getByRole("contentinfo")).toHaveTextContent(t.disclaimer);
  });

  it("puts a link to the report form in the footer", () => {
    renderShell();
    const link = within(screen.getByRole("contentinfo")).getByRole("link", { name: t.report.link });
    expect(link).toHaveAttribute("href", `/${lang}/report`);
  });
});
