r"""Measure a site's block document-frequency histogram and derive its extraction config.

    .venv\Scripts\python.exe scripts/measure_chrome.py ird.gov.np
    .venv\Scripts\python.exe scripts/measure_chrome.py --all

WHY. processing/extract_run.py refuses to run unless no block's document frequency sits within
`df_gap_margin` of `chrome_df_share`, and its error says to "re-measure the histogram and move
the threshold into the gap". There was nothing that measured the histogram, so the threshold was
copied from nepalpassport.gov.np (0.75) and collided with real content blocks on other sites --
`dofe` had three at 0.73-0.74, `immigration` three at 0.71-0.75. This does the measuring.

A chrome block is text that appears on nearly every page: the header, footer and menus. Content
appears on few. So the frequencies are bimodal, and a threshold belongs in the EMPTY BAND between
the two humps -- not at a number chosen in advance. This finds the widest such band and reports
the threshold at its midpoint, which maximises the distance to the nearest real block.

It also derives, at that threshold, the two figures extract_run and dedup_run check and which
cannot be known before extraction has run once:
  expected_chrome_blocks   how many distinct blocks are chrome
  expected_shared_blocks   repeated-but-not-chrome blocks (the shared FAQ text, kept once)
  expected_shared_chars    their total length

Reads data/raw only, and nothing else: the pool is EVERY distinct fetched HTML page of the run,
which is what extract_run measures over, so no classification is needed first.
"""

from __future__ import annotations

import argparse
import importlib.util
import itertools
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from crawler.pipelines import raw_root
from processing.classify_run import read_manifest
from processing.extract_html import chrome_blocks, document_frequency, page_blocks
from processing.filtering import content_kind

_spec = importlib.util.spec_from_file_location(
    "update_crawl_coverage", REPO / "scripts" / "update_crawl_coverage.py"
)
_coverage = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_coverage)

# Carried from nepalpassport, where its comment marks it chosen, and used here only to split
# "repeated" from "chrome" once the chrome threshold itself has been measured.
SHARED_DF_SHARE = 0.5
PAYLOAD_MIN_CHARS = 3
# A usable band has to be at least twice the margin wide, or a block still lands inside it.
MIN_GAP = 0.10
SEARCH_LOW, SEARCH_HIGH = 0.50, 0.995


def best_run(domain: str) -> Path | None:
    scored = []
    for run in _coverage.run_dirs(domain):
        manifest = run / "manifest.jsonl"
        if not manifest.is_file():
            continue
        rows, _ = _coverage.read_manifest(manifest)
        pages = _coverage.distinct_pages(rows)
        scored.append((run, pages, len(rows) - pages))
    return _coverage.pick_best_run(scored)


def build_pool(run_dir: Path) -> list[list]:
    """Blocks per distinct HTML page, exactly as extract_run builds them."""
    pool: dict[str, str] = {}
    for row in read_manifest(run_dir):
        stored = run_dir / row["stored_file"]
        if row.get("status") != 200 or content_kind(row.get("content_type", "")) != "html":
            continue
        if not stored.is_file():
            continue
        pool.setdefault(row["body_sha256"], stored.read_text(encoding="utf-8", errors="replace"))
    return [page_blocks(html, PAYLOAD_MIN_CHARS) for html in pool.values()]


def widest_gap(freqs: list[float]) -> tuple[float, float] | None:
    """The widest empty band in the search range, as (low, high). None if there is none."""
    points = [SEARCH_LOW] + sorted(f for f in freqs if SEARCH_LOW <= f <= SEARCH_HIGH)
    points.append(SEARCH_HIGH)
    best = None
    for low, high in itertools.pairwise(points):
        if best is None or (high - low) > (best[1] - best[0]):
            best = (low, high)
    if best is None or (best[1] - best[0]) < MIN_GAP:
        return None
    return best


def measure(domain: str) -> None:
    run = best_run(domain)
    if run is None:
        print(f"=== {domain}: no usable run")
        return
    pages = build_pool(run)
    if not pages:
        print(f"=== {domain}: no readable HTML pages in {run.name}")
        return
    freqs = document_frequency(pages)
    print(f"=== {domain}  ({len(pages)} distinct HTML pages, run {run.name})")

    # The histogram, coarse: enough to see the two humps and the band between them.
    buckets: dict[int, int] = {}
    for f in freqs.values():
        buckets[int(f * 20)] = buckets.get(int(f * 20), 0) + 1
    for b in sorted(buckets):
        lo, hi = b / 20, (b + 1) / 20
        bar = "#" * min(40, buckets[b])
        print(f"    {lo:.2f}-{hi:.2f}  {buckets[b]:>5}  {bar}")

    gap = widest_gap(list(freqs.values()))
    if gap is None:
        near = sorted(f for f in freqs.values() if SEARCH_LOW <= f <= SEARCH_HIGH)
        print(
            f"    NO BAND of {MIN_GAP} between {SEARCH_LOW} and {SEARCH_HIGH}: the frequencies are"
            f" continuous here ({len(near)} blocks in range). This site needs a human decision, not"
            " a threshold. Its blocks in range:"
        )
        for f in near[:10]:
            text = next(t for t, v in freqs.items() if v == f)
            print(f"      {f:.3f}  {text[:60]!r}")
        return

    low, high = gap
    share = round((low + high) / 2, 3)
    chrome = chrome_blocks(pages, share)
    shared = chrome_blocks(pages, SHARED_DF_SHARE) - chrome
    shared_chars = sum(len(t) for t in shared)
    print(f"    widest empty band: {low:.3f} - {high:.3f}  (width {high - low:.3f})")
    print(f"    chrome_df_share = {share}        # MEASURED: midpoint of that band")
    print(f"    expected_chrome_blocks = {len(chrome)}")
    print(f"    expected_shared_blocks = {len(shared)}")
    print(f"    expected_shared_chars = {shared_chars}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("domains", nargs="*")
    parser.add_argument(
        "--all", action="store_true", help="every site in processing/site_rules.toml"
    )
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")

    domains = list(args.domains)
    if args.all:
        import tomllib

        with open(REPO / "processing" / "site_rules.toml", "rb") as handle:
            domains = sorted(tomllib.load(handle).get("sites", {}))
    if not domains:
        parser.error("give a domain or --all")
    for domain in domains:
        if not (raw_root() / domain).is_dir():
            print(f"=== {domain}: nothing crawled")
            continue
        measure(domain)
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
