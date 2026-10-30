"""Step 017e-1: READ-ONLY triage of the documents the selection rules drop for text damage.

    python scripts/ocr_triage_017e.py --out <scratch dir>
    python scripts/ocr_triage_017e.py --out <scratch dir> --no-search     # skip the vector searches

Which documents might be worth re-OCR'ing (step 009 routing, rag/ocr_run)? The candidates are every
document with a chunk dropped by rule 3 (Preeti damage, incl. the `drop` / `reocr` verdicts in
rag/damaged_reviewed.toml) or by rule 4 (raw, unconverted Preeti). For each one this writes the facts
a human needs to decide: what it is, how many pages, what OCR would cost, and whether the kept
index already covers the same subject.

Nothing here writes to the index, the selection, data/processed, data/raw, the verdict files or the
database. The only files created are in --out. The query-vector cache used by the coverage search is
a scratch cache inside --out, so data/embeddings/query_cache.sqlite is not touched either.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from pathlib import Path
from urllib.parse import unquote, urlparse

# Run as `python scripts/ocr_triage_017e.py` from the repo root: put the root on sys.path.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rag.selection import (
    RULE_CLASS,
    RULE_CROSS_SITE,
    RULE_DAMAGE,
    RULE_RAW_PREETI,
    SKIP_CLASS_PATTERNS,
    Decision,
    decoded_slug,
    document_damage,
    document_raw_preeti,
    is_dense_preeti,
    load_damage_verdicts,
    select,
)

# 009 measured 157 pages in 8 m 32 s = 3.26 s/page; the brief rounds to 3.3.
SECONDS_PER_PAGE = 3.3
PREVIEW_CHARS = 300
COVERAGE_K = 3

# Titles that are CMS menu labels, not document names: searching them finds nothing meaningful.
MENU_LABELS = frozenset({"डाउनलोड", "download", "downloads", "सामान्य अभिलेख", "सम्पर्क", "contact"})

# --- keep-list / skip-list bucket (CLAUDE.md "Keep" / "Skip") -------------------------------
# Judged from title + decoded URL slug + 010b document_type, like rule 2. A reading aid for the
# planner, NOT a verdict.
KEEP_TYPES = frozenset(
    {"act", "rules", "citizen_charter", "fees", "form", "procedure", "directive", "requirements"}
)
KEEP_PATTERN = re.compile(
    r"नागरिक बडापत्र|बडापत्र|फारम|शुल्क|दस्तुर|कार्यविधि|निर्देशिका|निर्देशन|प्रक्रिया|ऐन|नियमावली|नियम"
    r"|\b(?:citizen charter|form|fee|fees|procedure|guideline|directive|act|rules?|regulations?)s?\b",
    re.IGNORECASE,
)
SKIP_PATTERN = re.compile(
    r"समाचार|\bnews\b|gallery|फोटो|तस्वीर|कार्यक्रम|\bevent|सूचना|"
    + "|".join(f"(?:{p})" for p in SKIP_CLASS_PATTERNS.values()),
    re.IGNORECASE,
)

TSV_COLUMNS = [
    "site", "source_url", "content_hash", "reasons", "title", "title_hint", "document_type",
    "class_006", "bucket", "kind", "pages", "pages_source", "chunks_total", "chunks_dropped",
    "damage_share", "preeti_lines", "preeti_judged", "preeti_mode", "verdict", "sidecar",
    "est_ocr_min", "size_bytes", "coverage", "preview",
]


# --------------------------------------------------------------------------- pure helpers
def is_menu_label(title: str | None) -> bool:
    """True for an empty title, a bare number or a known CMS menu label (no useful search query)."""
    t = (title or "").strip()
    if not t:
        return True
    if t.casefold() in MENU_LABELS:
        return True
    return bool(re.fullmatch(r"[0-9०-९\s._-]+", t))


def bucket(title: str | None, url: str, document_type: str | None) -> str:
    """keep / skip / unclassified against CLAUDE.md's lists. Keep wins a tie (never hide a form)."""
    haystack = f"{title or ''}\n{decoded_slug(url)}"
    if document_type in KEEP_TYPES or KEEP_PATTERN.search(haystack):
        return "keep"
    if SKIP_PATTERN.search(haystack):
        return "skip"
    return "unclassified"


