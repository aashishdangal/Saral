import { describe, expect, it } from "vitest";
import { LANGS } from "@/i18n/dictionary";
import { getService, isVerified, serviceSlugs, TODO_MARKER, type Service } from "./services";

const all = serviceSlugs().map((s) => getService(s)!);

describe("service content", () => {
  it("has unique slugs and finds a service by slug", () => {
    expect(new Set(serviceSlugs()).size).toBe(serviceSlugs().length);
    expect(getService("passport")?.slug).toBe("passport");
    expect(getService("nope")).toBeUndefined();
  });

  it.each(all.map((s) => [s.slug, s] as [string, Service]))("%s: both languages have the same shape", (_slug, s) => {
    const [a, b] = LANGS.map((l) => s[l]);
    expect(a.needs).toHaveLength(b.needs.length);
    expect(a.steps).toHaveLength(b.steps.length);
    expect(a.fees).toHaveLength(b.fees.length);
    for (const l of LANGS) {
      expect(s[l].title.trim()).not.toBe("");
      expect(s[l].office.trim()).not.toBe("");
    }
  });

  it.each(all.map((s) => [s.slug, s] as [string, Service]))(
    "%s: a page may only be marked verified when it has no gaps and has sources",
    (_slug, s) => {
      if (!isVerified(s)) return;
      expect(JSON.stringify(s)).not.toContain(TODO_MARKER);
      expect(s.sources.length).toBeGreaterThan(0);
      expect(s.verifiedOn).toMatch(/^\d{4}-\d{2}-\d{2}$/);
    },
  );

  it("treats the guard as real: a verified page with a gap would be caught", () => {
    const bad = { ...all[0], verifiedOn: "2026-01-01" } as Service;
    expect(JSON.stringify(bad)).toContain(TODO_MARKER);
  });
});
