r"""Vector search over the chunks table (step 014a).

    python -m rag.search "passport kasari banaune" --k 5

Embeds the question with the same model the documents used, then asks Postgres for the k
chunks whose vectors are closest by cosine distance. No LLM, no keyword search, no API.
"""

from __future__ import annotations

import argparse
import sys
import time
import weakref
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from rag.aliases import expand_query
from rag.embed_run import VectorCache, cache_key
from rag.embeddings import EMBEDDING_DIM, MODEL_NAME, MODEL_REVISION
from rag.fuse import FUSE_FETCH, FusedHit, fuse, fuse_max_score
from rag.normalise import extract_terms

# A separate file from cache.sqlite: that one must keep meaning "cache rows == corpus".
QUERY_CACHE_PATH = (
    Path(__file__).resolve().parent.parent / "data" / "embeddings" / "query_cache.sqlite"
)
MIN_K, MAX_K = 1, 1000

# `<=>` is cosine distance and matches the index's halfvec_cosine_ops; another operator would
# make the planner silently seq-scan every row. The vector is bound as HalfVector (see
# vector_search) because that is the form proven to use the index.
SEARCH_SQL = """
SELECT id, text, embedding <=> %s AS distance, source_url, citation_urls, crawl_date,
       office_name, office_name_en, title, document_type, is_ocr, language, chunk_index,
       token_count
FROM chunks
ORDER BY distance
LIMIT %s
"""


@dataclass(frozen=True)
class Hit:
    """One result with everything step 016's citation rule needs: a link (source_url, plus
    citation_urls when set), a crawl date, an office, and the OCR-reliability flag."""

    chunk_id: int
    # Higher is better, but the meaning depends on the path: cosine similarity (1 - distance)
    # from vector_search, ts_rank from keyword_search. The two scales are not comparable,
    # which is why fusion uses rank position, never this value.
    score: float
    text: str
    source_url: str
    citation_urls: list[str] | None  # NULL for ~99% of rows: cite source_url alone
    crawl_date: date
    office_name: str  # Nepali name
    office_name_en: str | None
    title: str | None
    document_type: str | None
    is_ocr: bool
    language: str | None
    chunk_index: int
    token_count: int | None


def check_k(k: int) -> int:
    """Reject k before it reaches SQL (it is interpolated into SET LOCAL, which cannot bind)."""
    if isinstance(k, bool) or not isinstance(k, int) or not MIN_K <= k <= MAX_K:
        raise ValueError(f"k must be an integer from {MIN_K} to {MAX_K}, got {k!r}")
    return k


def distance_to_similarity(distance: float) -> float:
    return 1.0 - float(distance)


def embed_query(text: str, *, backend=None, cache: VectorCache | None = None) -> list[float]:
    """Cache lookup, else embed, else store. Needs a backend only on a cache miss."""
    # NO prefix. Documents were embedded as "<title line>\n\n<text>"; that prefix was a title,
    # not an instruction, so bolting a fake title onto a question would pull the query away
    # from the text it should match. The query goes in exactly as typed.
    key = cache_key(text)
    model = backend.model_name if backend is not None else MODEL_NAME
    vec = None
    # get() ignores model/revision, so check membership first: vectors from other weights
    # are not comparable and must count as a miss.
    if cache is not None and key in cache.cached_keys(model, MODEL_REVISION):
        vec = cache.get(key)
    if vec is None:
        if backend is None:
            raise ValueError("embed_query needs a backend on a cache miss")
        vec = backend.embed([text])[0]
        if len(vec) != EMBEDDING_DIM:
            raise ValueError(f"query vector has {len(vec)} dims, expected {EMBEDDING_DIM}")
        if cache is not None:
            cache.put_many([(key, vec)], model, MODEL_REVISION)
    elif len(vec) != EMBEDDING_DIM:
        raise ValueError(f"cached query vector has {len(vec)} dims, expected {EMBEDDING_DIM}")
    return vec


