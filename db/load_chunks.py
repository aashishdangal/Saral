r"""Load the local Postgres from the embedding cache (step 013b).

    .venv\Scripts\python.exe -m db.load_chunks --dry-run     verify and report, write nothing
    .venv\Scripts\python.exe -m db.load_chunks --yes         truncate and reload (local DB)

WHAT IT DOES. Reads the same chunks.jsonl files as rag/embed_run.py, applies the same
rag/selection.py gate, looks every kept chunk's vector up in data/embeddings/cache.sqlite and
writes documents + chunks (with halfvec embeddings) to the database in DATABASE_URL. It never
runs the embedding model: the vectors are all cached (013a).

THREE PHASES.
  A. Build and verify, writing NOTHING. Any problem prints a count plus a few examples and
     exits 1. We verify rather than trust, because the load is a TRUNCATE: a half-wrong load
     would replace a good database with a bad one.
  B. Write (only with --yes): drop the HNSW index, truncate, COPY documents and chunks in ONE
     transaction, then (outside it) rebuild the index and ANALYZE.
  C. Report PASS/FAIL checks on what was actually stored.

A FULL RELOAD, ON PURPOSE. The load truncates and rewrites everything instead of upserting by
content_hash. At ~8,700 documents that costs seconds, and it avoids step 004's stale-metadata
trap: a re-crawl changes a document's crawl_date, and chunks that are not rewritten keep citing
the old date. Incremental upsert comes in 013c, when a hosted database makes a reload costly.

RESTATED RULE (document_type). Step 004's schema comment says "do not upload unclassified
chunks". Taken literally that would block almost the whole corpus: document_type is NULL on all
but 318 of 36,644 chunks. So the rule is restated here: rag/selection.py is the gate that
decides what is worth uploading, and document_type is a nullable ANNOTATION, not a gate.

NUL CHARACTERS. A NUL (the character code 0) in a string is proof that a character was lost
upstream (step 008b), and Postgres TEXT cannot store it anyway. We fail loudly at this boundary
and never strip it: silently deleting it would hide the upstream bug.

RECOVERABLE STATE. The rows are committed BEFORE the HNSW index is rebuilt. If the build fails
or is interrupted (Ctrl-C), the database holds all the chunks but no idx_chunks_embedding_hnsw,
and db.migrate will never recreate it (migration 001 is already recorded as applied). The tool
says so and exits 1; rerunning `python -m db.load_chunks --target <same target> --yes` is a full reload and fixes it.

Exit codes: 0 everything passed; 1 verification failed, could not run, or a check failed.
"""

from __future__ import annotations

import argparse
import sys
import time
from collections import defaultdict
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

from db.migrate import TARGET_ENV_VARS, get_target_url
from rag.embed_run import CACHE_PATH, VectorCache, cache_key, embed_text, load_chunks
from rag.embeddings import EMBEDDING_DIM, MODEL_NAME, MODEL_REVISION, cosine
from rag.normalise import normalise_for_search
from rag.selection import kept_chunks, select

# Stored on every chunk row. model@revision, so a vector from other weights is detectable in
# Postgres the same way the cache detects one. Built from constants: no 2 GB model load.
EMBEDDING_MODEL = f"{MODEL_NAME}@{MODEL_REVISION}"

# Fields every chunk of one document must agree on (they are document-level, copied onto chunks).
DOC_FIELDS = (
    "title", "crawl_date", "office_name_ne", "office_name_en", "government_level",
    "province", "district", "local_level", "document_type", "language", "is_ocr",
)
MIN_COSINE = 0.9999  # float32 -> float16 round trip must stay at least this close
ROUND_TRIP_SAMPLES = 20
EXAMPLES = 3

DOCUMENT_COLUMNS = (
    "source_url, title, crawl_date, content_hash, office_name, office_name_en, "
    "government_level, province, district, local_level, document_type, language, is_ocr, "
    "citation_urls"
)
CHUNK_COLUMNS = (
    "document_id, chunk_index, text, token_count, embedding, embedding_model, government_level, "
    "province, district, local_level, language, source_url, crawl_date, office_name, "
    "office_name_en, title, is_ocr, document_type, citation_urls, text_search"
)


class LoadError(RuntimeError):
    """Phase A found problems. The message lists them."""