def preview(text: str | None, n: int = PREVIEW_CHARS) -> str:
    """First n characters with all whitespace runs collapsed (one line per document)."""
    return " ".join((text or "").split())[:n]


def est_minutes(pages: int | None) -> float:
    return round((pages or 0) * SECONDS_PER_PAGE / 60, 1)


def url_tail(url: str, n: int = 60) -> str:
    return unquote(urlparse(url).path)[-n:]


def build_rows(
    decisions: list[Decision],
    verdicts: dict,
    facts_for: Callable[[str, str, str], dict],
) -> list[dict]:
    """One row per candidate DOCUMENT, keyed (source_url, content_hash).

    `facts_for(site, content_hash, url)` supplies everything that lives on disk (page count, file
    size, sidecar ...), so this function needs no files and a test can pass a fake.
    """
    # Measured exactly as select() measures them: rule 3 over what survives rules 1-2, rule 4 over
    # what survives rules 1-3. Rules 5/6 drop only chunks that were kept after rule 4, so they
    # belong to the rule-4 population.
    pop3 = [d.chunk for d in decisions if d.rule not in (RULE_CROSS_SITE, RULE_CLASS)]
    pop4 = [d.chunk for d in decisions if d.rule not in (RULE_CROSS_SITE, RULE_CLASS, RULE_DAMAGE)]
    damage = document_damage(pop3)
    preeti = document_raw_preeti(pop4)

    docs: dict[tuple[str, str], dict] = {}
    all_chunks: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for d in decisions:
        key = (d.chunk["source_url"], d.chunk["content_hash"])
        all_chunks[key].append(d.chunk)
        if d.rule in (RULE_DAMAGE, RULE_RAW_PREETI):
            doc = docs.setdefault(key, {"reasons": set(), "dropped": 0, "verdict": None})
            doc["reasons"].add(d.rule)
            doc["dropped"] += 1
            if d.verdict:
                doc["verdict"] = d.verdict

    rows = []
    for (url, chash), doc in docs.items():
        chunks = sorted(all_chunks[(url, chash)], key=lambda c: c.get("chunk_index", 0))
        first = chunks[0]
        site = first.get("site", "")
        facts = facts_for(site, chash, url)
        pages = facts.get("pages")
        hits_lines = preeti.get(url)
        review = verdicts.get(url)
        title = first.get("title") or ""
        rows.append({
            "site": site,
            "source_url": url,
            "content_hash": chash,
            "reasons": "+".join(sorted(doc["reasons"])),
            "title": title,
            "title_hint": facts.get("title_hint") or "",
            "document_type": first.get("document_type") or "",
            "class_006": facts.get("class_006") or "",
            "bucket": bucket(title or facts.get("title_hint"), url, first.get("document_type")),
            "kind": facts.get("kind") or "",
            "pages": pages,
            "pages_source": facts.get("pages_source") or "",
            "chunks_total": len(chunks),
            "chunks_dropped": doc["dropped"],
            "damage_share": round(damage[url], 3) if url in damage else None,
            "preeti_lines": hits_lines[0] if hits_lines else None,
            "preeti_judged": hits_lines[1] if hits_lines else None,
            "preeti_mode": (
                ("dense" if is_dense_preeti(*hits_lines) else "sparse") if hits_lines else ""
            ),
            "verdict": (review.verdict if review else doc["verdict"]) or "none",
            "sidecar": facts.get("sidecar") or "no",
            "est_ocr_min": est_minutes(pages),
            "size_bytes": facts.get("size_bytes"),
            "coverage": "",
            "preview": preview(first.get("text")),
        })
    rows.sort(key=lambda r: (r["site"], r["pages"] or 0, r["source_url"]))
    return rows


