import { describe, expect, it } from "vitest";
import { dictionary, LANGS } from "./dictionary";

type Tree = string | readonly Tree[] | { readonly [key: string]: Tree };

/** A description of the structure of a value, ignoring the actual text. */
function structure(value: Tree): unknown {
  if (typeof value === "string") return "text";
  if (Array.isArray(value)) return (value as readonly Tree[]).map(structure);
  return Object.fromEntries(
    Object.entries(value as { [key: string]: Tree })
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([k, v]) => [k, structure(v)]),
  );
}

function strings(value: Tree, path: string, out: [string, string][] = []): [string, string][] {
  if (typeof value === "string") out.push([path, value]);
  else if (Array.isArray(value)) (value as readonly Tree[]).forEach((v, i) => strings(v, `${path}[${i}]`, out));
  else for (const [k, v] of Object.entries(value as { [key: string]: Tree })) strings(v, `${path}.${k}`, out);
  return out;
}

describe("dictionary", () => {
  it("has exactly the same structure in every language, including list lengths", () => {
    const [first, ...rest] = LANGS.map((l) => structure(dictionary[l] as unknown as Tree));
    for (const s of rest) expect(s).toEqual(first);
  });

  it("has no empty strings anywhere", () => {
    for (const lang of LANGS) {
      for (const [path, text] of strings(dictionary[lang] as unknown as Tree, lang)) {
        expect(text.trim(), path).not.toBe("");
      }
    }
  });

  it("writes the Nepali strings in Devanagari, apart from the Latin brand name", () => {
    const withoutBrand = dictionary.ne.strip.replace(/AI/g, "");
    expect(withoutBrand).toMatch(/[ऀ-ॿ]/);
    expect(dictionary.ne.greeting).toMatch(/^[ऀ-ॿ\s,]+$/);
  });

  it("gives every home photo three example questions in both languages", () => {
    for (const lang of LANGS) {
      for (const photo of dictionary[lang].home.photos) expect(photo.questions).toHaveLength(3);
    }
  });

  it("keeps example questions within the API's 2000-character limit", () => {
    for (const lang of LANGS) {
      for (const photo of dictionary[lang].home.photos) {
        for (const q of photo.questions) expect(q.length).toBeLessThanOrEqual(2000);
      }
    }
  });
});
