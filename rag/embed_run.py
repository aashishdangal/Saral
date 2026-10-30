r"""Select chunks and embed them into a local, resumable cache (step 013a).

    .venv\Scripts\python.exe -m rag.embed_run --dry-run
    .venv\Scripts\python.exe -m rag.embed_run --limit 24 --batch-size 8
    .venv\Scripts\python.exe -m rag.embed_run

Reads every data/processed/*/*/chunks/chunks.jsonl, applies rag/selection.py, embeds what is
kept, and stores the vectors in data/embeddings/cache.sqlite. It writes nothing to Postgres;
uploading is step 013b.

Built to be left running for hours and killed at any moment:
  * every batch is committed before the next starts, so a kill loses at most one batch;
  * a rerun reads which keys are cached and embeds only the rest (a finished run is a no-op);
  * Ctrl-C / SIGTERM finish the current batch, commit, report and exit 2.

Exit codes: 0 every targeted chunk is cached; 1 could not run (no chunks, bad arguments, model
would not load); 2 ran but did not finish (interrupted or a batch failed). Exit 2 leaves a valid,
merely incomplete cache.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import signal
import sqlite3
import struct
import sys
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from rag.embeddings import DEFAULT_BATCH_SIZE, EMBEDDING_DIM, MODEL_REVISION
from rag.selection import (
    RULE_CLASS,
    RULE_CROSS_SITE,
    RULE_DAMAGE,
    RULE_PERSONAL_DATA,
    RULE_RAW_PREETI,
    RULE_SUPERSEDED,
    Decision,
    held_for_review,
    kept_chunks,
    recovered_reocr,
    reocr_queue,
    select,
    unaccounted_reocr,
)

CACHE_PATH = Path(__file__).resolve().parent.parent / "data" / "embeddings" / "cache.sqlite"
# A model that fails every batch (out of memory, say) would otherwise grind through all 36k
# chunks logging errors. Stop early; the cache stays valid and the cause is in the log.
MAX_CONSECUTIVE_FAILURES = 3

EXIT_OK, EXIT_CANNOT_RUN, EXIT_INCOMPLETE = 0, 1, 2


class EmbedRunError(RuntimeError):
    """The run cannot start (exit 1)."""


# --- what gets embedded -------------------------------------------------------------------
def embed_text(chunk: dict) -> str:
    """The exact string the model sees: embed_prefix, a blank line, then the chunk text.

    The developer decided to embed the prefix. `text` is stored in the database unchanged, so
    the vector deliberately covers slightly more than the stored text.
    """
    prefix = chunk.get("embed_prefix")
    return f"{prefix}\n\n{chunk['text']}" if prefix is not None else chunk["text"]


def cache_key(text: str) -> str:
    """sha256 of the embedded string. Content-addressed on purpose: re-chunking later only
    re-embeds chunks whose embedded string actually changed (003: the real cost is
    re-embedding, not embedding). Metadata, ids and URLs are not part of the key."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_chunks(processed: Path) -> list[dict]:
    """Every chunk under processed/<site>/<run>/chunks/chunks.jsonl, tagged with its `site`."""
    chunks: list[dict] = []
    for path in sorted(processed.glob("*/*/chunks/chunks.jsonl")):
        site = path.parents[2].name
        with path.open(encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    chunk = json.loads(line)
                    chunk["site"] = site
                    chunks.append(chunk)
    return chunks


# --- the cache ----------------------------------------------------------------------------
def pack_vector(vec: list[float]) -> bytes:
    return struct.pack(f"<{len(vec)}f", *vec)  # little-endian float32


def unpack_vector(blob: bytes) -> list[float]:
    return list(struct.unpack(f"<{len(blob) // 4}f", blob))


class VectorCache:
    """One SQLite table of vectors keyed by sha256 of the embedded string."""

    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.db = sqlite3.connect(path)
        # WAL: a kill mid-write leaves the last committed state intact, never a torn row.
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS vectors ("
            "key TEXT PRIMARY KEY, dim INTEGER NOT NULL, model TEXT NOT NULL, "
            "revision TEXT NOT NULL, vec BLOB NOT NULL)"
        )
        self.db.commit()

    def cached_keys(self, model: str, revision: str) -> set[str]:
        """Keys embedded by THIS model and revision. A row from other weights does not count:
        its vector is not comparable, so it is embedded again and replaced."""
        rows = self.db.execute(
            "SELECT key FROM vectors WHERE model = ? AND revision = ?", (model, revision)
        )
        return {r[0] for r in rows}

    def put_many(self, rows: list[tuple[str, list[float]]], model: str, revision: str) -> None:
        """Insert a whole batch in ONE transaction: all of it lands or none of it."""
        with self.db:
            self.db.executemany(
                "INSERT OR REPLACE INTO vectors (key, dim, model, revision, vec) "
                "VALUES (?, ?, ?, ?, ?)",
                [(k, len(v), model, revision, pack_vector(v)) for k, v in rows],
            )

    def get(self, key: str) -> list[float] | None:
        row = self.db.execute("SELECT vec FROM vectors WHERE key = ?", (key,)).fetchone()
        return unpack_vector(row[0]) if row else None

    def count(self) -> int:
        return self.db.execute("SELECT COUNT(*) FROM vectors").fetchone()[0]

    def bad_rows(self, dim: int) -> int:
        """Rows whose recorded dim, or blob length, is not `dim`."""
        return self.db.execute(
            "SELECT COUNT(*) FROM vectors WHERE dim != ? OR length(vec) != ?", (dim, dim * 4)
        ).fetchone()[0]

    def checkpoint(self) -> None:
        """Fold the WAL file into the main file so its size on disk is the real size."""
        self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    def close(self) -> None:
        self.db.close()


# --- the run ------------------------------------------------------------------------------
@dataclass
class RunResult:
    targeted: int = 0  # distinct embedded strings the run was asked to have cached
    already_cached: int = 0
    embedded: int = 0  # new vectors written this run
    failed_batches: int = 0
    interrupted: bool = False
    errors: list[str] = field(default_factory=list)

    @property
    def complete(self) -> bool:
        return not self.interrupted and self.failed_batches == 0


def _log(msg: str) -> None:
    print(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}", flush=True)


def _fmt_duration(seconds: float) -> str:
    seconds = int(max(seconds, 0))
    return f"{seconds // 3600}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def run_embedding(
    chunks: list[dict],
    backend,
    cache: VectorCache,
    batch_size: int = DEFAULT_BATCH_SIZE,
    should_stop: Callable[[], bool] = lambda: False,
    progress_every: int = 5,
    revision: str = MODEL_REVISION,
) -> RunResult:
    """Embed the chunks that the cache does not hold yet, committing after every batch."""
    result = RunResult()
    # Distinct embedded strings: two chunks with identical text share one vector.
    unique: dict[str, tuple[str, int]] = {}  # key -> (string, token_count)
    for chunk in chunks:
        text = embed_text(chunk)
        unique.setdefault(cache_key(text), (text, chunk.get("token_count") or 0))
    result.targeted = len(unique)

    done_keys = cache.cached_keys(backend.model_name, revision)
    todo = [(k, *v) for k, v in unique.items() if k not in done_keys]
    result.already_cached = result.targeted - len(todo)
    if not todo:
        return result

    # Longest first. A batch pads every text to its longest member, so mixed lengths waste CPU;
    # sorting makes batches uniform. It also makes the ETA pessimistic (the slow work comes
    # first) and surfaces out-of-memory failures in the first minutes, not at 3 a.m.
    todo.sort(key=lambda item: -item[2])
    total_chunks, total_tokens = len(todo), sum(t[2] for t in todo)
    done_chunks = done_tokens = batches = consecutive_failures = 0
    start = time.monotonic()

    for i in range(0, total_chunks, batch_size):
        if should_stop():
            result.interrupted = True
            break
        batch = todo[i : i + batch_size]
        try:
            vectors = backend.embed([t[1] for t in batch], batch_size=batch_size)
            if len(vectors) != len(batch) or any(len(v) != backend.dim for v in vectors):
                raise ValueError("backend returned the wrong number or size of vectors")
            cache.put_many(
                [(t[0], v) for t, v in zip(batch, vectors, strict=True)],
                backend.model_name,
                revision,
            )
        except KeyboardInterrupt:
            result.interrupted = True
            break
        except Exception as exc:  # noqa: BLE001 - one bad batch must not kill a 6-hour run
            result.failed_batches += 1
            consecutive_failures += 1
            result.errors.append(f"batch at {i}: {exc!r}")
            _log(f"batch starting at chunk {i} FAILED, skipped: {exc!r}")
            if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                _log(f"{MAX_CONSECUTIVE_FAILURES} batches failed in a row; stopping")
                break
            continue
        consecutive_failures = 0
        batches += 1
        done_chunks += len(batch)
        done_tokens += sum(t[2] for t in batch)
        result.embedded += len(batch)
        if batches % progress_every == 0 or done_chunks == total_chunks or batches == 1:
            elapsed = time.monotonic() - start
            tok_s = done_tokens / elapsed if elapsed else 0.0
            eta = (total_tokens - done_tokens) / tok_s if tok_s else 0.0
            _log(
                f"{done_chunks}/{total_chunks} chunks ({100 * done_chunks / total_chunks:.1f}%) "
                f"{done_chunks / elapsed if elapsed else 0:.2f} chunks/s {tok_s:.0f} tok/s "
                f"elapsed {_fmt_duration(elapsed)} ETA {_fmt_duration(eta)}"
            )
    return result


