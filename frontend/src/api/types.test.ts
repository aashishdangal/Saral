import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

const read = (name: string) => readFileSync(fileURLToPath(new URL(name, import.meta.url)), "utf8");

describe("generated API types", () => {
  const schema = JSON.parse(read("../../api-schema.json")) as { $defs: Record<string, unknown> };
  const types = read("./types.ts");

  it("declare every model in api-schema.json", () => {
    for (const name of Object.keys(schema.$defs)) {
      expect(types, `${name} is missing: run npm run gen:api`).toMatch(
        new RegExp(`export interface ${name}\\b`),
      );
    }
  });

  it("keep the fields the UI depends on", () => {
    expect(types).toMatch(/export interface AskResponse[\s\S]*?claims: Claims;[\s\S]*?status: Status;[\s\S]*?\}/);
    expect(types).toMatch(/export interface AskUnavailable[\s\S]*?retry_after_seconds: RetryAfterSeconds;[\s\S]*?\}/);
    expect(types).toMatch(/export interface Source[\s\S]*?crawl_date: CrawlDate;[\s\S]*?\}/);
  });

  it("carry the do-not-edit banner", () => {
    expect(types.startsWith("/* Generated from api/models.py")).toBe(true);
  });
});
