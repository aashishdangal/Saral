"""Redact personal-data roster excerpts from the committed eval reports (step 017f).

Why this exists: some crawled PDFs are rosters of individuals (names, gender, passport
numbers, parents' names). The eval reports quote retrieval excerpts, so a few of them
captured that personal data. This script replaces those excerpts with a fixed marker.

Scope: it scrubs the files in the WORKING TREE only. It does not touch git history.

How roster documents are found: from the database, not from the reports. A chunk is a
"roster chunk" when its text holds ROSTER_MIN_TOKENS or more passport-number-shaped
tokens; a roster DOCUMENT is any source_url with at least one roster chunk. Redaction is
then by source_url membership, not by whether one excerpt shows a passport number: a
different slice of the same roster has names but no visible number, and is the same hazard.

Usage (from the repo root):
    python -m scripts.redact_reports --dry-run
    python -m scripts.redact_reports
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Callable, Iterable
from pathlib import Path

# The exact replacement text the brief requires. Kept as one constant so tests and
# later steps can refer to it.
MARKER = "[REDACTED: roster of individuals - personal data removed, step 017f]"

# Passport-number shape seen in the rosters: "PA" + 7 digits.
PASSPORT_RE = re.compile(r"PA[0-9]{7}")
# 3+ tokens means "a list of people", not one stray number quoted in running prose.
ROSTER_MIN_TOKENS = 3

DEFAULT_REPORTS = [
    "eval/reports/015b-hybrid.json",
    "eval/reports/015c-alias.json",
    "eval/reports/015b-hybrid.md",
    "eval/reports/015c-alias.md",
]

# A chunk source yields (source_url, chunk_text) pairs. Injectable so tests need no database.
ChunkSource = Callable[[], Iterable[tuple[str, str]]]


def find_roster_urls(chunks: Iterable[tuple[str, str]]) -> set[str]:
    """Return the source_urls of every document having at least one roster chunk."""
    return {
        url
        for url, text in chunks
        if len(PASSPORT_RE.findall(text)) >= ROSTER_MIN_TOKENS
    }


def db_chunk_source(target: str = "local") -> list[tuple[str, str]]:
    """Read candidate chunks from Postgres, using the same connection path as rag.search.

    The SQL pre-filter keeps us from pulling every chunk's text over the wire; the exact
    3-token count is still done in Python (find_roster_urls) so the rule lives in one place.
    Read-only, and the connection URL is never printed.
    """
    import psycopg

    from db.migrate import get_target_url  # also runs the host guard

    with psycopg.connect(get_target_url(target), connect_timeout=15) as conn:
        conn.read_only = True
        rows = conn.execute(
            "SELECT source_url, text FROM chunks WHERE text ~ %s", (PASSPORT_RE.pattern,)
        ).fetchall()
    return [(r[0], r[1]) for r in rows]


# --- JSON ----------------------------------------------------------------------------


def _redact_hits(hits: list, roster_urls: set[str]) -> int:
    """Redact excerpt on each roster hit in place; return how many were changed."""
    n = 0
    for hit in hits:
        is_roster_hit = (
            isinstance(hit, dict) and hit.get("source_url") in roster_urls and "excerpt" in hit
        )
        # Skip already-redacted hits so a second run reports 0 changes.
        if is_roster_hit and hit["excerpt"] != MARKER:
            hit["excerpt"] = MARKER
            n += 1
    return n


def redact_json_data(data: dict, roster_urls: set[str]) -> int:
    """Redact excerpts in a parsed report. Touches only the `excerpt` field.

    Covers questions[].<mode>[] (the brief) and the top-level `unjudged[]` list, which
    carries the same excerpts and held roster text too. `provenance` is never touched.
    """
    n = _redact_hits(data.get("unjudged", []), roster_urls)
    for question in data.get("questions", []):
        for value in question.values():
            # Mode lists (vector / keyword / fused) are the lists of dicts.
            if isinstance(value, list):
                n += _redact_hits(value, roster_urls)
    return n


def redact_json_text(text: str, roster_urls: set[str]) -> tuple[str, int]:
    """Parse, redact, re-serialise with the same settings eval/run_retrieval.py writes with."""
    data = json.loads(text)
    n = redact_json_data(data, roster_urls)
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n", n


# --- Markdown ------------------------------------------------------------------------

# "   - <url> (chunk N) | crawled ..." -- the line that precedes each excerpt line.
_MD_URL_LINE = re.compile(r"^   - (\S+) \(chunk \d+\)")


def redact_markdown_text(text: str, roster_urls: set[str]) -> tuple[str, int]:
    """Replace the excerpt line that follows a roster URL line; keep its position and prefix."""
    # split("\n") (not splitlines) so every line ending and the trailing newline round-trip.
    lines = text.split("\n")
    n = 0
    for i in range(1, len(lines)):
        m = _MD_URL_LINE.match(lines[i - 1])
        if m and m.group(1) in roster_urls and lines[i].startswith("   - "):
            new = "   - " + MARKER
            if lines[i] != new:
                lines[i] = new
                n += 1
    return "\n".join(lines), n


# --- Driver --------------------------------------------------------------------------


def redact_file(path: Path, roster_urls: set[str], dry_run: bool) -> int:
    """Redact one report; write unless dry_run. Returns the number of excerpts changed."""
    # newline="" keeps the file's existing line endings byte-for-byte.
    with path.open(encoding="utf-8", newline="") as f:
        original = f.read()
    if path.suffix == ".json":
        new, n = redact_json_text(original, roster_urls)
    elif path.suffix == ".md":
        new, n = redact_markdown_text(original, roster_urls)
    else:
        raise ValueError(f"unsupported report type: {path.name}")
    if n and not dry_run:
        with path.open("w", encoding="utf-8", newline="") as f:
            f.write(new)
    return n


def main(argv: list[str] | None = None, chunk_source: ChunkSource | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("files", nargs="*", help="reports to redact (default: the four 015b/015c reports)")
    parser.add_argument("--dry-run", action="store_true", help="report counts, write nothing")
    parser.add_argument("--target", default="local", help="database target (default: local)")
    args = parser.parse_args(argv)

    source = chunk_source or (lambda: db_chunk_source(args.target))
    roster_urls = find_roster_urls(source())
    print(f"roster documents found: {len(roster_urls)}")

    paths = [Path(p) for p in (args.files or DEFAULT_REPORTS)]
    verb = "would redact" if args.dry_run else "redacted"
    for path in paths:
        n = redact_file(path, roster_urls, args.dry_run)
        print(f"{path.as_posix()}: {verb} {n} excerpt(s)")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