# --- CLI ----------------------------------------------------------------------------------
def _print_selection(total: int, decisions: list[Decision]) -> list[dict]:
    kept = kept_chunks(decisions)
    cross = sum(1 for d in decisions if d.rule == RULE_CROSS_SITE)
    by_class = Counter(d.skip_class for d in decisions if d.rule == RULE_CLASS)
    print(f"total chunks:              {total}")
    print(f"dropped, cross-site dupes: {cross}")
    for name, n in sorted(by_class.items(), key=lambda kv: -kv[1]):
        print(f"dropped, class {name}: {n}")
    print(f"dropped by class, total:   {sum(by_class.values())}")
    # 017a. Printed even when zero: a rule that drops thousands of chunks silently is how a
    # corpus quietly loses content, and the subtotals above must add up to `kept`.
    damage = sum(1 for d in decisions if d.rule == RULE_DAMAGE)
    review = held_for_review(decisions)
    print(f"dropped, Preeti damage:    {damage}")
    # 017c-2. Same reason it is printed even when zero: omitting it left the subtotals 413 short.
    raw_preeti = sum(1 for d in decisions if d.rule == RULE_RAW_PREETI)
    print(f"dropped, raw Preeti:       {raw_preeti}")
    # 017f. Same omission a third time: rule 5 was first added to selection.py without a line
    # here, and test_selection_report_subtotals_add_up_to_kept caught it. Every new rule needs one.
    personal = sum(1 for d in decisions if d.rule == RULE_PERSONAL_DATA)
    print(f"dropped, personal data:    {personal}")
    # 017h. Rule 6; same lesson as above, every new rule needs its line.
    superseded = sum(1 for d in decisions if d.rule == RULE_SUPERSEDED)
    print(f"dropped, superseded:       {superseded}")
    print(f"kept:                      {len(kept)}")
    print(f"tokens kept:               {sum(c.get('token_count') or 0 for c in kept)}")
    if review:
        held = sum(e["chunks"] for e in review)
        print()
        print(
            f"HELD FOR REVIEW: {len(review)} damaged documents ({held} chunks) name "
            "service content, so they were KEPT for a human to rule on:"
        )
        for entry in review:
            print(f"  {entry['chunks']:>4}ch  {entry['title'][:52] or entry['source_url'][-52:]}")
    # 017d-2. Informational, NOT a subtotal: these chunks are inside `kept` above. A re-OCR'd
    # document that stays damaged is not here; it is still in the worklist below.
    recovered = recovered_reocr(decisions)
    if recovered:
        print()
        print(
            f"RE-OCR RECOVERED: {len(recovered)} documents "
            f"({sum(e['chunks'] for e in recovered)} chunks) left the worklist; their kept chunks "
            "come from a reviewed OCR record that passed the readability gate."
        )
    queued = reocr_queue(decisions)
    if queued:
        print()
        print(
            f"RE-OCR WORKLIST: {len(queued)} documents "
            f"({sum(e['chunks'] for e in queued)} chunks) are service content too damaged to "
            "index, dropped until step 009 re-OCRs them. Queued, not lost:"
        )
        for entry in queued:
            print(f"  {entry['chunks']:>4}ch  {entry['title'][:52] or entry['source_url'][-52:]}")
    # Completeness: every reviewed `reocr` document is either recovered or queued. Loud if not.
    for url in unaccounted_reocr(decisions):
        print(f"WARNING: reocr verdict for {url} is neither kept nor in the re-OCR worklist")
    return kept