def embed_queries(
    texts: Sequence[str], *, backend=None, cache: VectorCache | None = None
) -> list[list[float]]:
    """Like embed_query for many texts, but ALL cache misses go to the model in ONE call.

    Why: measured 2026-10-29 on CPU, one batch of every alias variant took ~94 ms (median)
    against ~172 ms embedding them one at a time. Same vectors, less time. Result order
    matches `texts`. Needs a backend only if something is uncached."""
    model = backend.model_name if backend is not None else MODEL_NAME
    keys = [cache_key(t) for t in texts]
    have = cache.cached_keys(model, MODEL_REVISION) if cache is not None else set()
    # Dedupe misses (a repeated text is embedded once), keeping first-seen order.
    missing = list(dict.fromkeys(t for t, k in zip(texts, keys) if k not in have))
    fresh: dict[str, list[float]] = {}
    if missing:
        if backend is None:
            raise ValueError("embed_queries needs a backend on a cache miss")
        vecs = backend.embed(missing)
        if len(vecs) != len(missing) or any(len(v) != EMBEDDING_DIM for v in vecs):
            raise ValueError(f"backend returned bad vectors, expected {EMBEDDING_DIM} dims each")
        fresh = dict(zip(missing, vecs))
        if cache is not None:
            cache.put_many([(cache_key(t), v) for t, v in fresh.items()], model, MODEL_REVISION)
    out = []
    for t, k in zip(texts, keys):
        if t in fresh:
            out.append(fresh[t])
            continue
        vec = cache.get(k) if cache is not None else None
        if vec is None or len(vec) != EMBEDDING_DIM:
            raise ValueError("cached query vector is missing or has the wrong dimension")
        out.append(vec)
    return out


def _row_to_hit(row) -> Hit:
    (cid, text, distance, url, cites, crawled, office, office_en, title, dtype, ocr, lang,
     idx, tokens) = row
    return Hit(cid, distance_to_similarity(distance), text, url, cites, crawled, office,
               office_en, title, dtype, ocr, lang, idx, tokens)


# --- keyword search (step 015a) ---------------------------------------------------------------
# How selected terms combine. Measured over the 21 smoke questions (see docs/learning/015a):
# AND is too strict on this corpus (most real questions match nothing), so OR + ts_rank is
# the default: a chunk matching more of the terms scores higher, and LIMIT keeps the best.
DEFAULT_COMBINE = "or"
_COMBINE_OPERATORS = {"and": " && ", "or": " || "}

# The tsquery is assembled from one plainto_tsquery per term so each term is a BOUND
# parameter, never SQL text. text_search_tsv is a stored generated column (migration 004):
# the GIN index serves `@@` on the plain column, and ts_rank reads the stored vector instead
# of re-parsing every matching row's text (that re-parse was the whole cost).
_KEYWORD_SQL = """
SELECT id, text, ts_rank(text_search_tsv, {query}) AS rank, source_url,
       citation_urls, crawl_date, office_name, office_name_en, title, document_type, is_ocr,
       language, chunk_index, token_count
FROM chunks
WHERE text_search_tsv @@ {query}
ORDER BY rank DESC, id
LIMIT %s
"""


def build_keyword_query(terms: list[str], k: int, combine: str = DEFAULT_COMBINE) -> tuple[str, tuple]:
    """Return (sql, params) together, so they cannot drift apart.

    The tsquery expression appears TWICE in the SQL (WHERE and ts_rank), so every term needs
    two placeholders; building both values in this one function keeps that count in step."""
    if combine not in _COMBINE_OPERATORS:
        raise ValueError(f"combine must be one of {sorted(_COMBINE_OPERATORS)}, got {combine!r}")
    if not terms:
        raise ValueError("build_keyword_query needs at least one term")
    query = "(" + _COMBINE_OPERATORS[combine].join(["plainto_tsquery('simple', %s)"] * len(terms)) + ")"
    return _KEYWORD_SQL.format(query=query), (*terms, *terms, k)


