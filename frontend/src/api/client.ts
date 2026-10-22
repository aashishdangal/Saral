import type { AskResponse, AskUnavailable, Source } from "./types";

/** Where the API lives. Set NEXT_PUBLIC_API_URL for any deployment; the default is the local dev server. */
export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/+$/, "");

/** A cold-started free-tier API can take most of a minute to wake up, so give it room. */
export const ASK_TIMEOUT_MS = 60_000;

/**
 * Every way asking can end, as one value the page can switch on. Messages shown to the citizen come
 * from the dictionary (so they are in the page's language), never from the server's `detail`.
 */
export type AskOutcome =
  | { kind: "answered"; data: AskResponse }
  | { kind: "abstained"; data: AskResponse }
  | { kind: "rate-limited"; retryAfterSeconds: number; helpLinks: Source[] }
  | { kind: "unavailable" } // 503: database or assistant down, retryable
  | { kind: "timeout" } // no reply within ASK_TIMEOUT_MS
  | { kind: "offline" } // the request never reached the API
  | { kind: "error" }; // 400/422/500, or a reply we cannot read

const DEFAULT_RETRY_SECONDS = 60;

function isAskResponse(body: unknown): body is AskResponse {
  const b = body as Partial<AskResponse> | null;
  return (
    !!b &&
    (b.status === "answered" || b.status === "abstained") &&
    Array.isArray(b.claims) &&
    Array.isArray(b.sources) &&
    Array.isArray(b.help_links)
  );
}

export async function askQuestion(
  question: string,
  options: { signal?: AbortSignal; timeoutMs?: number } = {},
): Promise<AskOutcome> {
  const timeout = AbortSignal.timeout(options.timeoutMs ?? ASK_TIMEOUT_MS);
  const signal = options.signal ? AbortSignal.any([options.signal, timeout]) : timeout;

  let response: Response;
  try {
    response = await fetch(`${API_URL}/ask`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
      signal,
    });
  } catch {
    // The caller cancelling is its own business; only our own timer means "timeout".
    return timeout.aborted && !options.signal?.aborted ? { kind: "timeout" } : { kind: "offline" };
  }

  let body: unknown;
  try {
    body = await response.json();
  } catch {
    return response.status === 503 ? { kind: "unavailable" } : { kind: "error" };
  }

  if (response.ok) {
    if (!isAskResponse(body)) return { kind: "error" };
    return body.status === "answered" ? { kind: "answered", data: body } : { kind: "abstained", data: body };
  }
  if (response.status === 429) {
    const b = body as Partial<AskUnavailable>;
    return {
      kind: "rate-limited",
      retryAfterSeconds: typeof b.retry_after_seconds === "number" ? b.retry_after_seconds : DEFAULT_RETRY_SECONDS,
      helpLinks: Array.isArray(b.help_links) ? b.help_links : [],
    };
  }
  if (response.status === 503) return { kind: "unavailable" };
  return { kind: "error" };
}
