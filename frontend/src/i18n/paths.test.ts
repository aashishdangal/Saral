import { describe, expect, it } from "vitest";
import { localizedPath, stripLang, switchLangPath } from "./paths";

describe("stripLang", () => {
  it("splits a language prefix from the rest", () => {
    expect(stripLang("/en/service/passport")).toEqual({ lang: "en", rest: "/service/passport" });
    expect(stripLang("/ne")).toEqual({ lang: "ne", rest: "" });
    expect(stripLang("/ne/")).toEqual({ lang: "ne", rest: "/" });
  });

  it("does not mistake a longer first segment for a language", () => {
    expect(stripLang("/nepal")).toEqual({ lang: null, rest: "/nepal" });
    expect(stripLang("/english/x")).toEqual({ lang: null, rest: "/english/x" });
  });

  it("treats the root as having no language", () => {
    expect(stripLang("/")).toEqual({ lang: null, rest: "" });
  });
});

describe("switchLangPath", () => {
  it("keeps the rest of the path", () => {
    expect(switchLangPath("/ne/report", "en")).toBe("/en/report");
    expect(switchLangPath("/en", "ne")).toBe("/ne");
  });
});

describe("localizedPath", () => {
  it("builds a path inside a language", () => {
    expect(localizedPath("ne")).toBe("/ne");
    expect(localizedPath("en", "/report")).toBe("/en/report");
    expect(localizedPath("en", "/")).toBe("/en");
  });
});