def keyword_search(conn, query: str, k: int, *, combine: str = DEFAULT_COMBINE) -> list[Hit]:
    """Top-k chunks by ts_rank over the normalised text, best first. `conn` should be read-only.

    The query goes through the SAME normalise_for_search as the documents, then stop words
    are dropped. A query with no content terms returns [] (never 'match everything').
    Hit.score holds the ts_rank score here: it orders this list but is NOT comparable
    to a cosine similarity, which is why 015b fuses by rank position, not by score."""
    k = check_k(k)
    terms = extract_terms(query)
    if not terms:
        return []
    sql, params = build_keyword_query(terms, k, combine)
    rows = conn.execute(sql, params).fetchall()
    return [
        Hit(cid, float(rank), text, url, cites, crawled, office, office_en, title, dtype, ocr,
            lang, idx, tokens)
        for (cid, text, rank, url, cites, crawled, office, office_en, title, dtype, ocr, lang,
             idx, tokens) in rows
    ]


KEYWORD_INDEX = "idx_chunks_text_search_tsv"


def explain_keyword(conn, query: str, k: int, *, combine: str = DEFAULT_COMBINE) -> str | None:
    """EXPLAIN (no ANALYZE) of the very SQL keyword_search runs, or None if the query has no
    content terms. Shared by the eval guard and the test so both check the real statement."""
    terms = extract_terms(query)
    if not terms:
        return None
    sql, params = build_keyword_query(terms, check_k(k), combine)
    return "\n".join(r[0] for r in conn.execute("EXPLAIN " + sql, params))


def chunks_table_is_empty(conn) -> bool:
    """True when there is nothing to search. Named so it can be tested on a throwaway DB."""
    return conn.execute("SELECT EXISTS (SELECT 1 FROM chunks)").fetchone()[0] is False


# hnsw.ef_search for every vector query. Measured 2026-10-29 (29,827 chunks, 66 eval questions)
# against exact search at k=5: ef 40 (the Postgres default) recall@5 0.888 and URL-scored
# hit@5 23/47, MRR 0.355; ef 100 0.945; ef 200 0.958; ef 400 0.985 and hit@5 24/47, MRR 0.377,
# identical to exact, at ~3.5 ms/query (exact ~158 ms). The approximate graph differs on every
# index rebuild (up to +-2 questions moved), so a low value makes results depend on build luck.
# Raised 400 -> 1000 in 017b-6a, by measurement on hosted Neon (its graph is a different build
# from the local one): ef 400 gave vector hit@5 23/47, MRR 0.355 (recall@5 0.961 vs exact);
# ef 1000 gives 24/47, MRR 0.377 = exact. Cost: a 3-leg pipelined variant_search median
# 543 ms at ef 1000 vs 273 ms at ef 400 (20 questions, one reused connection, RTT ~125 ms).
# Locally ef 1000 moves a few lower-ranked chunks vs ef 400 but no metric.
HNSW_EF_SEARCH = 1000
# pgvector rejects hnsw.ef_search above 1000. The constant now equals the cap, so today every k
# gets 1000. The min(max(HNSW_EF_SEARCH, 2k), MAX) clamp in vector_search_many is kept on
# purpose: if HNSW_EF_SEARCH is ever lowered, large k still gets 2k candidates, capped here.
HNSW_EF_SEARCH_MAX = 1000
assert HNSW_EF_SEARCH <= HNSW_EF_SEARCH_MAX


# Connections that already had pgvector.psycopg.register_vector called (weak: no leak on close).
_VECTOR_REGISTERED: weakref.WeakSet = weakref.WeakSet()


