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
from datetime import date
from pathlib import Path

from rag.aliases import expand_query, matched_concepts
from rag.embeddings import MODEL_NAME, MODEL_REVISION
from rag.fuse import FUSE_FETCH, RRF_K, FusedHit, fuse, fusion_key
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
    variant_search,
    vector_search,
)

ROOT = Path(__file__).resolve().parent
DEFAULT_QUESTIONS = ROOT / "questions" / "smoke.jsonl"
DEFAULT_OUT = ROOT / "reports" / "014b-baseline.md"
# Hybrid mode has its OWN default so it can never land on the hand-annotated 014b worksheet.
HYBRID_OUT = ROOT / "reports" / "015b-hybrid.md"
VERDICTS_PATH = ROOT / "verdicts" / "014b-model.json"  # read-only input, never written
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
    with conn.transaction():  # set_exact_mode's set_config(..., true) ends with this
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
            top = f"{r.hits[0].score:.4f}" if r.hits else "n/a"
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
            out += [f"{rank}. [{h.score:.4f}] {h.office_name} | {h.title}",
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


def embed_questions(questions: list[dict]):
    """Embed every question once, through the query-vector cache (shared by vector and hybrid)."""
    return embed_texts([q["question"] for q in questions])


def embed_texts(texts: list[str]):
    """Embed each text once, through the query-vector cache.

    Returns (vecs, t_embeds, backend, t_load). backend is None when every vector was cached,
    in which case the 2.2 GB model is never loaded."""
    from rag.embed_run import VectorCache

    cache = VectorCache(QUERY_CACHE_PATH)
    try:
        backend, t_load = None, 0.0
        if any(_needs_backend(text, cache) for text in texts):
            from rag.embeddings import get_backend

            # Load ONCE for all questions (~2.2 GB, ~8.6 s). The throwaway embed forces the
            # lazy load so it is timed apart from real embeds.
            t0 = time.perf_counter()
            backend = get_backend()
            backend.embed(["warm-up"], batch_size=1)
            t_load = time.perf_counter() - t0
        vecs, t_embeds = [], []
        for text in texts:
            t0 = time.perf_counter()
            vecs.append(embed_query(text, backend=backend, cache=cache))
            t_embeds.append(time.perf_counter() - t0)
    finally:
        cache.close()
    return vecs, t_embeds, backend, t_load


def run(questions: list[dict], k: int, target: str, exact: bool):
    t_start = time.perf_counter()
    vecs, t_embeds, backend, t_load = embed_questions(questions)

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


# --- hybrid mode (step 015b-3a) ---------------------------------------------------------
# This section RECORDS what the three retrieval modes returned. It computes no quality metric
# (no hit@k, no precision): scoring is 015b-3b's job, once the unjudged hits are judged.
@dataclass
class HybridResult:
    q: dict
    vector: list[Hit]  # full fetch depth, not cut to k
    keyword: list[Hit]  # full fetch depth; [] when the question has only stop words
    fused: list[FusedHit]  # at most k entries
    t_embed: float
    t_vector: float
    t_keyword: float


def overlap_count(vector: list[Hit], keyword: list[Hit]) -> int:
    """Chunks (by fusion_key, never chunk_id) present in BOTH legs at full fetch depth.

    This is data, not a metric: at RRF_K=60 / FUSE_FETCH=30 every both-legs chunk outranks
    every single-leg chunk, so the fused top-k mostly states where the legs agree, and the
    overlap count is what makes the fused numbers readable."""
    return len({fusion_key(h) for h in vector} & {fusion_key(h) for h in keyword})


def single_leg_counts(fused: list[FusedHit]) -> dict[str, int]:
    """How many fused entries came from only the keyword / only the vector leg."""
    return {
        "keyword_only_in_fused_top_k": sum(set(f.ranks) == {"keyword"} for f in fused),
        "vector_only_in_fused_top_k": sum(set(f.ranks) == {"vector"} for f in fused),
    }


def load_marks(path: Path = VERDICTS_PATH) -> set[tuple[str, str, int]]:
    """Every (question_id, source_url, chunk_index) that already has a mark. Read-only."""
    if not path.exists():
        raise RuntimeError(f"verdict file not found: {path} (needed to list unjudged hits)")
    data = json.loads(path.read_text(encoding="utf-8"))
    return {
        (qid, h["source_url"], h["chunk_index"])
        for qid, entry in data["questions"].items()
        for h in entry["hits"]
        if h.get("mark")
    }


def _hit_record(rank: int, h: Hit) -> dict:
    return {"rank": rank, "source_url": h.source_url, "chunk_index": h.chunk_index,
            "office_name": h.office_name, "title": h.title, "is_ocr": h.is_ocr,
            "excerpt": _excerpt(h.text, EXCERPT_CHARS)}


def find_unjudged(res: HybridResult, k: int, marks: set[tuple[str, str, int]]) -> list[dict]:
    """Chunks in any mode's top-k with no mark for this question, with where they were seen."""
    qid = res.q["id"]
    seen: dict[tuple[str, int], dict] = {}
    tops = {"vector": res.vector[:k], "keyword": res.keyword[:k],
            "fused": [f.hit for f in res.fused[:k]]}
    for mode, hits in tops.items():
        for h in hits:
            key = fusion_key(h)
            if (qid, *key) in marks:
                continue
            entry = seen.setdefault(key, {
                "question_id": qid, "source_url": key[0], "chunk_index": key[1],
                "found_in": [], "excerpt": _excerpt(h.text, EXCERPT_CHARS)})
            entry["found_in"].append(mode)
    return list(seen.values())


def build_hybrid_json(results: list[HybridResult], k: int, target: str, questions_path: Path,
                      marks: set[tuple[str, str, int]]) -> dict:
    questions = []
    unjudged: list[dict] = []
    for r in results:
        un = find_unjudged(r, k, marks)
        unjudged += un
        questions.append({
            "id": r.q["id"], "question": r.q["question"], "lang": r.q["lang"],
            "service": r.q["service"], "expect": r.q["expect"],
            "overlap": overlap_count(r.vector, r.keyword),
            **single_leg_counts(r.fused),
            "timing_seconds": {"embed": round(r.t_embed, 4), "vector": round(r.t_vector, 4),
                               "keyword": round(r.t_keyword, 4)},
            "unjudged_count": len(un),
            "vector": [{**_hit_record(i, h), "score": h.score}
                       for i, h in enumerate(r.vector, 1)],
            "keyword": [{**_hit_record(i, h), "score": h.score}
                        for i, h in enumerate(r.keyword, 1)],
            "fused": [{**_hit_record(i, f.hit), "rrf_score": f.rrf_score, "ranks": f.ranks}
                      for i, f in enumerate(r.fused, 1)],
        })
    try:  # a repo-relative path keeps the file free of this machine's directory layout
        shown = questions_path.resolve().relative_to(ROOT.parent).as_posix()
    except ValueError:
        shown = questions_path.as_posix()
    return {
        "provenance": {
            "date": date.today().isoformat(), "target": target, "k": k,
            "FUSE_FETCH": FUSE_FETCH, "RRF_K": RRF_K, "questions_file": shown,
            "embedding_model": MODEL_NAME, "embedding_revision": MODEL_REVISION,
            "n_questions": len(results),
            "score_note": ("vector score = cosine similarity; keyword score = ts_rank; the two "
                           "are not comparable. Fused order comes from rank position only."),
        },
        "unjudged_total": len(unjudged),
        "unjudged": unjudged,
        "questions": questions,
    }


def run_hybrid(questions: list[dict], k: int, target: str):
    """One pass, one connection: vector leg, keyword leg and the fusion for every question.

    Legs are fetched at max(FUSE_FETCH, k) (as hybrid_search does) and fused with the shared
    fuse(): the fusion logic lives only in rag/fuse.py."""
    t_start = time.perf_counter()
    vecs, t_embeds, backend, t_load = embed_questions(questions)
    fetch = max(FUSE_FETCH, k)
    results = []
    with _connect(target) as conn:  # the URL is never printed
        if chunks_table_is_empty(conn):
            raise RuntimeError("the chunks table is empty; nothing to measure")
        # The keyword leg is live here, so a silent sequential scan must still fail the run.
        for q in questions:
            plan = explain_keyword(conn, q["question"], fetch)
            if plan is not None:  # None: only stop words, nothing will be searched
                check_keyword_plan(plan)
                print("keyword-path plan check passed: " + _plan_line(plan, KEYWORD_INDEX))
                break
        for q, vec, t_embed in zip(questions, vecs, t_embeds):
            t0 = time.perf_counter()
            vector = vector_search(conn, vec, fetch)
            t_vector = time.perf_counter() - t0
            t0 = time.perf_counter()
            keyword = keyword_search(conn, q["question"], fetch)
            t_keyword = time.perf_counter() - t0
            fused = fuse({"vector": vector, "keyword": keyword}, limit=k)
            results.append(HybridResult(q, vector, keyword, fused, t_embed, t_vector, t_keyword))
    timing = {"load": t_load, "cached": backend is None, "mode": "hybrid",
              "total": time.perf_counter() - t_start}
    return results, timing


def render_hybrid_report(results: list[HybridResult], k: int, timing: dict) -> str:
    out = [f"# 015b hybrid retrieval worksheet (k={k})", "",
           (f"Constants: FUSE_FETCH={FUSE_FETCH}, RRF_K={RRF_K}. Machine-readable twin: "
            "`015b-hybrid.json` (full legs, unjudged list)."), "",
           ("Scores: the fused order comes from RANK POSITION only. A leg score in brackets "
            "elsewhere is not shown here because vector scores are cosine similarity and "
            "keyword scores are `ts_rank`; the two are not comparable. `rrf_score` is the only "
            "ordering value, and `ranks` shows each leg's 1-based position (absent leg = not "
            "returned by it)."), "",
           ("This report computes no quality metric. At these constants every chunk found by "
            "both legs outranks every single-leg chunk, so read the fused list together with "
            "the overlap count."), "",
           f"Timing: model load {load_label(timing)}; total {timing['total']:.2f}s.", ""]
    for r in results:
        q = r.q
        counts = single_leg_counts(r.fused)
        out += [f"## {q['id']}: {q['question']}", "",
                f"- lang: {q['lang']} | service: {q['service']} | expect: {q['expect']}",
                (f"- overlap (both legs, depth {max(FUSE_FETCH, k)}): "
                 f"{overlap_count(r.vector, r.keyword)} | keyword-only in fused top-{k}: "
                 f"{counts['keyword_only_in_fused_top_k']} | vector-only: "
                 f"{counts['vector_only_in_fused_top_k']}"),
                (f"- embed {r.t_embed:.3f}s | vector {r.t_vector:.3f}s | "
                 f"keyword {r.t_keyword:.3f}s"), ""]
        for rank, f in enumerate(r.fused, 1):
            h = f.hit
            ocr = " | OCR (text may be unreliable)" if h.is_ocr else ""
            legs = ", ".join(f"{leg} {n}" for leg, n in f.ranks.items())
            out += [f"{rank}. [rrf {f.rrf_score:.5f}; {legs}] {h.office_name} | {h.title}",
                    f"   - {h.source_url} (chunk {h.chunk_index}) | crawled {h.crawl_date}{ocr}",
                    f"   - {_excerpt(h.text, EXCERPT_CHARS)}",
                    "   - verdict:", ""]
    return "\n".join(out)


# --- alias mode (step 015c-2) -----------------------------------------------------------
# Like the hybrid section, this RECORDS what three retrieval modes returned. It computes no
# quality metric: eval/score.py does that once the new hits have been judged.
VERDICT_PATHS = [VERDICTS_PATH, ROOT / "verdicts" / "015b-model.json"]  # read-only inputs
ALIAS_OUT = ROOT / "reports" / "015c-alias.md"
MAX_VARIANTS = 3  # expand_query's default, named here so the provenance block can state it


@dataclass
class AliasResult:
    q: dict
    variants: list[str]  # expand_query's output verbatim; element 0 is the original query
    vector: list[Hit]  # BASELINE: original query only, full fetch depth
    alias_vector: list[FusedHit]  # one vector leg per variant, cut to k
    alias_hybrid: list[FusedHit]  # vector + keyword leg per variant, cut to k
    keyword_leg_sizes: dict[int, int]  # variant index -> hits its keyword leg returned
    t_embed: float
    t_vector: float
    t_alias_vector: float
    t_alias_hybrid: float


def load_all_marks(paths: list[Path] | None = None) -> set[tuple[str, str, int]]:
    """Union of the marks in every verdict file. An 'unjudged' hit is one NO file has judged:
    checking only 014b would re-list every chunk 015b already judged."""
    marks: set[tuple[str, str, int]] = set()
    for path in (VERDICT_PATHS if paths is None else paths):
        marks |= load_marks(path)
    return marks


def concept_firing(results: list[AliasResult]) -> dict:
    """Which alias concepts matched, in how many questions. Data for the later decision on
    whether broad concepts (office, online) earn their place; the table is NOT tuned here.

    'expanded' = the question produced extra variants (so the concept changed what was searched);
    'unexpanded' = the concept matched but the query was already Devanagari, so nothing changed."""
    table: dict[str, dict] = {}
    for r in results:
        expanded = len(r.variants) > 1
        # matched_concepts() is the expander's own matcher, so these counts cannot drift from it.
        for name in matched_concepts(r.q["question"]):
            row = table.setdefault(name, {"expanded": [], "unexpanded": []})
            ids = row["expanded" if expanded else "unexpanded"]
            if r.q["id"] not in ids:
                ids.append(r.q["id"])
    return dict(sorted(table.items(), key=lambda kv: (-len(kv[1]["expanded"]), kv[0])))


def alias_table_info() -> dict:
    """Path plus counts of the table that produced the variants: the numbers mean nothing
    without it. Counted from the raw TOML, so 'spellings' is every string in every list."""
    import tomllib

    from rag.aliases import DEFAULT_ALIASES_PATH

    with DEFAULT_ALIASES_PATH.open("rb") as handle:
        concepts = tomllib.load(handle)["concepts"]
    try:
        shown = DEFAULT_ALIASES_PATH.resolve().relative_to(ROOT.parent).as_posix()
    except ValueError:
        shown = DEFAULT_ALIASES_PATH.as_posix()
    return {"path": shown, "concepts": len(concepts),
            "spellings": sum(len(v) for body in concepts.values() for v in body.values()),
            "concept_names": sorted(concepts)}


def find_unjudged_modes(qid: str, tops: dict[str, list[Hit]],
                        marks: set[tuple[str, str, int]]) -> list[dict]:
    """Chunks in any listed mode's top-k with no mark for this question (see find_unjudged)."""
    seen: dict[tuple[str, int], dict] = {}
    for mode, hits in tops.items():
        for h in hits:
            key = fusion_key(h)
            if (qid, *key) in marks:
                continue
            entry = seen.setdefault(key, {
                "question_id": qid, "source_url": key[0], "chunk_index": key[1],
                "found_in": [], "excerpt": _excerpt(h.text, EXCERPT_CHARS)})
            entry["found_in"].append(mode)
    return list(seen.values())


def build_alias_json(results: list[AliasResult], k: int, target: str, questions_path: Path,
                     marks: set[tuple[str, str, int]]) -> dict:
    questions, unjudged = [], []
    for r in results:
        n_variants = len(r.variants)
        same = ([fusion_key(f.hit) for f in r.alias_vector[:k]]
                == [fusion_key(h) for h in r.vector[:k]])
        # The guarantee that the Devanagari half cannot regress: one variant means one vector
        # leg, and fusing one leg must reproduce it exactly. If this ever fails, stop loudly.
        if n_variants == 1 and not same:
            raise RuntimeError(f"{r.q['id']}: single-variant alias_vector differs from vector")
        tops = {"vector": r.vector[:k], "alias_vector": [f.hit for f in r.alias_vector[:k]],
                "alias_hybrid": [f.hit for f in r.alias_hybrid[:k]]}
        un = find_unjudged_modes(r.q["id"], tops, marks)
        unjudged += un
        matches = matched_concepts(r.q["question"])
        questions.append({
            "id": r.q["id"], "question": r.q["question"], "lang": r.q["lang"],
            "service": r.q["service"], "expect": r.q["expect"],
            "variants": r.variants, "n_variants": n_variants,
            "variants_identical_to_baseline": n_variants == 1,
            "alias_vector_equals_vector_top_k": same,
            "keyword_leg_sizes": {f"keyword:{i}": n for i, n in sorted(r.keyword_leg_sizes.items())},
            "concepts_matched": matches,
            "timing_seconds": {"embed": round(r.t_embed, 4), "vector": round(r.t_vector, 4),
                               "alias_vector": round(r.t_alias_vector, 4),
                               "alias_hybrid": round(r.t_alias_hybrid, 4)},
            "unjudged_count": len(un),
            "vector": [{**_hit_record(i, h), "score": h.score}
                       for i, h in enumerate(r.vector, 1)],
            "alias_vector": [{**_hit_record(i, f.hit), "rrf_score": f.rrf_score, "ranks": f.ranks}
                             for i, f in enumerate(r.alias_vector, 1)],
            "alias_hybrid": [{**_hit_record(i, f.hit), "rrf_score": f.rrf_score, "ranks": f.ranks}
                             for i, f in enumerate(r.alias_hybrid, 1)],
        })
    try:  # a repo-relative path keeps the file free of this machine's directory layout
        shown = questions_path.resolve().relative_to(ROOT.parent).as_posix()
    except ValueError:
        shown = questions_path.as_posix()
    info = alias_table_info()
    matched_any = {c for q in questions for c in q["concepts_matched"]}
    return {
        "provenance": {
            "date": date.today().isoformat(), "target": target, "k": k,
            "FUSE_FETCH": FUSE_FETCH, "RRF_K": RRF_K, "max_variants": MAX_VARIANTS,
            "questions_file": shown, "embedding_model": MODEL_NAME,
            "embedding_revision": MODEL_REVISION, "n_questions": len(results),
            "alias_table": {key: info[key] for key in ("path", "concepts", "spellings")},
            "score_note": ("vector baseline = cosine similarity at depth FUSE_FETCH, original "
                           "query only. alias_hybrid is fused by rank position (rrf_score); "
                           "alias_vector (017b-3) is fused by best cosine, so its rrf_score "
                           "is a cosine, not an RRF sum. "
                           "legs are vector:N / keyword:N, N indexing `variants`."),
        },
        # Selection, not a metric: only these scored questions can differ from the baseline.
        "affected_scored_ids": [q["id"] for q in questions
                                if q["n_variants"] > 1 and q["expect"] != "not-in-corpus"],
        "concept_firing": concept_firing(results),
        "concepts_never_matched": sorted(set(info["concept_names"]) - matched_any),
        "unjudged_total": len(unjudged),
        "unjudged": unjudged,
        "questions": questions,
    }


def run_alias(questions: list[dict], k: int, target: str):
    """One pass, one connection: baseline vector, alias_vector and alias_hybrid per question."""
    t_start = time.perf_counter()
    variant_lists = [expand_query(q["question"], max_variants=MAX_VARIANTS) for q in questions]
    flat = [(qi, vi, text) for qi, vs in enumerate(variant_lists) for vi, text in enumerate(vs)]
    vecs, t_embeds, backend, t_load = embed_texts([text for _, _, text in flat])
    by_variant = {(qi, vi): (vec, t) for (qi, vi, _), vec, t in zip(flat, vecs, t_embeds)}
    fetch = max(FUSE_FETCH, k)
    results = []
    with _connect(target) as conn:  # the URL is never printed
        if chunks_table_is_empty(conn):
            raise RuntimeError("the chunks table is empty; nothing to measure")
        # The keyword legs are live in alias_hybrid, so a silent seq scan must fail the run.
        for text in (t for variants in variant_lists for t in variants):
            plan = explain_keyword(conn, text, fetch)
            if plan is not None:  # None: only stop words, nothing will be searched
                check_keyword_plan(plan)
                print("keyword-path plan check passed: " + _plan_line(plan, KEYWORD_INDEX))
                break
        for qi, (q, variants) in enumerate(zip(questions, variant_lists)):
            qvecs = {vi: by_variant[(qi, vi)][0] for vi in range(len(variants))}
            t_embed = sum(by_variant[(qi, vi)][1] for vi in qvecs)
            t0 = time.perf_counter()
            vector = vector_search(conn, qvecs[0], fetch)
            t_vector = time.perf_counter() - t0
            t0 = time.perf_counter()
            alias_vector = variant_search(conn, q["question"], k, vecs=qvecs, fetch=fetch,
                                          include_keyword=False, variants=variants)
            t_av = time.perf_counter() - t0
            t0 = time.perf_counter()
            alias_hybrid = variant_search(conn, q["question"], k, vecs=qvecs, fetch=fetch,
                                          include_keyword=True, variants=variants)
            t_ah = time.perf_counter() - t0
            # Leg sizes come from a separate, identical keyword query: variant_search returns
            # only the fused top-k, from which a leg's full size cannot be recovered.
            sizes = {vi: len(keyword_search(conn, variants[vi], fetch)) for vi in qvecs}
            results.append(AliasResult(q, variants, vector, alias_vector, alias_hybrid, sizes,
                                       t_embed, t_vector, t_av, t_ah))
    timing = {"load": t_load, "cached": backend is None, "mode": "alias",
              "total": time.perf_counter() - t_start}
    return results, timing


def render_alias_report(data: dict, timing: dict) -> str:
    """A readable record of the JSON. No verdict lines: judging happens in verdict files."""
    prov, k = data["provenance"], data["provenance"]["k"]
    out = [f"# 015c alias retrieval record (k={k})", "",
           (f"Constants: FUSE_FETCH={prov['FUSE_FETCH']}, RRF_K={prov['RRF_K']}, max_variants="
            f"{prov['max_variants']}. Alias table `{prov['alias_table']['path']}`: "
            f"{prov['alias_table']['concepts']} concepts, {prov['alias_table']['spellings']} "
            "spellings. Machine-readable twin: `015c-alias.json`."), "",
           ("This record computes no quality metric. `vector` is the baseline (original query "
            "only); `alias_vector` fuses one vector leg per variant; `alias_hybrid` adds a "
            "keyword leg per variant."), "",
           (f"Scored questions that can differ from baseline (more than one variant): "
            f"{len(data['affected_scored_ids'])}: {', '.join(data['affected_scored_ids'])}."), "",
           f"Timing: model load {load_label(timing)}; total {timing['total']:.2f}s.", ""]
    for q in data["questions"]:
        out += [f"## {q['id']}: {q['question']}", "",
                f"- lang: {q['lang']} | service: {q['service']} | expect: {q['expect']}",
                f"- variants ({q['n_variants']}): " + " || ".join(q["variants"]),
                f"- keyword leg sizes: {q['keyword_leg_sizes']}", ""]
        for mode in ("vector", "alias_vector", "alias_hybrid"):
            out.append(f"### {mode}")
            for h in q[mode][:k]:
                legs = (" [" + ", ".join(f"{a} {b}" for a, b in h["ranks"].items()) + "]"
                        if "ranks" in h else "")
                out += [f"{h['rank']}.{legs} {h['office_name']} | {h['title']}",
                        f"   - {h['source_url']} (chunk {h['chunk_index']})",
                        f"   - {h['excerpt']}"]
            out.append("")
    return "\n".join(out)


def print_alias_summary(data: dict) -> None:
    for qd in data["questions"]:
        print(f"  {qd['id']}: variants {qd['n_variants']} | keyword legs "
              f"{qd['keyword_leg_sizes']} | alias_vector==vector {qd['alias_vector_equals_vector_top_k']}"
              f" | unjudged {qd['unjudged_count']}")
    print("per-concept firing (questions where the concept expanded the query / matched only "
          "an already-Devanagari query):")
    for name, row in data["concept_firing"].items():
        print(f"  {name}: expanded {len(row['expanded'])} {row['expanded']} | "
              f"unexpanded {len(row['unexpanded'])}")
    print(f"concepts never matched: {len(data['concepts_never_matched'])}")
    single = [q for q in data["questions"] if q["variants_identical_to_baseline"]]
    print(f"single-variant questions: {len(single)}; alias_vector == vector top-k in all of them: "
          f"{all(q['alias_vector_equals_vector_top_k'] for q in single)}")
    print(f"scored questions that can differ from baseline: {len(data['affected_scored_ids'])}"
          f" ({', '.join(data['affected_scored_ids'])})")
    print(f"unjudged total: {data['unjudged_total']}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m eval.run_retrieval", description=__doc__)
    p.add_argument("--mode", choices=["vector", "keyword", "hybrid", "alias"], default="vector",
                   help="vector (default, unchanged), keyword-only, hybrid (all three lists), "
                        "or alias (baseline + alias-expanded vector and hybrid)")
    p.add_argument("--k", type=int, default=5)
    p.add_argument("--target", choices=["local", "hosted"], default="local")
    p.add_argument("--questions", type=Path, default=DEFAULT_QUESTIONS)
    p.add_argument("--out", type=Path, default=None,
                   help="report path (default: 014b baseline; 015b-hybrid.md in hybrid mode; "
                        "015c-alias.md in alias mode)")
    p.add_argument("--no-exact", action="store_true", help="skip the exact pass and recall")
    p.add_argument("--force", action="store_true", help="overwrite an existing report")
    args = p.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    # The report is a worksheet a person edits by hand (the `- verdict:` lines). A tool whose
    # output is meant to be annotated must not silently clobber those annotations, so refuse
    # up front (before the slow run) unless told to.
    hybrid = args.mode == "hybrid"
    alias = args.mode == "alias"
    if args.out is None:
        args.out = ALIAS_OUT if alias else HYBRID_OUT if hybrid else DEFAULT_OUT
    if (hybrid or alias) and args.out.resolve() == DEFAULT_OUT.resolve():
        # Even an explicit --out must not aim hybrid/alias output at the hand-annotated worksheet.
        print(f"error: {args.mode} mode must never write to {DEFAULT_OUT.name}.", file=sys.stderr)
        return 1
    json_out = args.out.with_suffix(".json")
    for target_file in ([args.out, json_out] if hybrid or alias else [args.out]):
        if target_file.exists() and not args.force:
            print(f"error: {target_file} already exists and may hold hand-written verdicts. "
                  "Pass --force to overwrite it, or --out to write elsewhere.", file=sys.stderr)
            return 1
    try:
        check_k(args.k)
        questions = load_questions(args.questions)
        marks = load_marks() if hybrid else load_all_marks() if alias else set()
        if alias:
            results, timing = run_alias(questions, args.k, args.target)
        elif hybrid:
            results, timing = run_hybrid(questions, args.k, args.target)
        elif args.mode == "keyword":
            results, timing = run_keyword(questions, args.k, args.target)
        else:
            results, timing = run(questions, args.k, args.target, not args.no_exact)
    except (ValueError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    if alias:
        try:
            data = build_alias_json(results, args.k, args.target, args.questions, marks)
        except RuntimeError as exc:  # the single-variant guarantee failed: write nothing
            print(f"error: {exc}", file=sys.stderr)
            return 1
        json_out.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                            encoding="utf-8")
        args.out.write_text(render_alias_report(data, timing), encoding="utf-8")
        print(f"wrote {args.out} and {json_out} | {len(results)} questions | "
              f"model load {load_label(timing)} | total {timing['total']:.2f}s")
        print_alias_summary(data)
        return 0
    if hybrid:
        data = build_hybrid_json(results, args.k, args.target, args.questions, marks)
        json_out.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                            encoding="utf-8")
        args.out.write_text(render_hybrid_report(results, args.k, timing), encoding="utf-8")
        print(f"wrote {args.out} and {json_out} | {len(results)} questions | "
              f"model load {load_label(timing)} | total {timing['total']:.2f}s")
        for qd in data["questions"]:
            print(f"  {qd['id']}: overlap {qd['overlap']} | keyword-only {qd['keyword_only_in_fused_top_k']} "
                  f"| vector-only {qd['vector_only_in_fused_top_k']} | unjudged {qd['unjudged_count']}")
        print(f"unjudged total: {data['unjudged_total']}")
        return 0
    args.out.write_text(render_report(results, args.k, timing), encoding="utf-8")
    s = summarize(results)
    print(f"wrote {args.out} | mean recall@{args.k} {_pct(s['mean_recall'])} | "
          f"rank-1 {s['rank1'][0]}/{s['rank1'][1]} | single-doc {s['single_doc']} | "
          f"model load {load_label(timing)} | total {timing['total']:.2f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