# --- Phase A: verification (pure logic, no database) -------------------------------------------
def _examples(items: list) -> str:
    shown = ", ".join(str(i)[:120] for i in items[:EXAMPLES])
    return f"{shown}{' ...' if len(items) > EXAMPLES else ''}"


def group_documents(kept: list[dict]) -> dict[tuple[str, str], list[dict]]:
    """Chunks grouped by (content_hash, source_url): one group per document."""
    groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for chunk in kept:
        groups[(chunk["content_hash"], chunk["source_url"])].append(chunk)
    return groups


def _strings(value) -> Iterator[str]:
    """Every str inside a field value (strings, and the items of a list such as citation_urls)."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _strings(item)


def dropped_indices(decisions) -> dict[str, set[int]]:
    """source_url -> chunk_index values a selection rule deliberately dropped.

    Taken from the very select() call that produced `kept`. Rule 4 (raw Preeti) can drop single
    chunks out of a document, so a kept document no longer has a contiguous 0..n-1. The indices
    are NOT renumbered: (source_url, chunk_index) is chunk identity for search, fusion and the
    eval verdicts, and a gap is simply true - that chunk was Preeti.
    """
    out: dict[str, set[int]] = defaultdict(set)
    for d in decisions:
        if not d.kept:
            out[d.chunk["source_url"]].add(d.chunk["chunk_index"])
    return out


def verify_chunks(kept: list[dict], dropped: dict[str, set[int]] | None = None) -> list[str]:
    """Check everything Phase A can check without the cache. Returns problem descriptions.

    `dropped` is the deliberately-dropped indices per source_url (see dropped_indices). A gap in
    a document's chunk_index is fine when a selection rule explains it; an UNEXPLAINED gap means
    a chunk went missing between chunking and loading and stays fatal.
    """
    dropped = dropped or {}
    problems: list[str] = []
    groups = group_documents(kept)

    # documents.source_url is UNIQUE and a document's identity is its content_hash, so the
    # two must map 1:1. Either direction breaking means a document would be merged or split.
    urls_by_hash: dict[str, set[str]] = defaultdict(set)
    hashes_by_url: dict[str, set[str]] = defaultdict(set)
    for content_hash, url in groups:
        urls_by_hash[content_hash].add(url)
        hashes_by_url[url].add(content_hash)
    bad = [h for h, u in urls_by_hash.items() if len(u) > 1]
    if bad:
        problems.append(f"{len(bad)} content_hash value(s) map to more than one source_url: "
                        + _examples(bad))
    bad = [u for u, h in hashes_by_url.items() if len(h) > 1]
    if bad:
        problems.append(f"{len(bad)} source_url value(s) map to more than one content_hash: "
                        + _examples(bad))

    disagree, gaps, bad_dates, empty_office = [], [], [], []
    for (_content_hash, url), chunks in groups.items():
        for field in DOC_FIELDS:
            if len({repr(c.get(field)) for c in chunks}) > 1:
                disagree.append(f"{url} ({field})")
                break
        # Kept + deliberately dropped must tile 0..n-1 exactly. A kept index that is also in the
        # dropped set (or repeated) breaks the tiling too, so it is caught as well.
        explained = sorted([c["chunk_index"] for c in chunks] + sorted(dropped.get(url, ())))
        if explained != list(range(len(explained))):
            gaps.append(url)
        try:
            datetime.fromisoformat(chunks[0]["crawl_date"])
        except (TypeError, ValueError):
            bad_dates.append(f"{url} ({chunks[0].get('crawl_date')!r})")
        if not (chunks[0].get("office_name_ne") or "").strip():
            empty_office.append(url)
    if disagree:
        problems.append(f"{len(disagree)} document(s) whose chunks disagree on a "
                        f"document-level field: {_examples(disagree)}")
    if gaps:
        problems.append(f"{len(gaps)} document(s) with an UNEXPLAINED chunk_index gap or repeat "
                        "(kept + deliberately dropped chunks are not exactly 0..n-1, so a chunk "
                        "went missing between chunking and loading): " + _examples(gaps))
    if bad_dates:
        problems.append(f"{len(bad_dates)} document(s) with an unparseable crawl_date: "
                        + _examples(bad_dates))
    if empty_office:
        problems.append(f"{len(empty_office)} document(s) with an empty office_name_ne: "
                        + _examples(empty_office))

    nul = []
    for chunk in kept:
        for field, value in chunk.items():
            if any("\x00" in s for s in _strings(value)):
                nul.append(f"{chunk['source_url']} #{chunk['chunk_index']} ({field})")
    if nul:
        problems.append(f"{len(nul)} string field(s) contain a NUL character (a lost "
                        f"character upstream; not stripped): {_examples(nul)}")
    return problems


def check_cache(kept: list[dict], cache: VectorCache) -> list[str]:
    """Every kept chunk must have a vector for the pinned model+revision, EMBEDDING_DIM long.

    Vectors are fetched one at a time and dropped again: 36k Python lists of 1024 floats would
    take over a gigabyte of RAM, and Phase B re-reads them as it writes anyway.
    """
    problems: list[str] = []
    needed = {cache_key(embed_text(c)) for c in kept}
    present = cache.cached_keys(MODEL_NAME, MODEL_REVISION)
    missing = sorted(needed - present)
    if missing:
        problems.append(f"{len(missing)} of {len(needed)} embedded strings are missing from the "
                        f"cache for {EMBEDDING_MODEL}: {_examples([m[:12] for m in missing])}")
    wrong_dim = []
    for key in sorted(needed & present):
        vec = cache.get(key)
        if vec is None or len(vec) != EMBEDDING_DIM:
            wrong_dim.append(f"{key[:12]} (len {None if vec is None else len(vec)})")
    if wrong_dim:
        problems.append(f"{len(wrong_dim)} cached vector(s) are not {EMBEDDING_DIM}-dim: "
                        + _examples(wrong_dim))
    return problems


def phase_a(
    kept: list[dict], cache: VectorCache, dropped: dict[str, set[int]] | None = None
) -> None:
    """Raise LoadError listing every problem found. Writes nothing anywhere."""
    problems = verify_chunks(kept, dropped) + check_cache(kept, cache)
    if problems:
        raise LoadError("\n".join(f"  - {p}" for p in problems))


# --- Row building ----------------------------------------------------------------------------
def normalize_citation_urls(urls: list[str] | None, source_url: str) -> list[str] | None:
    """NULL when the row would cite only its own source_url (~99% of rows), else sorted list."""
    if not urls or set(urls) <= {source_url}:
        return None
    return sorted(set(urls))


def document_rows(kept: list[dict]) -> list[tuple]:
    """One tuple per document, in DOCUMENT_COLUMNS order. Fields come from the first chunk
    (Phase A proved the chunks agree). citation_urls is the union over the document's chunks."""
    rows = []
    for (content_hash, url), chunks in group_documents(kept).items():
        first = min(chunks, key=lambda c: c["chunk_index"])
        urls = {u for c in chunks for u in (c.get("citation_urls") or [])}
        rows.append((
            url, first["title"], first["crawl_date"], content_hash,
            first["office_name_ne"],  # documents.office_name holds the NEPALI name
            first["office_name_en"], first["government_level"], first["province"],
            first["district"], first["local_level"], first["document_type"],
            first["language"], first["is_ocr"],
            normalize_citation_urls(sorted(urls), url),
        ))
    return rows


