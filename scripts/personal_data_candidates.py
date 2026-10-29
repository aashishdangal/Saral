"""Read-only audit: documents rules 1-5 KEEP that may still publish third-party personal data.

Proposes candidates for a human to judge (step 017g-1); it changes nothing. It prints URLs,
titles, office names and signal COUNTS only - never chunk text, names or numbers from inside a
chunk.

    python scripts/personal_data_candidates.py [--processed data/processed] [--format md|json]
                                               [--out PATH]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rag.embed_run import load_chunks
from rag.selection import (
    VERDICT_DROP,
    kept_chunks,
    load_personal_data_verdicts,
    personal_data_signals,
    select,
)

# Thresholds: a document is a candidate when ANY of these holds. They over-flag regulation form
# fields ON PURPOSE: measured, the Police Regulations 2071, Citizenship Regulations 2063 and
# Nirdeshan_2073 trip MIN_RELATIVE_LABELS_IN_CHUNK=2 exactly. An audit must not miss a list;
# 017g-2's reviewed verdicts rule on each candidate.
MIN_TABULAR_ROWS = 10
MIN_RELATIVE_LABELS_IN_CHUNK = 2
MIN_SANCTIONS_LABELLED_CHUNKS = 1

DEFAULT_PROCESSED = Path(__file__).resolve().parent.parent / "data" / "processed"


def reasons(sig: dict[str, int]) -> list[str]:
    out = []
    if sig["tabular_rows"] >= MIN_TABULAR_ROWS:
        out.append("tabular_rows")
    if sig["relative_labels_max"] >= MIN_RELATIVE_LABELS_IN_CHUNK:
        out.append("relative_labels")
    if sig["sanctions_labelled_chunks"] >= MIN_SANCTIONS_LABELLED_CHUNKS:
        out.append("sanctions_labelled")
    if sig["title_keyword"]:
        out.append("title_keyword")
    return out


def build_candidates(chunks: list[dict]) -> list[dict]:
    kept = kept_chunks(select(chunks))
    signals = personal_data_signals(kept)
    meta: dict[str, dict] = {}
    for c in kept:
        m = meta.setdefault(
            c["source_url"],
            {"title": c.get("title"), "office_name": c.get("office_name_en") or c.get("office_name"),
             "chunks": 0},
        )
        m["chunks"] += 1
    rows = []
    for url, sig in signals.items():
        why = reasons(sig)
        if why:
            rows.append({"source_url": url, **meta[url], "reasons": why, "signals": sig})
    rows.sort(key=lambda r: (-r["chunks"], r["source_url"]))
    return rows


def render_md(rows: list[dict]) -> str:
    lines = [
        (
            f"{len(rows)} candidate documents, {sum(r['chunks'] for r in rows)} chunks "
            "(kept by rules 1-5)"
        ),
        "",
        "| chunks | source_url | title | office | reasons | review | signals |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        sig = ", ".join(f"{k}={v}" for k, v in r["signals"].items() if v)
        title = str(r["title"] or "").replace("|", "/")
        lines.append(
            f"| {r['chunks']} | {r['source_url']} | {title} | {r['office_name'] or ''} | "
            f"{','.join(r['reasons'])} | {r.get('review', '')} | {sig} |"
        )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--processed", type=Path, default=DEFAULT_PROCESSED)
    p.add_argument("--format", choices=("md", "json"), default="md")
    p.add_argument("--out", type=Path, default=None)
    args = p.parse_args(argv)

    chunks = load_chunks(args.processed)
    rows = build_candidates(chunks)
    reviewed = load_personal_data_verdicts()
    for r in rows:
        v = reviewed.get(r["source_url"])
        r["review"] = f"reviewed-{v.verdict}" if v else "unreviewed"    # A drop URL that matches no loaded chunk is a typo or a stale crawl: say so, because a
    # silent no-op drop would leave the document indexed.
    loaded = {c["source_url"] for c in chunks}
    missing = sorted(u for u, v in reviewed.items() if v.verdict == VERDICT_DROP and u not in loaded)
    if missing:
        print(f"WARNING: {len(missing)} drop URL(s) not in the loaded chunks:", file=sys.stderr)
        for u in missing:
            print(f"  {u}", file=sys.stderr)
    text = (
        json.dumps(rows, ensure_ascii=False, indent=2) + "\n"
        if args.format == "json"
        else render_md(rows)
    )
    if args.out:
        args.out.write_text(text, encoding="utf-8")
        print(f"wrote {len(rows)} candidates to {args.out}")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