def set_exact_mode(conn) -> None:
    """Forbid index scans for the current transaction so Postgres sorts every row.

    One shared helper: vector_search_many and the eval's EXPLAIN guard both call this, so the
    guard always verifies the very settings that produced the numbers rather than a
    hand-copied duplicate. set_config(..., true) is the bound-parameter form of SET LOCAL
    (transaction-local); unlike SET it is an ordinary SELECT, so it can ride in a pipeline."""
    conn.execute("SELECT set_config('enable_indexscan', 'off', true)")
    conn.execute("SELECT set_config('enable_bitmapscan', 'off', true)")


def vector_search(conn, vec: list[float], k: int, *, exact: bool = False) -> list[Hit]:
    """Top-k chunks by cosine similarity, best first. `conn` should be read-only.

    exact=True forbids the index so Postgres sorts every row: the true nearest neighbours,
    used by the eval to measure how much the approximate HNSW index loses (recall)."""
    return vector_search_many(conn, [vec], k, exact=exact)[0]


def vector_search_many(
    conn, vecs: Sequence[list[float]], k: int, *, exact: bool = False
) -> list[list[Hit]]:
    """One top-k list per vector, all sent in ONE network round trip (step 017b-6a).

    Why: on hosted Neon each round trip costs ~125 ms, and the old transaction + SET LOCAL +
    query took two of them. In a psycopg pipeline the statements are sent together and only
    one reply is awaited. The BEGIN/COMMIT of conn.transaction() go in the same pipeline, so
    the settings and every query share one transaction and the connection ends idle."""
    from pgvector import HalfVector
    from pgvector.psycopg import register_vector

    k = check_k(k)
    # register_vector asks the server for the vector types' OIDs: extra round trips, measured
    # ~800 ms per call on hosted Neon (more than the search itself). Once per connection is
    # enough, so remember which connections already have it.
    if conn not in _VECTOR_REGISTERED:
        register_vector(conn)
        _VECTOR_REGISTERED.add(conn)
    # The index never examines more candidates than ef_search, so a small value silently
    # loses recall; keep it >= 2k (covers fusion legs, k=FUSE_FETCH). An int built from
    # constants and the validated k, so the f-string below carries nothing else.
    ef = min(max(HNSW_EF_SEARCH, 2 * k), HNSW_EF_SEARCH_MAX)
    cursors = []
    with conn.transaction():  # set_config(..., true) lasts only until this ends
        with conn.pipeline():
            conn.execute(f"SELECT set_config('hnsw.ef_search', '{ef}', true)")
            if exact:
                set_exact_mode(conn)
            for vec in vecs:
                cursors.append(conn.execute(SEARCH_SQL, (HalfVector(vec), k)))
        # Results are readable only after the pipeline has synced (the inner with-block).
        # Transaction outside, pipeline inside: measured 256 ms vs 343 ms hosted for the
        # reverse nesting, and the commit still happens on block exit.
        return [[_row_to_hit(r) for r in cur.fetchall()] for cur in cursors]


def hybrid_search(
    conn, query: str, k: int, *, vec: list[float], fetch: int = FUSE_FETCH,
    combine: str = DEFAULT_COMBINE,
) -> list[FusedHit]:
    """Vector + keyword search fused by reciprocal rank (step 015b-2). `conn` should be read-only.

    The query vector is passed in, not computed here, so embedding and querying can be timed
    apart (as the eval does). Each leg fetches more than k because fusion can only reorder
    what it is given; max(fetch, k) because fewer than k could never fill k results.
    Legs are listed vector first so "vector" wins a best-rank tie."""
    check_k(k)
    n = max(fetch, k)
    legs = {
        "vector": vector_search(conn, vec, n),
        "keyword": keyword_search(conn, query, n, combine=combine),
    }
    return fuse(legs, limit=k)


