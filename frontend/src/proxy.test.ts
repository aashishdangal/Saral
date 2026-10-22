// @vitest-environment node
import { NextRequest } from "next/server";
import { describe, expect, it } from "vitest";
import { proxy } from "./proxy";

function req(path: string, headers: Record<string, string> = {}) {
  return new NextRequest(`http://localhost:3000${path}`, { headers });
}

describe("proxy", () => {
  it("sends a bare / to the browser's language", () => {
    const res = proxy(req("/", { "accept-language": "en-US,en;q=0.9" }));
    expect(res.status).toBe(307);
    expect(new URL(res.headers.get("location")!).pathname).toBe("/en");
  });

  it("falls back to Nepali when the browser language is unsupported", () => {
    const res = proxy(req("/", { "accept-language": "fr" }));
    expect(new URL(res.headers.get("location")!).pathname).toBe("/ne");
  });

  it("lets the saved choice beat the browser language", () => {
    const res = proxy(req("/", { "accept-language": "en", cookie: "saral-lang=ne" }));
    expect(new URL(res.headers.get("location")!).pathname).toBe("/ne");
  });

  it("keeps the rest of the path when adding a language", () => {
    const res = proxy(req("/report", { "accept-language": "en" }));
    expect(new URL(res.headers.get("location")!).pathname).toBe("/en/report");
  });

  it("marks the redirect as depending on language and cookie", () => {
    const res = proxy(req("/", {}));
    expect(res.headers.get("vary")).toContain("Accept-Language");
    expect(res.headers.get("vary")).toContain("Cookie");
  });

  it("lets a page that already has a language through", () => {
    const res = proxy(req("/en/report"));
    expect(res.status).toBe(200);
    expect(res.headers.get("location")).toBeNull();
  });

  it("never writes the language cookie, so background prefetches cannot flip the saved choice", () => {
    // The page for /en prefetches the /ne link. That request must not overwrite the cookie.
    for (const path of ["/ne", "/en", "/en/report", "/"]) {
      const res = proxy(req(path, { cookie: "saral-lang=en" }));
      expect(res.headers.get("set-cookie"), path).toBeNull();
    }
  });
});
