"use client";

import { useEffect, useState } from "react";
import { askQuestion, type AskOutcome } from "@/api/client";

/** After this long without a reply we tell the visitor the service is probably waking up. */
export const SLOW_AFTER_MS = 6000;

export type AskState = { phase: "loading"; slow: boolean } | { phase: "done"; outcome: AskOutcome };

/**
 * Asks the API once per (question, attempt). Changing the question, or bumping `attempt` to retry,
 * cancels the request in flight and starts over. A late reply to a question the visitor has already
 * left is ignored, because the state it would write is keyed by the question and attempt it answers.
 */
export function useAsk(question: string, attempt: number): AskState {
  const key = `${attempt}:${question}`;
  const [result, setResult] = useState<{ key: string; outcome: AskOutcome } | null>(null);
  const [slowKey, setSlowKey] = useState<string | null>(null);

  useEffect(() => {
    if (!question) return;
    const controller = new AbortController();
    const timer = setTimeout(() => setSlowKey(key), SLOW_AFTER_MS);
    askQuestion(question, { signal: controller.signal }).then((outcome) => {
      if (!controller.signal.aborted) setResult({ key, outcome });
    });
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [question, key]);

  if (result?.key === key) return { phase: "done", outcome: result.outcome };
  return { phase: "loading", slow: slowKey === key };
}