def reconcile(decisions: list[Decision], rows: list[dict], verdicts: dict) -> list[str]:
    """Lines that tie the candidate count back to the selection's own numbers."""
    dmg_chunks = sum(1 for d in decisions if d.rule == RULE_DAMAGE)
    raw_chunks = sum(1 for d in decisions if d.rule == RULE_RAW_PREETI)
    dmg_rows = [r for r in rows if RULE_DAMAGE in r["reasons"].split("+")]
    raw_rows = [r for r in rows if RULE_RAW_PREETI in r["reasons"].split("+")]
    both = [r for r in rows if "+" in r["reasons"]]
    row_dmg = sum(r["chunks_dropped"] for r in dmg_rows if r["reasons"] == RULE_DAMAGE)
    row_raw = sum(r["chunks_dropped"] for r in raw_rows if r["reasons"] == RULE_RAW_PREETI)
    by_verdict = Counter(r["verdict"] for r in dmg_rows)
    cand_urls = {r["source_url"] for r in dmg_rows}
    stale = sorted(
        u for u, v in verdicts.items() if v.verdict in ("drop", "reocr") and u not in cand_urls
    )
    lines = [
        f"damage rule (3):   {len(dmg_rows)} documents, {dmg_chunks} chunks dropped",
        (
            f"  verdicts among them: drop={by_verdict['drop']} reocr={by_verdict['reocr']} "
            f"none={by_verdict['none']}"
        ),
        (
            "  reviewed drop/reocr verdicts in damaged_reviewed.toml NOT among the candidates: "
            f"{len(stale)}"
        ),
        *[f"    {u[-90:]}" for u in stale],
        f"raw Preeti rule (4): {len(raw_rows)} documents, {raw_chunks} chunks dropped",
        f"documents in both lists: {len(both)}",
        f"union (one row per document): {len(rows)}",
        f"chunk check: rows' dropped chunks (damage-only) {row_dmg} vs selection {dmg_chunks}; "
        f"(raw-only) {row_raw} vs selection {raw_chunks}  -> "
        + ("OK" if (row_dmg, row_raw) == (dmg_chunks, raw_chunks) or both else "MISMATCH"),
    ]
    return lines


def summarize(rows: list[dict], recon: list[str]) -> str:
    out = ["RECONCILIATION", *recon, ""]
    out.append("BY REASON (documents / pages / est. OCR min)")
    out += _group(rows, lambda r: r["reasons"])
    out.append("\nBY SITE")
    out += _group(rows, lambda r: r["site"])
    out.append("\nBY document_type (010b)")
    out += _group(rows, lambda r: r["document_type"] or "(null)")
    out.append("\nBY 006 class")
    out += _group(rows, lambda r: r["class_006"] or "(none)")
    out.append("\nBY CLAUDE.md BUCKET (keep-list / skip-list / unclassified)")
    out += _group(rows, lambda r: r["bucket"])
    pdfs = [r for r in rows if r["kind"] == "pdf"]
    out.append("\nTOTALS")
    out.append(f"  documents: {len(rows)} ({len(pdfs)} PDFs; kinds: "
               f"{dict(Counter(r['kind'] or '?' for r in rows))})")
    pages = sum(r["pages"] or 0 for r in rows)
    out.append(f"  pages: {pages}; est. OCR minutes: {est_minutes(pages)} "
               f"({est_minutes(pages) / 60:.1f} h) at {SECONDS_PER_PAGE} s/page")
    no_pages = [r for r in rows if r["pages"] is None]
    out.append(f"  documents with no page count (not PDF / no text record): {len(no_pages)}")
    done = [r for r in rows if r["sidecar"] != "no"]
    out.append(f"  documents that ALREADY have an OCR sidecar: {len(done)}")
    left = sum(r["pages"] or 0 for r in rows if r["sidecar"] == "no")
    out.append(f"  pages still without a sidecar: {left} ({est_minutes(left)} min)")
    out.append("\nSEARCH COVERAGE")
    out.append("  " + str(dict(Counter(
        "searched" if r["coverage"] and not r["coverage"].startswith(("SKIPPED", "SEARCH_ERROR"))
        else r["coverage"].split(":")[0] or "not run" for r in rows))))
    return "\n".join(out) + "\n"


