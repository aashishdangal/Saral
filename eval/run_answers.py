r"""Run the 21 smoke questions through the full answer pipeline (step 016b-2).

Every report row records the retrieval `mode` and `k` it was made with, so the judge
(eval.judge_answers) can re-retrieve the same way. 016b ran the default (vector); step 017b-7
ran `--mode alias --out eval/reports/017b7-answers.jsonl`.

    python -m eval.run_answers --dry-run          # builds prompts, makes NO model call
    python -m eval.run_answers --ids q01,q21      # spends real model calls
    python -m eval.run_answers --delay 5          # the full 21, spaced to fit the free tier

One AnswerCache and one provider serve the whole run, so a re-run costs only the questions
that have not been served before. The JSONL report is what 016c scores.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

from rag.answer import PROMPT_VERSION, PROMPT_VERSIONS, build_prompt
from rag.answer_cache import AnswerCache
from rag.ask import MODES, answer_question, cited_sources, normalise_question, retrieve, source_dict
from rag.language import classify_query_language
from rag.llm import LLMConfig, LLMError, get_client, temperature_from_env
from rag.search import check_k

ROOT = Path(__file__).resolve().parent.parent
QUESTIONS_PATH = ROOT / "eval" / "questions" / "smoke.jsonl"
DEFAULT_OUT = ROOT / "eval" / "reports" / "016b-answers.jsonl"


def load_questions(path: Path) -> list[dict]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def _base_record(q: dict, mode: str, k: int, prompt_version: str = PROMPT_VERSION,
                 temperature: float = 0.0) -> dict:
    return {
        "temperature": temperature,  # the value actually used for this run
        "id": q["id"],
        "question": q["question"],
        "labelled_lang": q["lang"],
        "expect": q["expect"],
        "prompt_version": prompt_version,  # the version actually used, not the module default
        "mode": mode,
        "k": k,
    }


# Each "unavailable" costs about 14 s of retry backoff, so running all 21 questions into a
# spent quota is five minutes spent learning one fact. Stop after this many in a row.
STOP_AFTER_UNAVAILABLE = 3


class ThrottledProvider:
    """Wait `delay_s` before every live request except the first.

    Why wrap the provider rather than sleep between questions: only a real request costs quota.
    An answer-cache hit or a dry run never reaches generate(), so it never waits. The free tier
    allows about 15 requests a minute, i.e. one every 4 s; --delay 5 keeps a 21-question run
    inside that. (An unthrottled run sent 18 calls in ~40 s and was rate limited.) A retry inside
    RetryingProvider is also a request, so it is spaced too."""

    def __init__(self, provider, delay_s: float, sleep=time.sleep):
        self._provider, self._delay, self._sleep = provider, delay_s, sleep
        self._first = True

    def generate(self, prompt):
        if not self._first and self._delay > 0:
            self._sleep(self._delay)
        self._first = False
        return self._provider.generate(prompt)


def skipped_record(q: dict, mode: str, k: int, prompt_version: str = PROMPT_VERSION,
                   temperature: float = 0.0) -> dict:
    rec = _base_record(q, mode, k, prompt_version, temperature)
    rec.update(classified_lang=None, status="skipped", from_cache=False, n_claims=0,
               problem_codes=[], problem_details=[], reason="batch stopped after repeated quota exhaustion", model="",
               latency_ms=None, claims=[], sources=[])
    return rec


def run_one(q: dict, *, k: int, mode: str, target: str, provider, cache,
            prompt_version: str = PROMPT_VERSION, temperature: float = 0.0) -> dict:
    """Run one question and return its report record. A raise is recorded as the exception TYPE
    only: the message of an SDK error can echo the request (the question and the retrieved
    chunks), and this report is a file that outlives the run."""
    rec = _base_record(q, mode, k, prompt_version, temperature)
    try:
        hits = retrieve(normalise_question(q["question"]), k=k, mode=mode, target=target)
        res = answer_question(q["question"], k=k, mode=mode, target=target, hits=hits,
                              provider=provider, cache=cache, prompt_version=prompt_version)
    except Exception as exc:  # noqa: BLE001 - a batch must survive any one question failing
        rec.update(classified_lang=None, status="error", error_type=type(exc).__name__,
                   from_cache=False, n_claims=0, problem_codes=[], problem_details=[], reason="", model="",
                   latency_ms=None, claims=[], sources=[])
        if isinstance(exc, LLMError):
            # err.kind.value is a fixed enum string, never free text, so it is safe to write.
            # Do NOT add str(exc) next to it: the message chain can echo the request.
            rec["error_kind"] = exc.kind.value
        return rec
    claims = (res.decision.answer or {}).get("claims", []) if res.status == "answered" else []
    rec.update(
        classified_lang=res.lang.value,
        status=res.status,
        from_cache=res.from_cache,
        n_claims=len(claims),
        problem_codes=[p.rule for p in res.decision.problems],
        problem_details=[p.detail for p in res.decision.problems],
        reason=res.decision.reason,
        model=res.model,
        latency_ms=res.latency_ms,
        attempts=res.attempts,  # 2 = a repair call was made (017l)
        first_problem_codes=res.first_problem_codes,
        claims=[{"text": c["text"], "source_ids": c["source_ids"], "span": c["span"]} for c in claims],
        sources=[source_dict(i, h) for i, h in cited_sources(res)],
        # ALL k hits in retrieval rank order (source_id = rank). `sources` is empty for a rejected
        # answer, so without this a rejection could not be judged without re-running the model
        # (016c). A new key at the end: existing keys and their order are untouched.
        retrieved=[source_dict(i, h) for i, h in enumerate(res.hits, start=1)],
    )
    # Only for a validation failure (non-empty problems); a clean model abstention would just
    # duplicate `reason`. This is model output about PUBLIC chunks for PUBLIC eval questions, so
    # storing it is fine here. It must NOT be extended to a citizen's question in 018's API logs.
    if res.decision.problems and res.raw_text is not None:
        rec["rejected_raw"] = res.raw_text
    return rec


def dry_run_one(q: dict, *, k: int, mode: str, target: str,
                prompt_version: str = PROMPT_VERSION) -> str:
    """Retrieve and build the prompt, then stop: proves the plumbing without spending a call."""
    question = normalise_question(q["question"])
    hits = retrieve(question, k=k, mode=mode, target=target)
    prompt = build_prompt(question, hits, classify_query_language(question), prompt_version)
    return f"{q['id']}: {len(hits)} hits, prompt {len(prompt)} chars (no call made)"


def summarise(records: list[dict]) -> str:
    lines = []
    for r in records:
        extra = f" error={r['error_type']}" if r["status"] == "error" else ""
        codes = f" problems={','.join(r['problem_codes'])}" if r["problem_codes"] else ""
        cached = " [cache]" if r["from_cache"] else ""
        lines.append(f"{r['id']} {r['status']}{cached} claims={r['n_claims']}{codes}{extra}")
    status = Counter(r["status"] for r in records)
    lines.append("")
    lines.append("answered={} abstained={} unavailable={} error={} skipped={}".format(
        status["answered"], status["abstained"], status["unavailable"], status["error"],
        status["skipped"]))
    histogram = Counter(c for r in records for c in r["problem_codes"])
    lines.append("problem codes: " + (", ".join(f"{c}={n}" for c, n in sorted(histogram.items())) or "none"))
    # Only questions that were actually classified; an errored one has no classification.
    mismatches = sum(1 for r in records if r["classified_lang"] not in (None, r["labelled_lang"]))
    lines.append(f"classified_lang != labelled_lang: {mismatches}")
    return "\n".join(lines)


def main(argv: list[str] | None = None, *, provider=None, cache=None, sleep=time.sleep) -> int:
    parser = argparse.ArgumentParser(prog="python -m eval.run_answers", description=__doc__.splitlines()[0])
    parser.add_argument("--ids", help="comma-separated question ids, e.g. q01,q21")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--k", type=int, default=5)
    parser.add_argument("--mode", choices=list(MODES), default="vector")
    parser.add_argument("--target", choices=["local", "hosted"], default="local")
    parser.add_argument("--delay", type=float, default=0.0,
                        help="seconds to wait before each live model call (not the first)")
    parser.add_argument("--prompt-version", choices=list(PROMPT_VERSIONS), default=PROMPT_VERSION)
    parser.add_argument("--no-cache", action="store_true",
                        help="neither read nor write the answer cache: every question is a live call")
    parser.add_argument("--dry-run", action="store_true", help="build prompts only; make no model call")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--questions", type=Path, default=QUESTIONS_PATH, help="override the question file")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        check_k(args.k)
    except ValueError as exc:
        parser.error(str(exc))
    if args.delay < 0:
        parser.error("--delay must not be negative")

    questions = load_questions(args.questions)
    if args.ids:
        wanted = {s.strip() for s in args.ids.split(",") if s.strip()}
        questions = [q for q in questions if q["id"] in wanted]
    if args.limit is not None:
        questions = questions[: args.limit]
    if not questions:
        print("error: no questions selected.", file=sys.stderr)
        return 1

    if args.dry_run:
        for q in questions:
            try:
                print(dry_run_one(q, k=args.k, mode=args.mode, target=args.target,
                                  prompt_version=args.prompt_version))
            except Exception as exc:  # noqa: BLE001 - type only, as in run_one
                print(f"{q['id']}: error={type(exc).__name__}")
        return 0

    # One config read gives both the client and the cache key the SAME temperature. With an
    # injected provider (tests) the config may be absent, so fall back to the env value alone.
    try:
        config = None if provider is not None else LLMConfig.from_env()
        temperature = config.temperature if config else temperature_from_env()
    except LLMError as err:  # kind and fix only, never the chained cause (see rag.ask.main)
        print(f"error: {err.kind.value}: {err.fix}", file=sys.stderr)
        return 1

    # --no-cache: no AnswerCache is created at all (answer_question accepts cache=None).
    own_cache = cache is None and not args.no_cache
    if args.no_cache:
        cache = None
    elif cache is None:
        cache = AnswerCache(prompt_version=args.prompt_version, temperature=temperature)
    try:
        try:
            provider = provider or get_client(config)  # one client for the whole run
        except LLMError as err:
            print(f"error: {err.kind.value}: {err.fix}", file=sys.stderr)
            return 1
        provider = ThrottledProvider(provider, args.delay, sleep)
        records = []
        streak = 0
        for n, q in enumerate(questions):
            rec = run_one(q, k=args.k, mode=args.mode, target=args.target, provider=provider, cache=cache,
                          prompt_version=args.prompt_version, temperature=temperature)
            records.append(rec)
            streak = streak + 1 if rec["status"] == "unavailable" else 0
            if streak >= STOP_AFTER_UNAVAILABLE:
                # Keep one row per question: the rest are recorded, not silently dropped.
                records.extend(skipped_record(s, args.mode, args.k, args.prompt_version, temperature) for s in questions[n + 1:])
                break
    finally:
        if own_cache:
            cache.close()

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(summarise(records))
    print(f"\nreport: {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