def variant_search(
    conn, query: str, k: int, *, vecs: Mapping[int, list[float]], fetch: int = FUSE_FETCH,
    include_keyword: bool, combine: str = DEFAULT_COMBINE, variants: Sequence[str] | None = None,
    exact: bool = False,
) -> list[FusedHit]:
    """Alias-expanded search (step 015c-2): one leg per query variant, fused by rank position.

    `variants` defaults to expand_query(query); element 0 is always the original query. `vecs`
    maps variant index -> that variant's query vector (passed in, as in hybrid_search, so the
    caller can time embedding apart). Legs are named "vector:N" and, when include_keyword is
    true, "keyword:N", N being the index into the variants list.

    Vector legs are listed first so the original query's "vector:0" wins a best-rank tie.
    A keyword leg that returns nothing is left out rather than passed in as an empty list:
    it would add nothing to the score, and an absent leg is clearer in FusedHit.ranks."""
    check_k(k)
    if variants is None:
        variants = expand_query(query)
    bad = [i for i in vecs if not 0 <= i < len(variants)]
    if bad:
        raise ValueError(f"vecs has indexes {bad} outside the {len(variants)} variant(s)")
    n = max(fetch, k)
    legs: dict[str, list[Hit]] = {}
    order = sorted(vecs)
    if include_keyword:
        # Deliberately not pipelined yet: the keyword (RRF) path keeps one query per call.
        for i in order:
            legs[f"vector:{i}"] = vector_search(conn, vecs[i], n, exact=exact)
        for i in order:
            hits = keyword_search(conn, variants[i], n, combine=combine)
            if hits:
                legs[f"keyword:{i}"] = hits
    else:
        # All legs in ONE pipeline: one round trip however many variants (017b-6a).
        results = vector_search_many(conn, [vecs[i] for i in order], n, exact=exact)
        legs = {f"vector:{i}": hits for i, hits in zip(order, results)}
        # All legs are cosine from one model, so compare scores directly (017b-3). Any
        # keyword leg keeps RRF below: ts_rank is not on the cosine scale.
        return fuse_max_score(legs, limit=k)
    return fuse(legs, limit=k)


def _connect(target: str):
    import psycopg

    from db.migrate import get_target_url  # also runs the host guard

    conn = psycopg.connect(get_target_url(target), connect_timeout=15)
    # Why read-only: a retrieval path must be unable to modify the corpus, even by accident
    # (a coding bug) or through a crafted query. Postgres then rejects any write itself,
    # so safety does not depend on every query we ever write being correct. Set before any
    # transaction starts, because the flag cannot change mid-transaction.
    conn.read_only = True
    return conn


def _needs_backend(query: str, cache: VectorCache | None) -> bool:
    """True when the query vector is not cached, so the model must be loaded."""
    return cache is None or cache_key(query) not in cache.cached_keys(
        MODEL_NAME, MODEL_REVISION
    )


def search(query: str, k: int, *, target: str = "local") -> list[Hit]:
    """Convenience path: embed (cached), connect, search."""
    check_k(k)
    cache = VectorCache(QUERY_CACHE_PATH)
    try:
        backend = None
        if _needs_backend(query, cache):
            from rag.embeddings import get_backend

            backend = get_backend()
        vec = embed_query(query, backend=backend, cache=cache)
    finally:
        cache.close()
    with _connect(target) as conn:
        return vector_search(conn, vec, k)


def _excerpt(text: str, chars: int) -> str:
    one_line = " ".join(text.split())
    return one_line if len(one_line) <= chars else one_line[:chars].rstrip() + "..."


def _provenance(ranks: dict[str, int]) -> str:
    """'vector 3, keyword 11' or 'keyword only': which legs found a fused chunk."""
    text = ", ".join(f"{leg} {r}" for leg, r in ranks.items())
    return f"{next(iter(ranks))} only" if len(ranks) == 1 else text


