import { API_URL } from "./client";

/**
 * The body of POST /report. The endpoint does not exist in api/ yet (it is being written separately),
 * so this shape is hand-written. When it lands, replace these with the generated types in types.ts.
 */
export const REPORT_REASONS = ["wrong_fee", "wrong_documents", "outdated", "wrong_office", "other"] as const;
export type ReportReason = (typeof REPORT_REASONS)[number];

export const MAX_DETAILS = 2000;
export const REPORT_TIMEOUT_MS = 20_000;

export type ReportRequest = {
  reason: ReportReason;
  details: string;
  /** Left out when the visitor gave none. */
  email?: string;
  /** The address of the page being reported, e.g. "/ne/ask?q=...". Empty when reporting the site in general. */
  page: string;
  lang: "ne" | "en";
};

export type ReportOutcome =
  | { kind: "sent" }
  | { kind: "rate-limited"; retryAfterSeconds: number }
  | { kind: "unavailable" }
  | { kind: "timeout" }
  | { kind: "offline" }
  | { kind: "error" };

export async function submitReport(
  report: ReportRequest,
  options: { signal?: AbortSignal; timeoutMs?: number } = {},
): Promise<ReportOutcome> {
  const timeout = AbortSignal.timeout(options.timeoutMs ?? REPORT_TIMEOUT_MS);
  const signal = options.signal ? AbortSignal.any([options.signal, timeout]) : timeout;
  let response: Response;
  try {
    response = await fetch(`${API_URL}/report`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(report),
      signal,
    });
  } catch {
    return timeout.aborted && !options.signal?.aborted ? { kind: "timeout" } : { kind: "offline" };
  }
  if (response.ok) return { kind: "sent" };
  if (response.status === 429) {
    const body = (await response.json().catch(() => null)) as { retry_after_seconds?: unknown } | null;
    return {
      kind: "rate-limited",
      retryAfterSeconds: typeof body?.retry_after_seconds === "number" ? body.retry_after_seconds : 60,
    };
  }
  return response.status === 503 ? { kind: "unavailable" } : { kind: "error" };
}

/**
 * A "from" address given in a link must be a path on this site. Anything else (another site,
 * "//host", "javascript:") is dropped, so a crafted link cannot send a visitor elsewhere.
 */
export function safeFromPath(value: string | null | undefined): string {
  if (!value || value.length > 500) return "";
  return value.startsWith("/") && !value.startsWith("//") && !value.includes("\\") ? value : "";
}
