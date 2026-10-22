import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

const setTheme = vi.fn();
let resolvedTheme: "light" | "dark" = "light";
vi.mock("next-themes", () => ({ useTheme: () => ({ resolvedTheme, setTheme }) }));

import { ThemeToggle } from "./ThemeToggle";

describe("ThemeToggle", () => {
  beforeEach(() => setTheme.mockClear());

  it("switches light to dark", async () => {
    resolvedTheme = "light";
    render(<ThemeToggle label="Switch theme" />);
    await userEvent.click(screen.getByRole("button", { name: "Switch theme" }));
    expect(setTheme).toHaveBeenCalledWith("dark");
  });

  it("switches dark to light", async () => {
    resolvedTheme = "dark";
    render(<ThemeToggle label="Switch theme" />);
    await userEvent.click(screen.getByRole("button", { name: "Switch theme" }));
    expect(setTheme).toHaveBeenCalledWith("light");
  });
});
