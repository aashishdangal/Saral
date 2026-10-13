"""Rebuild the frontier of a HARD-KILLED crawl from the pages it had already stored.

    python -m crawler.frontier nepalpolice.gov.np data\\raw\\nepalpolice.gov.np\\<run>
    python -m crawler.frontier <domain> <run dir> --out frontier.json     # also save the list

That preview reads the run directory and writes nothing there; with --out it writes one JSON file
elsewhere. To actually continue a dead run:

    scrapy crawl gov_site -a domain=<domain> -a reconstruct_from=<run name>

THE PROBLEM. A hard kill (OOM killer, TerminateProcess, power cut) skips Scrapy's clean close, and
Scrapy writes its queue and "already seen" set only on a clean close. The in-flight and queued
requests died with the process, and crawler/jobdir.py (rightly) refuses to resume that job state.

THE WAY OUT. What survives on disk is the manifest and every stored body. Feed each stored page
back through the spider's own parse() (crawler/replay.py does exactly that, offline) and collect
every URL the spider asked for. Those that never reached the manifest are the requests that were
queued or in flight when the process died. That set, minus anything already fetched, is the
rebuilt frontier. Nothing in a rebuilt frontier is in the manifest, so resuming from it re-fetches
no stored page; the stored pages' fingerprints are also pre-loaded into Scrapy's duplicate filter
(crawler/jobdir.py) so a LATER link to an already-fetched page is not fetched again either.

RECONSTRUCTED, NOT RECOVERED. This is a different mechanism from `-a resume=`. A graceful resume
CONTINUES a saved Scrapy queue and loses nothing. This starts a FRESH crawl (a new JOBDIR) seeded
with a frontier worked out after the fact, appending into the same raw run. The dead queue itself
is never read. It is an informed reassembly, and it can be wrong in these ways:

  * It only knows what is stored. A URL is in the frontier only if some STORED page linked to it.
    A page the dead process had fetched and parsed but not yet written to the manifest is
    re-fetched (its own parent is stored), so its links come back too; but if that page's parent
    was also unstored, the whole branch is unknown until something else links to it.
  * It cannot tell "never tried" from "tried and failed". A request that timed out, was refused
    for size (oversize), was blocked by robots.txt, or was refused by the old budget never reached
    the manifest, so it is in the frontier and will be tried once more. That wastes a request or
    a download of up to the size cap; it never hides a page.
  * The dead process's counters (failures, oversize list, refused list, dropped, discovery) died
    with it. They are not rebuilt and coverage.json does not pretend otherwise.
  * The decisions are TODAY'S. The frontier is what the CURRENT parse() and CURRENT sites.toml
    (host policy, depth_limit) would ask for given the stored pages, not what the dead process,
    which may have run older code or a smaller depth limit, actually queued. Raising depth_limit
    makes the rebuilt frontier larger than the dead one was, never smaller.
  * Request order is recomputed (same priorities, but ties fall in replay order, not queue order).
  * A truncated last manifest line, or a row whose stored body is missing, is skipped and counted.
    Such a page is treated as NOT fetched, so it is fetched again rather than assumed present.

The resulting coverage.json says all of this: `resume.kind` is "reconstructed_frontier", and a
clean finish is `nothing_left_in_reconstructed_frontier`, never `nothing_left_to_fetch`, because
"the frontier we reassembled ran dry" is not a claim about the site.

Reads only. No network. Importing this pulls in Scrapy (through the spider), like crawler/replay.py.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path

from crawler.recover_coverage import MANIFEST_FILENAME, _read_manifest
from crawler.replay import Prediction, replay, url_key
from crawler.spiders.gov_site import GovSiteSpider

# The manifest fields replay.response_from_row reads. A row missing one cannot be replayed, and
# is then treated as not fetched (see "A truncated last manifest line" above).
REQUIRED_ROW_KEYS = (
    "url",
    "final_url",
    "redirect_urls",
    "status",
    "content_type",
    "content_encoding",
    "depth",
    "referer",
    "title_hint",
    "discovered_via",
    "discovered_language",
    "stored_file",
)
# Only these two callbacks exist on the spider; a frontier file naming anything else is refused.
CALLBACKS = ("parse", "parse_sitemap")


class FrontierError(Exception):
    """A frontier cannot be rebuilt from this run directory; the message says why."""


@dataclass
class Frontier:
    run_dir: Path
    pending: list[Prediction]  # requests to make, in discovery order
    # Hex fingerprints of every URL that was actually fetched (requested URL, redirect hops and
    # final URL). Pre-loaded into the duplicate filter so none of them is requested again.
    seen_keys: list[str]
    manifest_rows: int  # readable manifest rows
    rows_replayed: int  # of those, rows whose stored body could be replayed
    unreadable_lines: int  # truncated / non-JSON manifest lines, skipped
    rows_unusable: int  # readable rows that could not be replayed; treated as NOT fetched
    stored_not_rediscovered: int  # stored pages today's parse() would never have requested
    dropped_by_depth: int  # links the replay dropped at the depth limit
    depth_limit: int

    def facts(self) -> dict:
        """What coverage.json records about how this frontier was assembled."""
        return {
            "urls_rebuilt": len(self.pending),
            "manifest_rows_read": self.manifest_rows,
            "manifest_rows_replayed": self.rows_replayed,
            "unreadable_manifest_lines": self.unreadable_lines,
            "rows_not_replayable": self.rows_unusable,
            "stored_pages_not_rediscovered": self.stored_not_rediscovered,
            "links_dropped_by_depth_on_replay": self.dropped_by_depth,
            "depth_limit_used": self.depth_limit,
        }


def _usable(row: dict, run_dir: Path) -> bool:
    if not all(key in row for key in REQUIRED_ROW_KEYS):
        return False
    stored = row["stored_file"]
    # stored_file is a bare file name; anything with a separator is not ours to open.
    return isinstance(stored, str) and Path(stored).name == stored and (run_dir / stored).is_file()


def rebuild_frontier(spider: GovSiteSpider, run_dir: Path) -> Frontier:
    """Replay the stored pages of `run_dir` and return the requests that never reached it.

    `spider` is only used to run parse(): pass a throwaway one (never the live crawler's), since
    parsing records into the spider's coverage counters. Writes nothing.
    """
    if not (run_dir / MANIFEST_FILENAME).is_file():
        raise FrontierError(
            f"{run_dir} has no {MANIFEST_FILENAME}; this is not a raw run directory."
        )
    rows, unreadable = _read_manifest(run_dir / MANIFEST_FILENAME)
    usable = [row for row in rows if _usable(row, run_dir)]

    report = replay(spider, run_dir, rows=usable)

    # A page counts as fetched under its requested URL, each redirect hop and its final URL: every
    # one of those went through Scrapy's duplicate filter during the crawl.
    fetched: set[str] = set()
    for row in usable:
        for url in (row["url"], row["final_url"], *row["redirect_urls"]):
            fetched.add(url_key(url))
    pending = [p for p in report.unfetched if url_key(p.url) not in fetched]

    return Frontier(
        run_dir=run_dir,
        pending=pending,
        seen_keys=sorted(fetched),
        manifest_rows=len(rows),
        rows_replayed=len(usable),
        unreadable_lines=unreadable,
        rows_unusable=len(rows) - len(usable),
        stored_not_rediscovered=len(report.not_predicted),
        dropped_by_depth=report.dropped_by_depth,
        depth_limit=spider.config.depth_limit,
    )


def to_jsonable(frontier: Frontier) -> list[dict]:
    return [
        {"url": p.url, "callback": p.callback, "priority": p.priority, **p.fields}
        for p in frontier.pending
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m crawler.frontier",
        description="Preview the frontier of a hard-killed crawl, rebuilt offline. Writes nothing "
        "in the run directory.",
    )
    parser.add_argument("domain")
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--out", type=Path, help="also save the rebuilt URLs here as JSON")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):  # titles are Nepali; see crawler/replay.py
        sys.stdout.reconfigure(encoding="utf-8")

    if args.out is not None and args.run_dir.resolve() in args.out.resolve().parents:
        print("error: --out must not be inside the run directory (it is raw data)", file=sys.stderr)
        return 2
    try:
        frontier = rebuild_frontier(GovSiteSpider(domain=args.domain), args.run_dir)
    except FrontierError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    by_source: dict[str, int] = {}
    for p in frontier.pending:
        by_source[p.fields["discovered_via"]] = by_source.get(p.fields["discovered_via"], 0) + 1
    print(f"manifest rows read: {frontier.manifest_rows} ({frontier.unreadable_lines} unreadable)")
    print(f"rows replayed: {frontier.rows_replayed} ({frontier.rows_unusable} not replayable)")
    print(
        f"stored pages today's parse() would not have requested: {frontier.stored_not_rediscovered}"
    )
    print(f"links dropped at depth limit {frontier.depth_limit}: {frontier.dropped_by_depth}")
    print(f"RECONSTRUCTED frontier: {len(frontier.pending)} URL(s) not yet fetched")
    print(f"  by discovery source: {by_source}")
    shallow = sum(1 for p in frontier.pending if p.fields["depth"] <= 7)
    print(f"  at depth <= 7 (the previous default limit): {shallow}")
    for p in frontier.pending[:5]:
        print(f"  e.g. depth {p.fields['depth']} {p.url}")
    if args.out is not None:
        args.out.write_text(
            json.dumps(to_jsonable(frontier), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