def _group(rows: Iterable[dict], keyfn: Callable[[dict], str]) -> list[str]:
    acc: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    for r in rows:
        a = acc[keyfn(r)]
        a[0] += 1
        a[1] += r["pages"] or 0
        a[2] += r["chunks_dropped"]
    lines = []
    for k, (n, pages, chunks) in sorted(acc.items(), key=lambda kv: (-kv[1][1], kv[0])):
        lines.append(f"  {k:<42} docs={n:<4} pages={pages:<6} min={est_minutes(pages):<7} "
                     f"dropped_chunks={chunks}")
    return lines


# ----------------------------------------------------------------------------- coverage
def add_coverage(rows: list[dict], search: Callable[[str], list] | None) -> None:
    """Fill row['coverage'] using `search(title) -> hits` (objects with source_url/title/score)."""
    for r in rows:
        if is_menu_label(r["title"]):
            r["coverage"] = "SKIPPED: empty or menu-label title"
            continue
        if search is None:
            r["coverage"] = "SKIPPED: --no-search"
            continue
        try:
            hits = search(r["title"])[:COVERAGE_K]
        except Exception as exc:  # noqa: BLE001 - type name only: a message could carry a connection string
            r["coverage"] = f"SEARCH_ERROR: {type(exc).__name__}"
            continue
        r["coverage"] = " || ".join(
            f"{url_tail(h.source_url)} | {(h.title or '')[:50]} | {h.score:.3f}" for h in hits
        )


# ------------------------------------------------------------------------- disk facts
def make_facts_for(processed: Path, raw: Path) -> Callable[[str, str, str], dict]:
    """Read-only lookup of 007b text record, OCR sidecar, 006 class and the raw file."""
    classes: dict[str, dict[str, str]] = {}

    def run_dirs(site: str) -> list[Path]:
        return sorted(p for p in (processed / site).glob("*") if p.is_dir())

    def class_for(site: str, url: str) -> str:
        if site not in classes:
            m: dict[str, str] = {}
            for run in run_dirs(site):
                path = run / "classification.jsonl"
                if path.is_file():
                    for line in path.read_text(encoding="utf-8").splitlines():
                        if line.strip():
                            rec = json.loads(line)
                            m[rec["url"]] = f"{rec.get('label')}/{rec.get('reason')}"
            classes[site] = m
        return classes[site].get(url, "")

    def facts_for(site: str, chash: str, url: str) -> dict:
        facts: dict = {"class_006": class_for(site, url)}
        for run in run_dirs(site):
            rec_path = run / "text" / f"{chash}.json"
            if not rec_path.is_file():
                continue
            rec = json.loads(rec_path.read_text(encoding="utf-8"))
            facts["kind"] = rec.get("kind")
            facts["title_hint"] = rec.get("title_hint")
            sidecar = run / "ocr" / f"{chash}.json"
            if sidecar.is_file():
                done = json.loads(sidecar.read_text(encoding="utf-8")).get("complete")
                facts["sidecar"] = "complete" if done else "INCOMPLETE"
            stored = rec.get("stored_file")
            raw_file = next(iter(sorted((raw / site).glob(f"*/{stored}"))), None) if stored else None
            if raw_file is not None:
                facts["size_bytes"] = raw_file.stat().st_size
            if rec.get("kind") == "pdf":
                pages, src = rec.get("page_count"), "007b text record page_count"
                if not pages and raw_file is not None:
                    pages, src = _pdfium_pages(raw_file), "pypdfium2 (007b recorded 0)"
                facts["pages"], facts["pages_source"] = pages, src
            break
        return facts

    return facts_for


def _pdfium_pages(path: Path) -> int | None:
    try:
        import pypdfium2

        pdf = pypdfium2.PdfDocument(str(path))
        try:
            return len(pdf)
        finally:
            pdf.close()
    except Exception:  # noqa: BLE001 - any unreadable PDF just means 'page count unknown'
        return None


