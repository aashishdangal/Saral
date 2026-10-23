import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { Service } from "@/content/services";
import { dictionary } from "@/i18n/dictionary";
import { ServicePage } from "./ServicePage";

const service: Service = {
  slug: "x",
  verifiedOn: "2026-03-01",
  sources: [{ url: "https://nepalpassport.gov.np/fees", collected: "2026-02-20", ne: "दस्तुर पृष्ठ", en: "Fee page" }],
  ne: { title: "राहदानी", office: "राहदानी विभाग", needs: ["एक", "दुई"], steps: ["पहिलो", "दोस्रो"], fees: [{ label: "साधारण", amount: "रू. १" }], where: "काठमाडौं" },
  en: { title: "Passport", office: "Department of Passports", needs: ["One", "Two"], steps: ["First", "Second"], fees: [{ label: "Regular", amount: "Rs. 1" }], where: "Kathmandu" },
};

const render_ = (s: Service, lang: "ne" | "en" = "en") =>
  render(<ServicePage lang={lang} t={dictionary[lang].service} service={s} reportLabel={dictionary[lang].report.link} />);

describe("ServicePage", () => {
  it("shows the verified badge with the date, and no draft notice, for a verified service", () => {
    render_(service);
    expect(screen.getByText(/Human-verified/)).toHaveTextContent("2026-03-01");
    expect(screen.queryByText(dictionary.en.service.draftH)).not.toBeInTheDocument();
  });

  it("shows a draft notice, and no verified badge, for an unverified service", () => {
    render_({ ...service, verifiedOn: null });
    expect(screen.getByRole("note")).toHaveTextContent(dictionary.en.service.draftH);
    expect(screen.queryByText(/Human-verified/)).not.toBeInTheDocument();
  });

  it("lists needs, numbered steps, fees and the place", () => {
    render_(service);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Passport");
    expect(screen.getAllByRole("listitem").map((li) => li.textContent)).toEqual(
      expect.arrayContaining(["✓One", "✓Two", "1First", "2Second", "RegularRs. 1"]),
    );
    expect(screen.getByText("Kathmandu")).toBeInTheDocument();
  });

  it("shows each source as a receipt with host, collection date and a safe external link", () => {
    render_(service);
    expect(screen.getByText("nepalpassport.gov.np")).toBeInTheDocument();
    expect(screen.getByText("2026-02-20")).toBeInTheDocument();
    const link = screen.getByRole("link", { name: /Open the source page/ });
    expect(link).toHaveAttribute("href", "https://nepalpassport.gov.np/fees");
    expect(link).toHaveAttribute("rel", expect.stringContaining("noopener"));
  });

  it("says plainly when a draft has no sources", () => {
    render_({ ...service, verifiedOn: null, sources: [] });
    expect(screen.getByText(dictionary.en.service.noSources)).toBeInTheDocument();
  });

  it("uses Nepali text and numerals on the Nepali page", () => {
    render_(service, "ne");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("राहदानी");
    expect(screen.getByText(/२०२६-०३-०१/)).toBeInTheDocument();
    expect(screen.getAllByRole("listitem").map((li) => li.textContent)).toContain("१पहिलो");
  });

  it("links to the ask page in the page's language", () => {
    render_(service, "ne");
    expect(screen.getByRole("link", { name: dictionary.ne.service.askLink })).toHaveAttribute("href", "/ne/ask");
  });
});