def vector_text(vec: list[float]) -> str:
    """pgvector's text form '[a,b,...]'. %.9g is enough digits to round-trip a float32."""
    return "[" + ",".join(f"{x:.9g}" for x in vec) + "]"


def chunk_rows(kept: list[dict], doc_ids: dict[str, int], cache: VectorCache) -> Iterator[tuple]:
    """One tuple per chunk, in CHUNK_COLUMNS order. A generator: vectors are fetched as COPY
    consumes the rows. Chunks sharing an embedded string each get their OWN row (and copy of
    the vector). `text` is stored UNCHANGED: the vector covers embed_prefix + text, the stored
    text does not, and that is intentional."""
    for c in kept:
        vec = cache.get(cache_key(embed_text(c)))
        yield (
            doc_ids[c["source_url"]], c["chunk_index"], c["text"], c.get("token_count"),
            vector_text(vec), EMBEDDING_MODEL, c["government_level"], c["province"],
            c["district"], c["local_level"], c["language"], c["source_url"], c["crawl_date"],
            c["office_name_ne"], c["office_name_en"], c["title"], c["is_ocr"],
            c["document_type"], normalize_citation_urls(c.get("citation_urls"), c["source_url"]),
            # Matching copy only: `text` above stays the original for display and citation.
            normalise_for_search(c["text"]),
        )


