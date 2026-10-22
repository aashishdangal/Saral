import { describe, expect, it } from "vitest";
import { digits } from "./digits";

describe("digits", () => {
  it("writes Nepali numerals on Nepali pages", () => {
    expect(digits(1, "ne")).toBe("१");
    expect(digits(4, "ne")).toBe("४");
    expect(digits(0, "ne")).toBe("०");
    expect(digits(2026, "ne")).toBe("२०२६");
  });

  it("writes ordinary numerals on English pages", () => {
    expect(digits(1, "en")).toBe("1");
    expect(digits(2026, "en")).toBe("2026");
  });
});
