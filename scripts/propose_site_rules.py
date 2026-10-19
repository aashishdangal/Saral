r"""Propose a processing config block for a crawled site, measured from its own pages.

    .venv\Scripts\python.exe scripts/propose_site_rules.py donidcr.gov.np
    .venv\Scripts\python.exe scripts/propose_site_rules.py --all > proposed.toml

WHY THIS EXISTS. processing/site_rules.toml needs a block per site before any processing step will
run on it: classify_run refuses a domain it has no rules for, and the 16 sites added during 011b
have none. Three of those values cannot be guessed, because classify_run CHECKS them against the
site's own pages and fails the run if they do not fit (`CALIBRATION:` in its output):

  * chrome_dom_chars     -- the DOM text length of a page with no content of its own
  * chrome_payload_chars -- the same for the payload text
  * the margins, indirectly: they decide the share of pages called has_content, which must land
    inside classify_run's plausible range

This script measures the first two from the stored HTML and leaves the rest at the values
nepalpassport.gov.np uses, which its own comments mark as CHOSEN rather than measured, so they
carry across sites. It writes nothing: the output is a TOML block for a person to read and paste.

WHAT IT DELIBERATELY DOES NOT DO.

  * `document_types` is emitted empty. Those are per-site Nepali title patterns (`^राहदानी ऐन`),
    `document_type` is a nullable column, and CLAUDE.md forbids inventing government facts. Fill
    them later from each site's real titles; no text has to be reprocessed to do it.
  * `office_name_ne` / `office_name_en` are offered as CANDIDATES harvested from the site's own
    homepage (og:site_name, <title>, the first Devanagari heading), each printed with where it
    came from. They are a starting point for a human, not an answer: the column is NOT NULL, so a
    wrong value is worse than an obvious placeholder, and anything unresolved is left as
    TODO_VERIFY on purpose.
  * `expected_chrome_blocks`, `expected_shared_blocks` and `expected_shared_chars` cannot be known
    before step 007a has run (they describe what its shared-block detection found). They are
    emitted as 0 with `*_tolerance` at 1.0, which disables the guard for the first pass; run 007a,
    then put the real numbers in and the guard back. The script says so in a comment it emits.

Reads data/raw only, and only the manifest and the stored HTML bodies.
"""

from __future__ import annotations

import argparse
import importlib.util
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from crawler.pipelines import raw_root
from processing.classify_run import read_manifest, signals_for

# scripts/ is not a package, so the coverage script is loaded by path. Its run selection is the
# one that matters: processing runs on the run the coverage record names, so the config has to be
# measured on that same run.
_spec = importlib.util.spec_from_file_location(
    "update_crawl_coverage", Path(__file__).resolve().parent / "update_crawl_coverage.py"
)
_coverage = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_coverage)

REPO = Path(__file__).resolve().parent.parent

# Lifted from the nepalpassport block, whose comments mark each of these CHOSEN, not measured.
PORTABLE = {
    "context_allowance": 0.10,
    "content_dom_margin": 200,
    "content_payload_margin": 3000,
}
PORTABLE_EXTRACTION = {
    "chrome_df_share": 0.75,
    "shared_df_share": 0.5,
    "df_gap_margin": 0.05,
    "shared_flag": '"shared_content"',
    "chrome_min_pages": 20,
    "payload_min_chars": 3,
    "short_text_chars": 100,
    "short_text_flag": '"short_text"',
    "document_flag": '"text_in_document"',
}
PORTABLE_DOCUMENTS = {
    "suspect_latin_share": 0.5,
    "suspect_min_letters": 50,
    "suspect_no_to_unicode_char_share": 0.5,
}
PORTABLE_DEDUP = {
    "near_duplicate_jaccard": 0.5,
    "shingle_words": 3,
    "min_shingles": 20,
}
PORTABLE_METADATA = {
    "government_level": '"federal"',
    "language_ne_min_share": 0.6,
    "language_en_max_share": 0.1,
    "language_min_letters": 50,
    "language_title_min_letters": 5,
    "language_site_default": '"ne"',
}

_TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_OG_SITE = re.compile(
    r'<meta[^>]+property=["\']og:site_name["\'][^>]+content=["\'](.*?)["\']', re.IGNORECASE
)
_H1 = re.compile(r"<h1[^>]*>(.*?)</h1>", re.IGNORECASE | re.DOTALL)
_TAGS = re.compile(r"<[^>]+>")
_DEVANAGARI = re.compile(r"[ऀ-ॿ]")


def best_run(domain: str, raw: Path) -> Path:
    """The run the coverage record names for this domain -- NOT the one with the most rows.

    MEASURED and nearly got this wrong: rows reward duplication. The 2026-10-16T103358Z runs were
    crawled under both `host` and `www.host`, so for 8 of these sites they hold the most manifest
    rows while holding FEWER real pages. Picking by rows measured 8 sites' chrome on a crawl that
    nothing downstream will process. scripts/update_crawl_coverage.py already decides this
    properly (distinct pages with `www.` collapsed, duplicates breaking ties), so ask it rather
    than re-deriving the rule here and getting it wrong a second time.
    """
    scored = []
    for run in _coverage.run_dirs(domain):
        manifest = run / "manifest.jsonl"
        if not manifest.is_file():
            continue
        rows, _ = _coverage.read_manifest(manifest)
        pages = _coverage.distinct_pages(rows)
        scored.append((run, pages, len(rows) - pages))
    picked = _coverage.pick_best_run(scored)
    if picked is None:
        raise SystemExit(f"no usable run under {raw / domain}")
    return picked