# --- Phase B: write --------------------------------------------------------------------------
def check_schema(conn) -> None:
    """Migration 002, 003 and 004 columns must exist BEFORE we truncate anything."""
    have = {
        (t, c) for t, c in conn.execute(
            "SELECT table_name, column_name FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name IN ('documents', 'chunks')"
        )
    }
    missing = [f"{t}.{c}" for t in ("documents", "chunks")
               for c in ("citation_urls", "office_name_en") if (t, c) not in have]
    if ("chunks", "text_search") not in have:  # migration 003
        missing.append("chunks.text_search")
    # Migration 004: generated from text_search, so it is checked here but never written.
    if ("chunks", "text_search_tsv") not in have:
        missing.append("chunks.text_search_tsv")
    if missing:
        raise LoadError(f"missing column(s) {', '.join(missing)}: run python -m db.migrate first")


def load_rows(conn, kept: list[dict], cache: VectorCache) -> float:
    """Drop HNSW, truncate, COPY documents and chunks, all in ONE transaction. Returns seconds.

    On any failure the transaction rolls back, and because DROP INDEX is transactional in
    Postgres the old rows AND the old index come back untouched."""
    check_schema(conn)
    conn.rollback()  # end the implicit read transaction so conn.transaction() is a real one
    start = time.monotonic()
    with conn.transaction():
        # Dropping the index first makes the load fast: with it present, every inserted row
        # would be added to the graph one by one; building once afterwards is much quicker.
        conn.execute("DROP INDEX IF EXISTS idx_chunks_embedding_hnsw")
        # CASCADE: chunks has a foreign key to documents, so they go together.
        conn.execute("TRUNCATE documents CASCADE")
        with (
            conn.cursor() as cur,
            cur.copy(f"COPY documents ({DOCUMENT_COLUMNS}) FROM STDIN") as copy,
        ):
            for row in document_rows(kept):
                copy.write_row(row)
        doc_ids = dict(conn.execute("SELECT source_url, id FROM documents").fetchall())
        # The embedding goes in as pgvector's text form and Postgres parses it into a
        # halfvec; that avoids any clash between COPY and the Python adapter.
        with (
            conn.cursor() as cur,
            cur.copy(f"COPY chunks ({CHUNK_COLUMNS}) FROM STDIN") as copy,
        ):
            for row in chunk_rows(kept, doc_ids, cache):
                copy.write_row(row)
    return time.monotonic() - start


def rebuild_index(conn) -> dict:
    """Rebuild HNSW and ANALYZE. Returns timings in seconds.

    Deliberately OUTSIDE load_rows' transaction, so the (committed) data survives if the build
    fails or is interrupted. db.migrate will not do this for us: migration 001 is already
    recorded as applied, so it never re-runs its CREATE INDEX (see the warning in that file)."""
    timings: dict[str, float] = {}
    start = time.monotonic()
    # The vector graph is only ~75 MB (36,644 chunks x 1024 dims x 2 bytes as halfvec), so
    # 512 MB lets it build in memory with room to spare, and stays within Neon's guidance of
    # <= 50-60% of compute RAM on the free plan's small computes (default there is 64 MB).
    conn.execute("SET maintenance_work_mem = '512MB'")
    conn.execute(
        "CREATE INDEX idx_chunks_embedding_hnsw ON chunks USING hnsw (embedding halfvec_cosine_ops)"
    )
    conn.commit()
    timings["hnsw"] = time.monotonic() - start
    start = time.monotonic()
    conn.execute("ANALYZE documents")
    conn.execute("ANALYZE chunks")
    conn.commit()
    timings["analyze"] = time.monotonic() - start
    return timings


def write_database(conn, kept: list[dict], cache: VectorCache) -> dict:
    """load_rows + rebuild_index in one call. Returns timings in seconds."""
    return {"load": load_rows(conn, kept, cache), **rebuild_index(conn)}


# --- Phase C: report -------------------------------------------------------------------------
class Report:
    def __init__(self) -> None:
        self.failures = 0

    def check(self, condition: bool, message: str) -> None:
        if not condition:
            self.failures += 1
        print(f"{'PASS' if condition else 'FAIL':5} {message}", flush=True)