def _print_hit(rank: int, h: Hit, chars: int, fused: FusedHit | None = None) -> None:
    # Label by office_name, not URL host: 19,014 chunks share the CDN host giwmscdnone.gov.np
    # across several publishers, so the host would mislead.
    if fused is None:
        print(f"{rank}. [{h.score:.4f}] {h.office_name}")
    else:  # h.score is one leg's raw score and is not shown: rrf_score is the ordering value.
        # NOTE (017b-3): for vector-only alias fusion rrf_score is the best cosine, not an RRF
        # sum; the "rrf" label is kept so the output format does not change.
        print(f"{rank}. [rrf {fused.rrf_score:.5f}; {_provenance(fused.ranks)}] {h.office_name}")
    print(f"   title: {h.title}")
    print(f"   source: {h.source_url}")
    if h.citation_urls:
        print(f"   also cite: {', '.join(h.citation_urls)}")
    meta = f"crawled: {h.crawl_date}"
    if h.document_type:
        meta += f" | type: {h.document_type}"
    if h.is_ocr:
        meta += " | OCR (text may be unreliable)"
    print(f"   {meta}")
    print(f"   {_excerpt(h.text, chars)}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m rag.search", description="Vector search.")
    parser.add_argument("query")
    parser.add_argument("--k", type=int, default=5)
    parser.add_argument("--target", choices=["local", "hosted"], default="local")
    # default stays "vector" so existing invocations behave exactly as before
    parser.add_argument("--mode", choices=["vector", "keyword", "hybrid"], default="vector")
    parser.add_argument("--no-cache", action="store_true", help="skip the query-vector cache")
    parser.add_argument("--chars", type=int, default=300, help="excerpt length")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        check_k(args.k)
    except ValueError as exc:
        parser.error(str(exc))
    if args.chars < 1:  # a negative slice would silently chop the excerpt from the end
        parser.error(f"--chars must be a positive integer, got {args.chars}")

    vec: list[float] | None = None
    t_load = t_embed = 0.0
    if args.mode != "keyword":  # keyword search needs no query vector, so no model either
        cache = None if args.no_cache else VectorCache(QUERY_CACHE_PATH)
        try:
            backend = None
            if _needs_backend(args.query, cache):
                # Loading is lazy inside the backend; a throwaway embed forces it so the load is
                # timed apart from the real embed (they differ by orders of magnitude).
                from rag.embeddings import get_backend

                t0 = time.perf_counter()
                backend = get_backend()
                backend.embed(["warm-up"], batch_size=1)
                t_load = time.perf_counter() - t0
            t0 = time.perf_counter()
            vec = embed_query(args.query, backend=backend, cache=cache)
            t_embed = time.perf_counter() - t0
        finally:
            if cache is not None:
                cache.close()

    # connect and query are timed separately: on the hosted database connect is dominated by
    # the ~78 ms round trip to Singapore while the indexed query is ~0.5 ms server-side, so
    # one combined number would report a network cost as a database cost.
    t0 = time.perf_counter()
    with _connect(args.target) as conn:  # the URL is never printed
        if chunks_table_is_empty(conn):
            print("error: the chunks table is empty; nothing to search.", file=sys.stderr)
            return 1
        t_connect = time.perf_counter() - t0
        t0 = time.perf_counter()
        fused: list[FusedHit | None]
        if args.mode == "hybrid":
            fused = hybrid_search(conn, args.query, args.k, vec=vec)
            hits = [f.hit for f in fused]
        elif args.mode == "keyword":
            hits = keyword_search(conn, args.query, args.k)
            fused = [None] * len(hits)
        else:
            hits = vector_search(conn, vec, args.k)
            fused = [None] * len(hits)
        t_query = time.perf_counter() - t0

    for rank, (h, f) in enumerate(zip(hits, fused), 1):
        _print_hit(rank, h, args.chars, f)
    embed_part = (
        "model load skipped (keyword mode) | embed skipped"
        if args.mode == "keyword"
        else f"model load {t_load:.2f}s | embed {t_embed:.2f}s"
    )
    print(f"\n{embed_part} | connect {t_connect:.2f}s | query {t_query:.2f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
