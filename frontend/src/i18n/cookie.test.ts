import { beforeEach, describe, expect, it } from "vitest";
import { saveLang } from "./cookie";
import { LANG_COOKIE, pickLang } from "./negotiate";

function readCookie(name: string): string | undefined {
  return document.cookie
    .split("; ")
    .find((c) => c.startsWith(name + "="))
    ?.split("=")[1];
}

describe("saveLang", () => {
  beforeEach(() => {
    document.cookie = `${LANG_COOKIE}=; Max-Age=0; Path=/`;
  });

  it("stores the chosen language", () => {
    saveLang("en");
    expect(readCookie(LANG_COOKIE)).toBe("en");
  });

  it("replaces an earlier choice", () => {
    saveLang("en");
    saveLang("ne");
    expect(readCookie(LANG_COOKIE)).toBe("ne");
  });

  it("writes a value the proxy understands", () => {
    saveLang("en");
    expect(pickLang({ cookie: readCookie(LANG_COOKIE), acceptLanguage: "ne" })).toBe("en");
  });
});