def _install_signal_handlers(flag: dict) -> dict:
    """First signal: finish the batch, commit, exit 2. Second signal: stop waiting and raise,
    which is still safe because every committed batch is already durable."""

    def handler(signum, _frame):
        if flag["stop"]:
            raise KeyboardInterrupt
        flag["stop"] = True
        _log(
            f"signal {signum} received: finishing the current batch, then stopping "
            "(send again to abort now)"
        )

    previous = {}
    for name in ("SIGINT", "SIGTERM", "SIGBREAK"):  # SIGBREAK exists on Windows only
        sig = getattr(signal, name, None)
        if sig is not None:
            previous[sig] = signal.signal(sig, handler)
    return previous


def main(argv: list[str] | None = None, backend=None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m rag.embed_run", description=__doc__.split("\n")[0]
    )
    parser.add_argument("--limit", type=int, help="embed only the first N kept chunks")
    parser.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE)
    parser.add_argument("--progress-every", type=int, default=5, help="print every N batches")
    parser.add_argument("--dry-run", action="store_true", help="report the selection only")
    parser.add_argument("--processed-root", type=Path, help="default: data/processed")
    parser.add_argument("--cache", type=Path, default=CACHE_PATH)
    args = parser.parse_args(argv)

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    try:
        if min(args.batch_size, args.progress_every, args.limit or 1) < 1:
            raise EmbedRunError("--batch-size, --progress-every and --limit must be positive")
        processed = args.processed_root
        if processed is None:
            from processing.run_paths import processed_root

            processed = processed_root()
        chunks = load_chunks(processed)
        if not chunks:
            raise EmbedRunError(f"no chunks.jsonl files found under {processed}")
        kept = _print_selection(len(chunks), select(chunks))
        if args.dry_run:
            return EXIT_OK
        if args.limit is not None:
            kept = kept[: args.limit]
            print(f"--limit: embedding the first {len(kept)} kept chunks")

        cache = VectorCache(args.cache)
        try:
            return _embed_and_report(kept, cache, args, backend)
        finally:
            cache.close()
    except EmbedRunError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_CANNOT_RUN