def make_search(out: Path, titles: list[str]) -> Callable[[str], list]:
    """rag.ask.retrieve (alias mode, k=3) with query vectors cached in a SCRATCH file.

    The model loads once here, not once per query, and the repo's query cache is never written.
    """
    from rag import ask
    from rag.aliases import expand_query
    from rag.embed_run import VectorCache
    from rag.embeddings import get_backend
    from rag.search import embed_queries

    scratch = out / "query_cache.sqlite"
    ask.QUERY_CACHE_PATH = scratch  # retrieve() reads this module global
    cache = VectorCache(scratch)
    try:
        texts = list(dict.fromkeys(t for title in titles for t in expand_query(title)))
        if texts:
            backend = get_backend()
            for i in range(0, len(texts), 16):
                embed_queries(texts[i : i + 16], backend=backend, cache=cache)
    finally:
        cache.close()
    return lambda title: ask.retrieve(title, k=COVERAGE_K, mode="alias")


# --------------------------------------------------------------------------------- output
def _d(value) -> str:
    return "-" if value is None else str(value)


def write_outputs(out: Path, rows: list[dict], recon: list[str]) -> None:
    with (out / "triage.tsv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, TSV_COLUMNS, delimiter="\t", extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in TSV_COLUMNS})
    md = ["# 017e-1 OCR triage (read-only)\n", f"{len(rows)} documents, sorted by site then pages.\n"]
    for i, r in enumerate(rows, 1):
        md += [
            f"## {i}. [{r['site']}] {r['title'] or '(no title)'}",
            f"- url: {r['source_url']}",
            f"- hash: {r['content_hash']}",
            f"- title_hint: {r['title_hint'] or '-'}",
            f"- reasons: {r['reasons']}; verdict: {r['verdict']}; sidecar: {r['sidecar']}",
            (
                f"- document_type: {r['document_type'] or '(null)'}; "
                f"006 class: {r['class_006'] or '-'}; bucket: {r['bucket']}"
            ),
            (
                f"- kind: {r['kind'] or '?'}; pages: {_d(r['pages'])} "
                f"({r['pages_source'] or 'n/a'}); size: {_d(r['size_bytes'])} B; "
                f"est OCR: {r['est_ocr_min']} min"
            ),
            (
                f"- chunks: {r['chunks_total']} total, {r['chunks_dropped']} dropped; "
                f"damage share: {_d(r['damage_share'])}; preeti lines: "
                f"{_d(r['preeti_lines'])}/{_d(r['preeti_judged'])} {r['preeti_mode']}"
            ),
            "- coverage (top-3 kept, alias mode):",
        ]
        parts = r["coverage"].split(" || ") if r["coverage"] else ["(not run)"]
        md += [f"    - {p}" for p in parts]
        md += [f"- extracted text: {r['preview']}", ""]
    (out / "triage.md").write_text("\n".join(md), encoding="utf-8")
    (out / "summary.txt").write_text(summarize(rows, recon), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, required=True, help="scratch folder for the three files")
    ap.add_argument("--no-search", action="store_true", help="skip the coverage searches")
    ap.add_argument("--processed-root", type=Path)
    ap.add_argument("--raw-root", type=Path)
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")

    from rag.embed_run import load_chunks

    repo = Path(__file__).resolve().parent.parent
    processed = args.processed_root or Path(os.getenv("SARAL_PROCESSED_DIR") or repo / "data/processed")
    raw = args.raw_root or Path(os.getenv("SARAL_RAW_DIR") or repo / "data/raw")
    args.out.mkdir(parents=True, exist_ok=True)

    chunks = load_chunks(processed)
    decisions = select(chunks)
    verdicts = load_damage_verdicts()
    rows = build_rows(decisions, verdicts, make_facts_for(processed, raw))
    recon = reconcile(decisions, rows, verdicts)

    search = None
    if not args.no_search:
        titles = [r["title"] for r in rows if not is_menu_label(r["title"])]
        search = make_search(args.out, titles)
    add_coverage(rows, search)
    write_outputs(args.out, rows, recon)
    print(summarize(rows, recon))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
