import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Mark } from "./Mark";

describe("Mark", () => {
  it("is an image with the accessible name it is given", () => {
    render(<Mark label="Saral AI danphe mark" />);
    expect(screen.getByRole("img", { name: "Saral AI danphe mark" })).toBeInTheDocument();
  });

  it("scales to the requested size", () => {
    render(<Mark label="logo" size={64} />);
    const svg = screen.getByRole("img", { name: "logo" });
    expect(svg).toHaveAttribute("width", "64");
    expect(svg).toHaveAttribute("height", "64");
  });

  it("takes its colours from theme variables, not fixed hex values", () => {
    const { container } = render(<Mark label="logo" />);
    expect(container.innerHTML).toContain("var(--primary)");
    expect(container.innerHTML).toContain("var(--mark)");
    // jsdom rewrites hex colours into rgb(...), so look for both forms
    expect(container.innerHTML).not.toMatch(/#[0-9a-fA-F]{3,8}\b|rgba?\(/);
  });
});
