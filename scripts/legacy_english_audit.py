"""Read-only audit (step 017m-1): kept chunks holding English typed in a Preeti font.

Runs processing.legacy_english over exactly the chunks the embed/load path indexes (same loader,
same rag.selection.select). Changes nothing; writes a summary and a random sample of flagged
chunks to an output directory chosen by the caller (keep it OUTSIDE the repo).

    python scripts/legacy_english_audit.py --out <dir> [--processed data/processed] [--min-count 3]
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from processing.legacy_english import build_vocabulary, find_tokens
from rag.embed_run import load_chunks
from rag.selection import kept_chunks, select

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PROCESSED = ROOT / "data" / "processed"
ALIAS_REPORT = ROOT / "eval" / "reports" / "017-alias.json"
SMOKE_REPORTS = [
    ROOT / "eval" / "reports" / "017k2-v2-retry-run1.jsonl",
    ROOT / "eval" / "reports" / "017k2-v2-retry-run2.jsonl",
]
SAMPLE_SIZE = 40
SEED = 20261030
CONTEXT = 60


def key(chunk: dict) -> tuple[str, int]:
    return chunk["source_url"], chunk["chunk_index"]


def context(text: str, junk: str) -> str:
    """~CONTEXT chars around the first occurrence, newlines flattened."""
    i = text.find(junk)
    if i < 0:
        return junk
    lo, hi = max(0, i - CONTEXT // 2), min(len(text), i + len(junk) + CONTEXT // 2)
    return text[lo:hi].replace("\n", " ")


def retrieval_exposure(flagged: set[tuple[str, int]], flagged_docs: set[str]) -> list[str]:
    lines = []
    alias_hits = []  # (qid, url, idx)
    if ALIAS_REPORT.exists():
        data = json.loads(ALIAS_REPORT.read_text(encoding="utf-8"))
        for q in data["questions"]:
            for h in q.get("hits", []):
                alias_hits.append((q["id"], h["source_url"], h["chunk_index"]))
    smoke_hits = []
    for path in SMOKE_REPORTS:
        if path.exists():
            for raw in path.read_text(encoding="utf-8").splitlines():
                if raw.strip():
                    row = json.loads(raw)
                    for h in row.get("retrieved", []):
                        smoke_hits.append((row["id"], h["source_url"], h["chunk_index"]))

    for label, hits in (("eval alias top-5 (017-alias.json)", alias_hits),
                        ("smoke retrieved (017k2 run1+run2)", smoke_hits)):
        qs = {q for q, _, _ in hits}
        chunk_hit = {(q, u, i) for q, u, i in hits if (u, i) in flagged}
        doc_hit = {(q, u) for q, u, _ in hits if u in flagged_docs}
        lines.append(f"{label}: {len(hits)} hit slots over {len(qs)} questions")
        lines.append(
            f"  flagged chunk in results: {len(chunk_hit)} (question, chunk) pairs, "
            f"{len({q for q, _, _ in chunk_hit})} questions, "
            f"{len({(u, i) for _, u, i in chunk_hit})} distinct chunks"
        )
        lines.append(
            f"  result chunk from a flagged DOCUMENT: {len(doc_hit)} (question, doc) pairs, "
            f"{len({q for q, _ in doc_hit})} questions"
        )
        for q, u, i in sorted(chunk_hit):
            lines.append(f"    {q}  {u[:90]}  chunk {i}")
    return lines


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--processed", type=Path, default=DEFAULT_PROCESSED)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--min-count", type=int, default=3)
    ap.add_argument("--min-docs", type=int, default=1)
    ap.add_argument("--min-len", type=int, default=5,
                    help="shortest Latin vocabulary word; 5 is precise (17/17 true), "
                         "3 is the noisy setting (~2.5%% precision, short Nepali words collide)")
    ap.add_argument("--tag", default="", help="suffix for output file names (variant runs)")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    chunks = load_chunks(args.processed)
    kept = kept_chunks(select(chunks))
    vocab = frozenset(build_vocabulary(
            ((c["source_url"], c.get("text") or "") for c in kept),
            args.min_count, args.min_docs, args.min_len,
        ))

    flagged: dict[tuple[str, int], list[tuple[str, str]]] = {}
    for c in kept:
        toks = find_tokens(c.get("text") or "", vocab)
        if toks:
            flagged[key(c)] = toks

    by_key = {key(c): c for c in kept}
    doc_chunks: Counter[str] = Counter()
    doc_total: Counter[str] = Counter()
    site_chunks: Counter[str] = Counter()
    site_docs: dict[str, set[str]] = defaultdict(set)
    site_total: Counter[str] = Counter(c["site"] for c in kept)
    for c in kept:
        doc_total[c["source_url"]] += 1
    for k in flagged:
        c = by_key[k]
        doc_chunks[c["source_url"]] += 1
        site_chunks[c["site"]] += 1
        site_docs[c["site"]].add(c["source_url"])
    flagged_docs = set(doc_chunks)

    dist = Counter(len(t) for t in flagged.values())
    word_counts: Counter[str] = Counter(w for t in flagged.values() for _, w in t)

    out = [
        f"kept chunks: {len(kept)} (of {len(chunks)} loaded)",
        (
            f"vocabulary: {len(vocab)} Latin words (>= {args.min_len} letters, "
            f">= {args.min_count} occurrences, >= {args.min_docs} documents)"
        ),
        f"flagged chunks: {len(flagged)} ({len(flagged) / len(kept):.2%} of kept)",
        f"flagged documents: {len(flagged_docs)} of {len(doc_total)}",
        "",
        "by site (flagged chunks / kept chunks, flagged docs):",
    ]
    for site, n in site_chunks.most_common():
        out.append(f"  {site:24} {n:5} / {site_total[site]:6}   docs {len(site_docs[site])}")
    out += ["", "recovered tokens per flagged chunk (tokens: chunks):"]
    for n in sorted(dist):
        out.append(f"  {n:3}: {dist[n]}")
    out += ["", "most common recovered words (word: occurrences):"]
    out.append("  " + ", ".join(f"{w}:{n}" for w, n in word_counts.most_common(60)))
    out += ["", "top 20 documents by flagged chunks (flagged/total  url):"]
    for url, n in doc_chunks.most_common(20):
        out.append(f"  {n:4}/{doc_total[url]:4}  {url[:110]}")
    out += ["", "RETRIEVAL EXPOSURE"]
    out += retrieval_exposure(set(flagged), flagged_docs)
    (args.out / f"summary{args.tag}.txt").write_text("\n".join(out) + "\n", encoding="utf-8")

    rng = random.Random(SEED)
    sample = rng.sample(sorted(flagged), min(SAMPLE_SIZE, len(flagged)))
    lines = []
    for n, k in enumerate(sample, 1):
        c = by_key[k]
        lines.append(f"[{n}] {k[0][:100]} chunk {k[1]}  ({len(flagged[k])} tokens)")
        for junk, word in flagged[k][:6]:
            lines.append(f"    {junk}  ->  {word}   | ...{context(c['text'], junk)}...")
    (args.out / f"sample40{args.tag}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (args.out / f"flagged{args.tag}.json").write_text(
        json.dumps(
            [{"url": k[0], "chunk": k[1], "tokens": t} for k, t in sorted(flagged.items())],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    print("\n".join(out[:12]))
    print(f"written to {args.out}")


if __name__ == "__main__":
    main()