def spread(n: int, k: int) -> list[int]:
    """k indices spread evenly over range(n) (all of them if n <= k)."""
    return list(range(n)) if n <= k else [i * n // k for i in range(k)]


def run_checks(conn, kept: list[dict], cache: VectorCache, report: Report) -> None:
    from pgvector import HalfVector
    from pgvector.psycopg import register_vector

    register_vector(conn)
    n_docs = conn.execute("SELECT count(*) FROM documents").fetchone()[0]
    n_chunks = conn.execute("SELECT count(*) FROM chunks").fetchone()[0]
    n_expected_docs = len(group_documents(kept))
    report.check(n_docs == n_expected_docs, f"documents: {n_docs} rows (expected {n_expected_docs})")
    report.check(n_chunks == len(kept), f"chunks: {n_chunks} rows (expected {len(kept)})")

    nulls = conn.execute("SELECT count(*) FROM chunks WHERE embedding IS NULL").fetchone()[0]
    report.check(nulls == 0, f"chunks with a NULL embedding: {nulls}")
    bad_dim = conn.execute(
        "SELECT count(*) FROM chunks WHERE vector_dims(embedding) <> %s", (EMBEDDING_DIM,)
    ).fetchone()[0]
    report.check(bad_dim == 0, f"stored embeddings that are not {EMBEDDING_DIM}-dim: {bad_dim}")

    # float32 (cache) -> float16 (halfvec): verify the narrowing instead of assuming it.
    worst = 1.0
    for i in spread(len(kept), ROUND_TRIP_SAMPLES):
        chunk = kept[i]
        row = conn.execute(
            "SELECT embedding FROM chunks WHERE source_url = %s AND chunk_index = %s",
            (chunk["source_url"], chunk["chunk_index"]),
        ).fetchone()
        original = cache.get(cache_key(embed_text(chunk)))
        worst = min(worst, cosine(row[0].to_list(), original) if row else 0.0)
    report.check(worst >= MIN_COSINE,
                 f"halfvec round trip, worst cosine over {ROUND_TRIP_SAMPLES} samples: "
                 f"{worst:.6f} (need >= {MIN_COSINE})")

    # A chunk's own stored vector must find itself first. Pick one whose embedded string is
    # unique, otherwise an identical twin could legitimately tie for first place.
    counts: dict[str, int] = defaultdict(int)
    for c in kept:
        counts[cache_key(embed_text(c))] += 1
    probe = next((c for c in kept[len(kept) // 2:] if counts[cache_key(embed_text(c))] == 1),
                 kept[0])
    row = conn.execute(
        "SELECT id, embedding FROM chunks WHERE source_url = %s AND chunk_index = %s",
        (probe["source_url"], probe["chunk_index"]),
    ).fetchone()
    first = conn.execute(
        "SELECT id FROM chunks ORDER BY embedding <=> %s LIMIT 1", (HalfVector(row[1].to_list()),)
    ).fetchone()
    report.check(first is not None and first[0] == row[0],
                 f"nearest neighbour of chunk id {row[0]} is itself (got {first and first[0]})")

    mb = 1024 * 1024
    index_exists = conn.execute(
        "SELECT 1 FROM pg_indexes WHERE indexname = 'idx_chunks_embedding_hnsw'"
    ).fetchone()
    report.check(index_exists is not None, "HNSW index idx_chunks_embedding_hnsw exists")
    if index_exists:
        sizes = conn.execute(
            """SELECT pg_total_relation_size('documents'), pg_total_relation_size('chunks'),
                      pg_relation_size('idx_chunks_embedding_hnsw'),
                      pg_database_size(current_database())"""
        ).fetchone()
        print(f"      documents (with indexes): {sizes[0] / mb:.1f} MB")
        print(f"      chunks (with indexes):    {sizes[1] / mb:.1f} MB")
        print(f"      HNSW index alone:         {sizes[2] / mb:.1f} MB")
        total = sizes[3] / mb
        level = "over" if total >= 800 else "under"
        print(f"      whole database:           {total:.1f} MB  ({level} CLAUDE.md's 800 MB alert level)")


# --- CLI -------------------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m db.load_chunks", description="Load the local Postgres from the cache."
    )
    parser.add_argument("--yes", action="store_true", help="required to write: it TRUNCATES")
    parser.add_argument("--dry-run", action="store_true", help="verify and report, write nothing (wins over --yes)")
    parser.add_argument("--target", choices=sorted(TARGET_ENV_VARS), default="local",
                        help="database to write to (default: local)")
    parser.add_argument("--cache", type=Path, default=CACHE_PATH)
    parser.add_argument("--processed-root", type=Path, help="default: data/processed")
    args = parser.parse_args(argv)

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    if not args.yes and not args.dry_run:
        print("Refusing to run: this TRUNCATES documents and chunks. Pass --yes to load, "
              "or --dry-run to only verify.", file=sys.stderr)
        return 1

    # Resolve + guard the target now, before any slow work and before any connection,
    # so a wrong flag/URL pairing costs nothing. Also done for --dry-run to prove the wiring.
    url = get_target_url(args.target)

    processed = args.processed_root
    if processed is None:
        from processing.run_paths import processed_root

        processed = processed_root()

    start = time.monotonic()
    chunks = load_chunks(processed)
    if not chunks:
        print(f"error: no chunks.jsonl files found under {processed}", file=sys.stderr)
        return 1
    decisions = select(chunks)
    kept = kept_chunks(decisions)
    dropped = dropped_indices(decisions)
    if not args.cache.exists():
        print(f"error: cache not found: {args.cache}", file=sys.stderr)
        return 1
    cache = VectorCache(args.cache)
    try:
        try:
            phase_a(kept, cache, dropped)
        except LoadError as exc:
            print(f"Phase A FAILED, nothing was written:\n{exc}", file=sys.stderr)
            return 1
        print(f"Phase A PASS: {len(kept)} chunks, {len(group_documents(kept))} documents, "
              f"all vectors cached ({time.monotonic() - start:.1f}s)")
        if args.dry_run:
            print("--dry-run: nothing written.")
            return 0
        # Say which database is about to be TRUNCATED so the operator can see it.
        print(f"Target: {args.target} - about to TRUNCATE and reload this database.")
        return _write_and_report(kept, cache, url, args.target)
    finally:
        cache.close()


def rerun_command(target: str) -> str:
    """The command an operator should copy after a failure. It MUST carry the target:
    without it, a failed hosted load would send them to TRUNCATE the local database."""
    return f"python -m db.load_chunks --target {target} --yes"


def _write_and_report(kept: list[dict], cache: VectorCache, url: str, target: str) -> int:
    import psycopg

    # Any psycopg error (bad URL, refused connection, SQL failure) becomes one clean line.
    # str(exc).splitlines()[0] keeps it to libpq's first line, never a traceback.
    def first_line(exc) -> str:
        return (str(exc).splitlines() or [type(exc).__name__])[0]

    try:
        conn = psycopg.connect(url)
    except psycopg.Error as exc:
        print(f"Could not connect to the database: {first_line(exc)}", file=sys.stderr)
        return 1
    n_docs, n_chunks = len(group_documents(kept)), len(kept)
    with conn:
        try:
            load_seconds = load_rows(conn, kept, cache)
        except LoadError as exc:
            print(f"Nothing was changed: {exc}", file=sys.stderr)
            return 1
        except (psycopg.Error, KeyboardInterrupt) as exc:
            print("Phase B FAILED or interrupted during the load; the transaction rolled back, "
                  f"the previous data and index are intact. {first_line(exc)}", file=sys.stderr)
            return 1
        try:
            timings = rebuild_index(conn)
        except (psycopg.Error, KeyboardInterrupt) as exc:
            print(f"Data is committed ({n_docs} documents, {n_chunks} chunks) but "
                  f"idx_chunks_embedding_hnsw is MISSING. Rerun: {rerun_command(target)} "
                  f"({first_line(exc)})", file=sys.stderr)
            return 1
        print(f"Phase B done: load {load_seconds:.1f}s, HNSW build {timings['hnsw']:.1f}s, "
              f"analyze {timings['analyze']:.1f}s")
        report = Report()
        try:
            run_checks(conn, kept, cache, report)
        except psycopg.Error as exc:
            print(f"FAIL  report checks could not run: {first_line(exc)}", file=sys.stderr)
            return 1
    print("No failures." if report.failures == 0 else f"{report.failures} check(s) FAILED.")
    return 0 if report.failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
