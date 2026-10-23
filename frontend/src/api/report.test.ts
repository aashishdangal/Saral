import { afterEach, describe, expect, it, vi } from "vitest";
import { safeFromPath, submitReport, type ReportRequest } from "./report";

const report: ReportRequest = { reason: "wrong_fee", details: "d", page: "/ne/ask?q=x", lang: "ne" };
const reply = (status: number, body: unknown = {}) =>
  vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status }));

afterEach(() => vi.unstubAllGlobals());

describe("submitReport", () => {
  it("posts the report as JSON to /report", async () => {
    const f = reply(201);
    vi.stubGlobal("fetch", f);
    expect(await submitReport(report)).toEqual({ kind: "sent" });
    const [url, init] = f.mock.calls[0];
    expect(String(url)).toMatch(/\/report$/);
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body)).toEqual(report);
  });

  it("maps 429 with and without a delay", async () => {
    vi.stubGlobal("fetch", reply(429, { retry_after_seconds: 30 }));
    expect(await submitReport(report)).toEqual({ kind: "rate-limited", retryAfterSeconds: 30 });
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("nope", { status: 429 })));
    expect(await submitReport(report)).toEqual({ kind: "rate-limited", retryAfterSeconds: 60 });
  });

  it("maps 503, other failures, network loss and a timer to their kinds", async () => {
    vi.stubGlobal("fetch", reply(503));
    expect((await submitReport(report)).kind).toBe("unavailable");
    vi.stubGlobal("fetch", reply(422));
    expect((await submitReport(report)).kind).toBe("error");
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("x")));
    expect((await submitReport(report)).kind).toBe("offline");
    vi.stubGlobal(
      "fetch",
      vi.fn((_u: string, init: RequestInit) => new Promise((_r, rej) => init.signal!.addEventListener("abort", () => rej(new DOMException("x", "AbortError"))))),
    );
    expect((await submitReport(report, { timeoutMs: 20 })).kind).toBe("timeout");
  });
});

describe("safeFromPath", () => {
  it("keeps paths on this site", () => {
    expect(safeFromPath("/ne/ask?q=a%20b")).toBe("/ne/ask?q=a%20b");
  });
  it.each(["https://evil.example", "//evil.example", "javascript:alert(1)", "/\\evil.example", "", null, undefined, "/" + "a".repeat(600)])(
    "drops %s",
    (v) => expect(safeFromPath(v as string)).toBe(""),
  );
});