def clean(text: str) -> str:
    return " ".join(_TAGS.sub(" ", text).split())


def name_candidates(rows: list[dict], run_dir: Path) -> list[tuple[str, str]]:
    """(where it came from, the text) for the homepage's own names. Evidence, not an answer."""
    home = next(
        (
            r
            for r in rows
            if r.get("status") == 200 and (r.get("url") or "").rstrip("/").count("/") == 2
        ),
        None,
    )
    if home is None:
        return []
    stored = run_dir / (home.get("stored_file") or "")
    if not stored.is_file():
        return []
    html = stored.read_text(encoding="utf-8", errors="replace")
    out = []
    for label, pattern in (("og:site_name", _OG_SITE), ("<title>", _TITLE), ("<h1>", _H1)):
        found = pattern.search(html)
        if found:
            text = clean(found.group(1))
            if text:
                out.append((label, text[:120]))
    return out


def measure(domain: str, run_dir: Path) -> dict:
    rows = read_manifest(run_dir)
    html = []
    for row in rows:
        sig = signals_for(row, run_dir)
        if sig.kind == "html" and not sig.file_missing and sig.dom_text_chars:
            html.append(sig)
    if not html:
        raise SystemExit(f"{domain}: no readable HTML pages in {run_dir}")
    return {
        "domain": domain,
        "run": run_dir.name,
        "rows": len(rows),
        "html_pages": len(html),
        # The emptiest page is the best available estimate of chrome alone. classify_run allows
        # 25% deviation, so taking the minimum exactly starts at 0% and leaves the whole budget.
        "chrome_dom_chars": min(s.dom_text_chars for s in html),
        "chrome_payload_chars": min(s.payload_text_chars for s in html),
        "names": name_candidates(rows, run_dir),
    }


def render(m: dict) -> str:
    d = m["domain"]
    lines = [
        f"# ---- {d} ----------------------------------------------------------------",
        f"# chrome_* MEASURED from {m['run']}: {m['html_pages']} readable HTML pages"
        + f" of {m['rows']} manifest rows.",
        "# Everything else is carried over from nepalpassport.gov.np, where it is marked CHOSEN.",
        f'[sites."{d}"]',
        f"chrome_dom_chars = {m['chrome_dom_chars']}      # MEASURED: emptiest page's DOM text",
        f"chrome_payload_chars = {m['chrome_payload_chars']}  # MEASURED: emptiest page's payload",
    ]
    for k, v in PORTABLE.items():
        lines.append(f"{k} = {v}")
    lines.append("")
    lines.append(f'[sites."{d}".extraction]')
    for k, v in PORTABLE_EXTRACTION.items():
        lines.append(f"{k} = {v}")
    lines += [
        "# 0 + tolerance 1.0 DISABLES this guard for the first pass: the real figure is whatever",
        "# step 007a reports for this site. Run 007a, then set it and put the tolerance back to 0.1.",
        "expected_chrome_blocks = 0",
        "chrome_blocks_tolerance = 1.0",
        "",
        f'[sites."{d}".documents]',
    ]
    for k, v in PORTABLE_DOCUMENTS.items():
        lines.append(f"{k} = {v}")
    lines += ["", f'[sites."{d}".dedup]']
    for k, v in PORTABLE_DEDUP.items():
        lines.append(f"{k} = {v}")
    lines += [
        "# Same first-pass rule: 007a's shared_blocks.json holds the true numbers.",
        "expected_shared_blocks = 0",
        "expected_shared_chars = 0",
        "",
        f'[sites."{d}".metadata]',
        "# TODO_VERIFY: set from the candidates below; the column is NOT NULL, so a wrong name is",
        "# worse than a placeholder that fails loudly.",
        'office_name_ne = "TODO_VERIFY"',
        'office_name_en = "TODO_VERIFY"',
    ]
    for k, v in PORTABLE_METADATA.items():
        lines.append(f"{k} = {v}")
    lines.append("# document_types intentionally omitted: per-site Nepali title patterns, and")
    lines.append(
        "# document_type is nullable. Fill later from real titles; no reprocessing needed."
    )
    if m["names"]:
        lines.append("# Homepage name candidates, with their source:")
        for label, text in m["names"]:
            script = "devanagari" if _DEVANAGARI.search(text) else "latin"
            lines.append(f"#   {label:14} [{script}] {text}")
    else:
        lines.append("# No homepage name candidates found; read a page of this site by hand.")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("domains", nargs="*", help="e.g. donidcr.gov.np")
    parser.add_argument("--all", action="store_true", help="every domain in crawler/sites.toml")
    parser.add_argument("--run", help="a specific run name; default is the fullest manifest")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")  # Nepali candidates on a cp1252 console

    raw = raw_root()
    domains = list(args.domains)
    if args.all:
        import tomllib

        with open(REPO / "crawler" / "sites.toml", "rb") as handle:
            domains = sorted(tomllib.load(handle).get("sites", {}))
    if not domains:
        parser.error("give a domain or --all")

    for domain in domains:
        run_dir = (raw / domain / args.run) if args.run else best_run(domain, raw)
        if not (run_dir / "manifest.jsonl").is_file():
            print(f"# {domain}: no manifest at {run_dir}, skipped", file=sys.stderr)
            continue
        print(render(measure(domain, run_dir)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