def _embed_and_report(kept: list[dict], cache: VectorCache, args, backend) -> int:
    from rag.embeddings import get_backend

    flag = {"stop": False}
    previous = _install_signal_handlers(flag)
    try:
        return _embed(kept, cache, args, backend, flag, get_backend)
    finally:
        for sig, old in previous.items():
            signal.signal(sig, old)


def _embed(kept, cache, args, backend, flag, get_backend) -> int:
    try:
        backend = backend or get_backend()
    except ValueError as exc:
        raise EmbedRunError(str(exc)) from exc

    # Warm up only when there is work, so a finished run does not pay for a 2 GB model load.
    pending = {cache_key(embed_text(c)) for c in kept} - cache.cached_keys(
        backend.model_name, MODEL_REVISION
    )
    if pending:
        _log(f"loading model ({len(pending)} vectors to embed)")
        try:
            backend.embed(["warm-up"], batch_size=1)
        except Exception as exc:
            raise EmbedRunError(f"model failed to load: {exc!r}") from exc

    result = run_embedding(
        kept, backend, cache, args.batch_size, lambda: flag["stop"], args.progress_every
    )
    cache.checkpoint()
    size_mb = cache.path.stat().st_size / 1_048_576
    print(
        f"targeted {result.targeted}, already cached {result.already_cached}, "
        f"embedded now {result.embedded}, failed batches {result.failed_batches}"
    )
    print(f"cache: {cache.count()} rows, {size_mb:.1f} MB at {cache.path}")
    bad = cache.bad_rows(EMBEDDING_DIM)
    if bad:
        print(f"error: {bad} cached rows are not {EMBEDDING_DIM}-dim", file=sys.stderr)
        return EXIT_INCOMPLETE
    print(f"all cached vectors are {EMBEDDING_DIM}-dim")
    if result.complete:
        return EXIT_OK
    reason = "interrupted" if result.interrupted else "batch failures"
    print(f"INCOMPLETE ({reason}): rerun the same command to resume", file=sys.stderr)
    return EXIT_INCOMPLETE


if __name__ == "__main__":
    sys.exit(main())
