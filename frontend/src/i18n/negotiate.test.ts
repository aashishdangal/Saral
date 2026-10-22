import { describe, expect, it } from "vitest";
import { parseAcceptLanguage, pickLang } from "./negotiate";

describe("parseAcceptLanguage", () => {
  it("returns null when there is no header or no supported language", () => {
    expect(parseAcceptLanguage(null)).toBeNull();
    expect(parseAcceptLanguage("")).toBeNull();
    expect(parseAcceptLanguage("fr-FR,de;q=0.8")).toBeNull();
  });

  it("matches on the language part and ignores the region", () => {
    expect(parseAcceptLanguage("en-US")).toBe("en");
    expect(parseAcceptLanguage("ne-NP")).toBe("ne");
  });

  it("prefers the higher weight, whatever the order", () => {
    expect(parseAcceptLanguage("en;q=0.5,ne;q=0.9")).toBe("ne");
    expect(parseAcceptLanguage("ne;q=0.4,en-GB,fr;q=0.2")).toBe("en");
  });

  it("ignores languages weighted zero and tolerates junk weights", () => {
    expect(parseAcceptLanguage("en;q=0,ne;q=0.1")).toBe("ne");
    expect(parseAcceptLanguage("en;q=banana")).toBeNull();
  });
});

describe("pickLang", () => {
  it("lets a saved choice beat the browser language", () => {
    expect(pickLang({ cookie: "ne", acceptLanguage: "en-US,en;q=0.9" })).toBe("ne");
    expect(pickLang({ cookie: "en", acceptLanguage: "ne" })).toBe("en");
  });

  it("ignores a cookie that is not a supported language", () => {
    expect(pickLang({ cookie: "fr", acceptLanguage: "en" })).toBe("en");
  });

  it("falls back to the browser language, then to Nepali", () => {
    expect(pickLang({ acceptLanguage: "en-US" })).toBe("en");
    expect(pickLang({ acceptLanguage: "fr" })).toBe("ne");
    expect(pickLang({})).toBe("ne");
  });
});
