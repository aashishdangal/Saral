import { API_URL } from "./client";
import type { ReportRequest } from "./types";

// The body shape comes from api/models.py (generated types.ts), so a change there fails tsc here.
export type { ReportRequest };
export type ReportReason = ReportRequest["reason"];

/** Runtime list for the form. `satisfies` makes a reason added to or removed from the API a type error. */
export const REPORT_REASONS = ["wrong_fee", "wrong_documents", "outdated", "wrong_office", "other"] as const satisfies readonly ReportReason[];
// The other direction, type-only (emits no runtime code): a reason the API has but the list lacks
// makes `Assert<false>` fail tsc.
type Assert<T extends true> = T;
export type AllReasonsListed = Assert<ReportReason extends (typeof REPORT_REASONS)[number] ? true : false>;

export const MAX_DETAILS = 2000;
export const REPORT_TIMEOUT_MS = 20_000;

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
