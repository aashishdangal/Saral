import { describe, expect, it } from "vitest";
import { dictionary, LANGS } from "./dictionary";

describe("dictionary", () => {
  it("has exactly the same keys in every language", () => {
    const [first, ...rest] = LANGS.map((l) => Object.keys(dictionary[l]).sort());
    for (const keys of rest) expect(keys).toEqual(first);
  });

  it("has no empty strings", () => {
    for (const lang of LANGS) {
      for (const [key, value] of Object.entries(dictionary[lang])) {
        expect(value.trim(), `${lang}.${key}`).not.toBe("");
      }
    }
  });

  it("writes the Nepali strings in Devanagari, apart from the Latin brand name", () => {
    const withoutBrand = dictionary.ne.strip.replace(/AI/g, "");
    expect(withoutBrand).toMatch(/[ऀ-ॿ]/);
    expect(dictionary.ne.greeting).toMatch(/^[ऀ-ॿ\s,]+$/);
  });
});
