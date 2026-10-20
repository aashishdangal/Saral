r"""Retrieval baseline runner (step 014b).

    python -m eval.run_retrieval --k 5

Runs every question in eval/questions/smoke.jsonl through vector search twice (HNSW index and
exact scan), measures how much the index loses, and writes a worksheet for a human to judge
relevance. It measures what a machine can; a person fills in the `- verdict:` lines.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from rag.search import (
    KEYWORD_INDEX,
    QUERY_CACHE_PATH,
    SEARCH_SQL,
    Hit,
    _connect,
    _excerpt,
    _needs_backend,
    check_k,
    chunks_table_is_empty,
    embed_query,
    explain_keyword,
    keyword_search,
    set_exact_mode,
    vector_search,
)

ROOT = Path(__file__).resolve().parent
DEFAULT_QUESTIONS = ROOT / "questions" / "smoke.jsonl"
DEFAULT_OUT = ROOT / "reports" / "014b-baseline.md"
REQUIRED = ("id", "question", "lang", "service", "expect", "expected_url_substrings")
LANGS = {"ne", "rn", "en"}
EXPECTS = {"answerable", "thin", "not-in-corpus"}
HNSW_PLAN_MARK = "Index Scan using idx_chunks_embedding_hnsw"
EXCERPT_CHARS = 200


# --- question file ----------------------------------------------------------------------
def validate_questions(rows: list[dict]) -> list[dict]:
    """Refuse the whole run on any problem: a skipped row would silently shrink the baseline."""
    seen: set[str] = set()
    for n, row in enumerate(rows, 1):
        where = f"row {n}"
        missing = [f for f in REQUIRED if f not in row]
        if missing:
            raise ValueError(f"{where}: missing field(s) {missing}")
        where = f"row {n} ({row['id']})"
        if row["id"] in seen:
            raise ValueError(f"{where}: duplicate id")
        seen.add(row["id"])
        if row["lang"] not in LANGS:
            raise ValueError(f"{where}: lang {row['lang']!r} not in {sorted(LANGS)}")
        if row["expect"] not in EXPECTS:
            raise ValueError(f"{where}: expect {row['expect']!r} not in {sorted(EXPECTS)}")
        if not isinstance(row["expected_url_substrings"], list):
            raise TypeError(f"{where}: expected_url_substrings must be a list")
        # 008b's rule: a NUL byte is proof that a character was lost upstream.
        strings = [v for v in row.values() if isinstance(v, str)]
        strings += [s for s in row["expected_url_substrings"] if isinstance(s, str)]
        if any("\x00" in s for s in strings):
            raise ValueError(f"{where}: contains a NUL character")
    return rows


def load_questions(path: Path) -> list[dict]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return validate_questions([json.loads(line) for line in lines if line.strip()])


# --- metrics ----------------------------------------------------------------------------
def recall_at_k(approx_ids: list[int], exact_ids: list[int], k: int) -> float:
    """Share of the true top-k that the index also returned, matched on chunk id."""
    return len(set(approx_ids[:k]) & set(exact_ids[:k])) / k


def distinct_documents(hits: list[Hit]) -> int:
    # documents.source_url is UNIQUE, so distinct URLs == distinct documents.
    return len({h.source_url for h in hits})


def hit_at_k(hits: list[Hit], substrings: list[str]) -> bool | None:
    """None = unjudged (no expected substrings yet), else did any appear in any source_url."""
    if not substrings:
        return None
    return any(sub in h.source_url for sub in substrings for h in hits)


def check_exact_plan(plan: str) -> None:
    """Refuse to trust the 'exact' path unless the plan really scans the whole table.

    If the planner quietly used the HNSW index, the 'exact' answer would come from the index
    itself, recall would be measured against itself and read 100% every time: a tautology
    that looks like a good result. So we check the plan, not our own intentions. The index
    mark wins over a Seq Scan line: a plan mentioning both still used the index somewhere."""
    if HNSW_PLAN_MARK in plan:
        raise RuntimeError(f"exact path used the HNSW index; recall would be meaningless:\n{plan}")
    if "Seq Scan" not in plan:
        raise RuntimeError(f"exact path shows no sequential scan; cannot trust it:\n{plan}")


def check_approx_plan(plan: str) -> None:
    """The mirror guard. A metric that can read 100% must prove its two sides really differ,
    and that means checking BOTH plans. If the HNSW index were dropped, or the planner
    stopped choosing it, the 'approximate' path would also seq-scan, the exact-side guard
    would still pass, and recall would be 100% as a tautology again."""
    if HNSW_PLAN_MARK not in plan:
        raise RuntimeError(f"approximate path did not use the HNSW index; recall would be "
                           f"meaningless:\n{plan}")


def explain_search(conn, vec: list[float], k: int, *, exact: bool) -> str:
    """EXPLAIN (no ANALYZE) of the very SQL and settings vector_search runs."""
    from pgvector import HalfVector
    from pgvector.psycopg import register_vector

    register_vector(conn)
    with conn.transaction():
        if exact:
            set_exact_mode(conn)  # the same helper vector_search(exact=True) calls
        rows = conn.execute("EXPLAIN " + SEARCH_SQL, (HalfVector(vec), check_k(k))).fetchall()
    return "\n".join(r[0] for r in rows)


def _plan_line(plan: str, needle: str) -> str:
    return next(ln.strip() for ln in plan.splitlines() if needle in ln)


@dataclass
class Result:
    q: dict
    hits: list[Hit]
    exact: list[Hit] | None
    t_embed: float
    t_query: float

    @property
    def recall(self) -> float | None:
        if self.exact is None:
            return None
        k = len(self.exact)
        return recall_at_k([h.chunk_id for h in self.hits], [h.chunk_id for h in self.exact], k)

    @property
    def rank1_same(self) -> bool | None:
        if not self.exact or not self.hits:
            return None
        return self.hits[0].chunk_id == self.exact[0].chunk_id

    @property
    def docs(self) -> int:
        return distinct_documents(self.hits)

    @property
    def single_doc(self) -> bool:
        return bool(self.hits) and self.docs == 1


def summarize(results: list[Result]) -> dict:
    """Aggregate over answerable/thin questions only.

    The honesty rule: a `not-in-corpus` question (one with no real source) SHOULD retrieve
    weakly, so it must never be counted as a miss or pull the means around. Keyed off the
    `expect` field, never an id."""
    scored = [r for r in results if r.q["expect"] != "not-in-corpus"]
    recalls = [r.recall for r in scored if r.recall is not None]
    r1 = [r.rank1_same for r in scored if r.rank1_same is not None]
    judged = [hit_at_k(r.hits, r.q["expected_url_substrings"]) for r in scored]
    judged = [j for j in judged if j is not None]
    return {
        "n": len(scored),
        "mean_recall": sum(recalls) / len(recalls) if recalls else None,
        "rank1": (sum(r1), len(r1)),
        "single_doc": sum(r.single_doc for r in scored),
        "hit_at_k": (sum(judged), len(judged)),
    }


# --- report -----------------------------------------------------------------------------
def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{x:.1%}"


def _row(label: str, s: dict) -> str:
    h, j = s["hit_at_k"]
    r1, r1n = s["rank1"]
    return (f"| {label} | {s['n']} | {_pct(s['mean_recall'])} | {r1}/{r1n} | "
            f"{s['single_doc']} | {f'{h}/{j}' if j else 'unjudged'} |")


def load_label(timing: dict) -> str:
    """The label is part of the measurement: a bare "0.00s" reads as "loading is free"."""
    if timing.get("mode") == "keyword":
        return "not applicable (keyword mode uses no embedding model)"
    if timing.get("cached"):
        return "0.00s (cached, model not loaded: every query served from the query-vector cache)"
    return f"{timing['load']:.2f}s (real, once for all questions)"


def render_report(results: list[Result], k: int, timing: dict) -> str:
    keyword = timing.get("mode") == "keyword"
    out = [f"# {'015a keyword' if keyword else '014b'} retrieval baseline (k={k})", ""]
    out += ["Scored questions exclude `not-in-corpus` rows (reported separately below)."]
    if keyword:
        out += [("Mode: keyword (OR over content terms, ranked by ts_rank). The exact-scan "
                 "recall comparison does not apply here (no approximate index), so recall and "
                 "rank-1 agreement are n/a. Scores in brackets are ts_rank, NOT cosine "
                 "similarity: they are not comparable with the vector report.")]
    else:
        out += [("Limit of \"exact\": both paths compare 16-bit `halfvec` distances, so the "
                 "exact path is an exhaustive scan over halfvec distances, not "
                 "infinite-precision truth.")]
    out += [""]
    out += ["| group | questions | mean recall@k | rank-1 agree | all-k from 1 doc | hit@k |",
            "|---|---|---|---|---|---|"]
    out.append(_row("all scored", summarize(results)))
    for lang in sorted(LANGS):
        sub = [r for r in results if r.q["lang"] == lang]
        if sub:
            out.append(_row(f"lang {lang}", summarize(sub)))
    out.append("")
    for r in results:
        if r.q["expect"] == "not-in-corpus":
            top = f"{r.hits[0].similarity:.4f}" if r.hits else "n/a"
            note = (f"**{r.q['id']} (not-in-corpus, excluded from the means above):** "
                    f"top score {top}, {r.docs} distinct document(s). A weak result "
                    "here is correct behaviour, not a miss.")
            out += [note, ""]
    out += [f"Timing: model load {load_label(timing)}; total {timing['total']:.2f}s.", ""]
    for r in results:
        q = r.q
        hk = hit_at_k(r.hits, q["expected_url_substrings"])
        verdict = "unjudged" if hk is None else ("hit" if hk else "MISS")
        stats = (f"- recall@k: {_pct(r.recall)} | distinct documents: {r.docs}/{len(r.hits)} "
                 f"| hit@k: {verdict}")
        out += [f"## {q['id']}: {q['question']}", "",
                f"- lang: {q['lang']} | service: {q['service']} | expect: {q['expect']}",
                stats,
                f"- embed {r.t_embed:.3f}s | query {r.t_query:.3f}s", ""]
        for rank, h in enumerate(r.hits, 1):
            ocr = " | OCR (text may be unreliable)" if h.is_ocr else ""
            out += [f"{rank}. [{h.similarity:.4f}] {h.office_name} | {h.title}",
                    f"   - {h.source_url} | crawled {h.crawl_date}{ocr}",
                    f"   - {_excerpt(h.text, EXCERPT_CHARS)}",
                    "   - verdict:", ""]
    return "\n".join(out)


# --- main -------------------------------------------------------------------------------
def check_keyword_plan(plan: str) -> None:
    """The keyword mirror of the HNSW guard: a keyword query that silently seq-scans 36,644
    rows would still return plausible hits, so check the plan, not our intentions."""
    if KEYWORD_INDEX not in plan:
        raise RuntimeError(f"keyword path did not use {KEYWORD_INDEX}:\n{plan}")


def run_keyword(questions: list[dict], k: int, target: str):
    """Keyword-only retrieval: no embedding model, no exact scan (there is no approximate
    index to lose recall against)."""
    t_start = time.perf_counter()
    results = []
    with _connect(target) as conn:  # the URL is never printed
        if chunks_table_is_empty(conn):
            raise RuntimeError("the chunks table is empty; nothing to measure")
        for q in questions:
            plan = explain_keyword(conn, q["question"], k)
            if plan is not None:  # None: only stop words, nothing will be searched
                check_keyword_plan(plan)
                print("keyword-path plan check passed: " + _plan_line(plan, KEYWORD_INDEX))
                break
        for q in questions:
            t0 = time.perf_counter()
            hits = keyword_search(conn, q["question"], k)
            results.append(Result(q, hits, None, 0.0, time.perf_counter() - t0))
    timing = {"load": 0.0, "cached": True, "mode": "keyword",
              "total": time.perf_counter() - t_start}
    return results, timing


def run(questions: list[dict], k: int, target: str, exact: bool):
    from rag.embed_run import VectorCache

    t_start = time.perf_counter()
    cache = VectorCache(QUERY_CACHE_PATH)
    try:
        backend, t_load = None, 0.0
        if any(_needs_backend(q["question"], cache) for q in questions):
            from rag.embeddings import get_backend

            # Load ONCE for all questions (~2.2 GB, ~8.6 s). The throwaway embed forces the
            # lazy load so it is timed apart from real embeds.
            t0 = time.perf_counter()
            backend = get_backend()
            backend.embed(["warm-up"], batch_size=1)
            t_load = time.perf_counter() - t0
        vecs, t_embeds = [], []
        for q in questions:
            t0 = time.perf_counter()
            vecs.append(embed_query(q["question"], backend=backend, cache=cache))
            t_embeds.append(time.perf_counter() - t0)
    finally:
        cache.close()

    results = []
    with _connect(target) as conn:  # the URL is never printed
        if chunks_table_is_empty(conn):
            raise RuntimeError("the chunks table is empty; nothing to measure")
        if exact:
            # Check BOTH sides before trusting any recall number.
            approx_plan = explain_search(conn, vecs[0], k, exact=False)
            check_approx_plan(approx_plan)
            print("approximate-path plan check passed: " + _plan_line(approx_plan, "Index Scan"))
            exact_plan = explain_search(conn, vecs[0], k, exact=True)
            check_exact_plan(exact_plan)
            print("exact-path plan check passed: " + _plan_line(exact_plan, "Seq Scan"))
        for q, vec, t_embed in zip(questions, vecs, t_embeds):
            t0 = time.perf_counter()
            hits = vector_search(conn, vec, k)
            t_query = time.perf_counter() - t0
            exact_hits = vector_search(conn, vec, k, exact=True) if exact else None
            results.append(Result(q, hits, exact_hits, t_embed, t_query))
    timing = {"load": t_load, "cached": backend is None,
              "total": time.perf_counter() - t_start}
    return results, timing


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m eval.run_retrieval", description=__doc__)
    p.add_argument("--mode", choices=["vector", "keyword"], default="vector",
                   help="vector (default, unchanged) or keyword-only retrieval")
    p.add_argument("--k", type=int, default=5)
    p.add_argument("--target", choices=["local", "hosted"], default="local")
    p.add_argument("--questions", type=Path, default=DEFAULT_QUESTIONS)
    p.add_argument("--out", type=Path, default=DEFAULT_OUT)
    p.add_argument("--no-exact", action="store_true", help="skip the exact pass and recall")
    p.add_argument("--force", action="store_true", help="overwrite an existing report")
    args = p.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    # The report is a worksheet a person edits by hand (the `- verdict:` lines). A tool whose
    # output is meant to be annotated must not silently clobber those annotations, so refuse
    # up front (before the slow run) unless told to.
    if args.out.exists() and not args.force:
        print(f"error: {args.out} already exists and may hold hand-written verdicts. "
              "Pass --force to overwrite it, or --out to write elsewhere.", file=sys.stderr)
        return 1
    try:
        check_k(args.k)
        questions = load_questions(args.questions)
        if args.mode == "keyword":
            results, timing = run_keyword(questions, args.k, args.target)
        else:
            results, timing = run(questions, args.k, args.target, not args.no_exact)
    except (ValueError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(render_report(results, args.k, timing), encoding="utf-8")
    s = summarize(results)
    print(f"wrote {args.out} | mean recall@{args.k} {_pct(s['mean_recall'])} | "
          f"rank-1 {s['rank1'][0]}/{s['rank1'][1]} | single-doc {s['single_doc']} | "
          f"model load {load_label(timing)} | total {timing['total']:.2f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
