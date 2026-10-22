import { afterEach, describe, expect, it, vi } from "vitest";
import { askQuestion } from "./client";
import type { AskResponse } from "./types";

const answered: AskResponse = {
  question: "q",
  lang: "ne",
  status: "answered",
  from_cache: false,
  reason: "",
  claims: [{ text: "x", source_ids: [1] }],
  sources: [],
  help_links: [],
};

function reply(status: number, body: unknown) {
  return vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status }));
}

afterEach(() => vi.unstubAllGlobals());

describe("askQuestion", () => {
  it("posts the question as JSON to /ask", async () => {
    const fetchMock = reply(200, answered);
    vi.stubGlobal("fetch", fetchMock);
    await askQuestion("राहदानी?");
    const [url, init] = fetchMock.mock.calls[0];
    expect(String(url)).toMatch(/\/ask$/);
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body)).toEqual({ question: "राहदानी?" });
  });

  it("returns answered and abstained by the response status field", async () => {
    vi.stubGlobal("fetch", reply(200, answered));
    expect((await askQuestion("q")).kind).toBe("answered");
    vi.stubGlobal("fetch", reply(200, { ...answered, status: "abstained", claims: [] }));
    expect((await askQuestion("q")).kind).toBe("abstained");
  });

  it("treats a 200 with an unreadable body as an error, not an answer", async () => {
    vi.stubGlobal("fetch", reply(200, { status: "answered" }));
    expect((await askQuestion("q")).kind).toBe("error");
    vi.stubGlobal("fetch", reply(200, { ...answered, status: "weird" }));
    expect((await askQuestion("q")).kind).toBe("error");
  });

  it("maps 429 to rate-limited with the retry delay and help links", async () => {
    const link = { source_id: 1, source_url: "https://x.gov.np", office_name: "o", title: null, chunk_index: 0, crawl_date: "2026-01-01" };
    vi.stubGlobal("fetch", reply(429, { detail: "slow", retry_after_seconds: 60, help_links: [link] }));
    expect(await askQuestion("q")).toEqual({ kind: "rate-limited", retryAfterSeconds: 60, helpLinks: [link] });
  });

  it("falls back to 60 seconds when a 429 omits the delay", async () => {
    vi.stubGlobal("fetch", reply(429, { detail: "slow" }));
    expect(await askQuestion("q")).toEqual({ kind: "rate-limited", retryAfterSeconds: 60, helpLinks: [] });
  });

  it("maps 503 to unavailable, even with an unreadable body", async () => {
    vi.stubGlobal("fetch", reply(503, { detail: "down" }));
    expect((await askQuestion("q")).kind).toBe("unavailable");
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("<html>", { status: 503 })));
    expect((await askQuestion("q")).kind).toBe("unavailable");
  });

  it.each([400, 422, 500])("maps %i to error", async (status) => {
    vi.stubGlobal("fetch", reply(status, { detail: "no" }));
    expect((await askQuestion("q")).kind).toBe("error");
  });

  it("maps a network failure to offline", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    expect((await askQuestion("q")).kind).toBe("offline");
  });

  it("maps our own timer firing to timeout", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((_url: string, init: RequestInit) => new Promise((_res, rej) => init.signal!.addEventListener("abort", () => rej(new DOMException("x", "AbortError"))))),
    );
    expect((await askQuestion("q", { timeoutMs: 20 })).kind).toBe("timeout");
  });

  it("does not call a caller's cancel a timeout", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((_url: string, init: RequestInit) => new Promise((_res, rej) => init.signal!.addEventListener("abort", () => rej(new DOMException("x", "AbortError"))))),
    );
    const controller = new AbortController();
    const pending = askQuestion("q", { signal: controller.signal });
    controller.abort();
    expect((await pending).kind).toBe("offline");
  });
});
