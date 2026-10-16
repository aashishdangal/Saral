"""Regenerate the measured parts of docs/crawl-coverage.md from what is on disk.

WHY: that file is the answer to "what have we actually crawled?", and a hand-maintained answer
drifts into fiction the moment a crawl finishes. Everything between the GENERATED markers is
rewritten from data/raw/ each run; the prose outside them (how to read a report, the known
defects, the per-site diagnoses) is hand-written and never touched.

This script only ever READS data/raw/. It writes one Markdown file.

Run after any crawl, or any change that affects coverage:
    .venv\\Scripts\\python.exe scripts/update_crawl_coverage.py
"""

from __future__ import annotations

import collections
import datetime
import json
import pathlib
import sys
from urllib.parse import urlparse

ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
DOC = ROOT / "docs" / "crawl-coverage.md"

BEGIN = "<!-- BEGIN GENERATED: measured -->"
END = "<!-- END GENERATED: measured -->"

# The Phase 1 target set, in the order docs/crawl-targets.md lists it. Service names come from that
# file; they are a record of intent, NOT a verified fact about what each site provides.
PHASE_1 = [
    ("nepalpassport.gov.np", "passport"),
    ("donidcr.gov.np", "national ID, birth/death/marriage"),
    ("dotm.gov.np", "driving licence"),
    ("ird.gov.np", "PAN, VAT"),
    ("moha.gov.np", "citizenship rules"),
    ("ocr.gov.np", "company registration"),
    ("dofe.gov.np", "labour permit"),
    ("immigration.gov.np", "visas"),
    ("mofa.gov.np", "attestation"),
    ("nepalconsular.gov.np", "attestation"),
    ("nepalpolice.gov.np", "police clearance"),
    ("election.gov.np", "voter registration"),
    ("ssf.gov.np", "social security"),
    ("customs.gov.np", "customs, baggage"),
    # Added 2026-10-16, after nepal.gov.np proved uncrawlable without a rendered browser.
    # nepal.gov.np itself was removed from the set later the same day (developer's decision):
    # its data stays on disk under data/raw/, which is never modified, but it is no longer a
    # Phase 1 target and so no longer appears in the coverage table.
    ("moest.gov.np", "education equivalence, foreign-study NOC"),
    ("mowcsc.gov.np", "social security allowance, senior citizen and disability ID"),
    ("opmcm.gov.np", "Hello Sarkar grievances, cross-government"),
]

# How a stopped_because value reads as a one-word state. Deliberately conservative: anything that
# is not a clean exhaustion is NOT called complete.
STATE = {
    "nothing_left_to_fetch": "**complete**",
    "nothing_left_in_reconstructed_frontier": "**complete** (rebuilt frontier)",
    "budget_exhausted": "**partial** — budget exhausted",
    "no_links_discovered": "**unreachable** — no links found",
    "outage": "**failed** — no seed answered",
    "interrupted": "**partial** — interrupted",
    "running": "**crawling now**",
    "unknown_process_died": "**partial** — process died",
}


# A live crawl rewrites its snapshot every few seconds, so this much silence means the process is
# gone. Generous on purpose: a stalled-but-alive spider waiting on a slow government server should
# not be declared dead, and calling a stopped run "partial" too late is harmless where calling a
# dead one "crawling now" in a committed document is not.
STALE_SNAPSHOT_SECONDS = 240


def snapshot_age_seconds(coverage: dict) -> float | None:
    """How long ago this report was written, or None if it cannot be told."""
    written = coverage.get("written_at") or coverage.get("ended_at")
    if not written:
        return None
    try:
        then = datetime.datetime.fromisoformat(written)
    except (TypeError, ValueError):
        return None
    if then.tzinfo is None:
        then = then.replace(tzinfo=datetime.UTC)
    return (datetime.datetime.now(datetime.UTC) - then).total_seconds()


def run_dirs(domain: str) -> list[pathlib.Path]:
    base = RAW / domain
    return sorted((p for p in base.glob("*/") if p.is_dir()), key=lambda p: p.name) if base.is_dir() else []


def read_manifest(manifest: pathlib.Path) -> tuple[list[dict], int]:
    """Parsed rows, and how many lines could not be read.

    Read as BYTES and decoded per line. A real crawl produced a manifest with binary garbage and
    NUL bytes written mid-file (donidcr, 2026-10-13), and a whole-file `open(encoding="utf-8")`
    raises on it -- which crashed this script instead of reporting the damage. A tool whose job is
    to say what we have must survive damaged input and count it, not die on it.
    """
    if not manifest.is_file():
        return [], 0
    rows: list[dict] = []
    unreadable = 0
    for raw in manifest.read_bytes().split(b"\n"):
        if not raw.strip():
            continue
        try:
            rows.append(json.loads(raw.decode("utf-8")))
        except (UnicodeDecodeError, json.JSONDecodeError):
            unreadable += 1  # damaged or torn: counted, never guessed at
    return rows, unreadable


def distinct_pages(rows: list[dict]) -> int:
    """How many distinct PAGES a manifest covers, with `www.` collapsed into the bare host.

    WHY not just count rows, and why not just count distinct URLs either. Rows reward duplication.
    Distinct URLs look like they fix that but do not, because the duplication that actually happened
    was across hostnames: before canonical_host() existed, nepalpolice.gov.np was crawled under both
    nepalpolice.gov.np and www.nepalpolice.gov.np, and `https://x/1` and `https://www.x/1` are
    different strings. MEASURED on that run: 5,974 rows, 5,974 distinct URLs, 2,906 distinct pages.

    Either of the simpler counts would make that run beat a later, clean, strictly better one -- in
    the file whose whole job is to say what we really have. So the host is normalised first.
    """
    seen = set()
    for row in rows:
        url = row.get("url")
        if not url:
            continue
        parsed = urlparse(url)
        host = (parsed.hostname or "").removeprefix("www.")
        seen.add((host, parsed.path, parsed.query))
    return len(seen)


# When two runs cover materially the same ground, the cleaner one is the better corpus. Within this
# margin the page counts are treated as equal and duplicates decide it.
NEAR_TIE = 0.02


def pick_best_run(scored: list[tuple[pathlib.Path, int, int]]) -> pathlib.Path | None:
    """The run that is actually the best corpus, from (run, distinct_pages, duplicate_rows).

    Coverage comes first: more distinct pages wins, because no amount of tidiness replaces content.
    But a run only one page ahead should not win while carrying hundreds of redundant files, and
    that was real. opmcm.gov.np's pre-fix run has 1,253 distinct pages and 677 duplicate rows (it
    was crawled under two hostnames); the clean re-crawl has 1,252 and none. Judging on pages alone
    handed the record to the dirty run by a single page, and step 012 reads the run this file names.

    So among runs within NEAR_TIE of the leader -- the same ground, by any honest reading -- the one
    with the fewest duplicates wins. Ties after that go to the most recent attempt, which matters
    for a site that never answered and has several empty runs.
    """
    if not scored:
        return None
    floor = max(pages for _run, pages, _dupes in scored) * (1 - NEAR_TIE)
    # Fewest duplicates first; then -index, so that among equals the LATER run (runs are sorted by
    # timestamp) is preferred.
    contenders = [
        (dupes, -index, run)
        for index, (run, pages, dupes) in enumerate(scored)
        if pages >= floor
    ]
    return min(contenders)[2]


def facts(domain: str) -> dict:
    """Everything we can say about a domain, read only from disk."""
    runs = run_dirs(domain)
    scored = []
    for run in runs:
        rows, _ = read_manifest(run / "manifest.jsonl")
        pages = distinct_pages(rows)
        scored.append((run, pages, len(rows) - pages))
    best = pick_best_run(scored)
    if best is None:
        return {"domain": domain, "runs": 0, "rows": 0, "mb": 0.0, "state": "not started"}

    parsed, unreadable = read_manifest(best / "manifest.jsonl")
    best_rows = len(parsed)
    kinds: collections.Counter[str] = collections.Counter()
    for row in parsed:
        kinds[(row.get("content_type") or "").split(";")[0]] += 1

    size = sum(f.stat().st_size for f in best.iterdir() if f.is_file())
    report = best / "coverage.json"
    coverage = json.loads(report.read_text(encoding="utf-8")) if report.is_file() else {}
    stopped = coverage.get("stopped_because")

    if not report.is_file():
        state = "crawled, no report" if best_rows else "**failed** — nothing fetched"
    else:
        state = STATE.get(stopped, f"`{stopped}`")
        # "crawling now" is a claim about RIGHT NOW, and this file is committed and read later.
        # A snapshot only says a crawl was running when it was written; coverage.json's own schema
        # note spells this out -- "if nothing is writing to this directory any more, the process
        # died". When the 2026-10-16T131102Z run was stopped by hand, five sites kept reporting
        # "crawling now" into a document that would then be committed saying so. Age the snapshot
        # instead of trusting it: a crawl writes one every few seconds, so minutes of silence means
        # the process is gone, and partial-and-stopped is the honest verdict.
        if stopped == "running":
            age = snapshot_age_seconds(coverage)
            if age is not None and age > STALE_SNAPSHOT_SECONDS:
                state = (
                    f"**partial** — stopped; last snapshot {age / 60:,.0f} min old, process gone"
                )
        # Older reports predate `no_links_discovered`, so a stale "nothing_left_to_fetch" cannot
        # tell "the frontier ran dry" from "we never found one" -- nepal.gov.np is exactly that:
        # one page, reported as a clean finish. The page count settles it without needing the
        # newer field or an invented threshold: fetching a second page PROVES a link was followed,
        # so only a 1-2 page "complete" is actually ambiguous.
        if stopped in ("nothing_left_to_fetch", "nothing_left_in_reconstructed_frontier") and (
            coverage.get("pages_fetched") or 0
        ) <= 2:
            state = "**unreachable** — only 1–2 pages fetched"
        # "The frontier ran dry" still is not "we got the site" if WE threw URLs away. Two ways
        # that happens, both real: the depth limit, and our own host policy. donidcr and dotm both
        # reported a clean finish with zero PDFs, because their documents sit on a shared CDN
        # (giwmscdnone.gov.np) that was not in asset_hosts -- 302 document links discarded in
        # silence. Never print "complete" over a known discard.
        if state.startswith("**complete**"):
            discarded = []
            if (coverage.get("dropped") or {}).get("by_depth"):
                discarded.append(f"{coverage['dropped']['by_depth']:,} past the depth limit")
            discovery = coverage.get("discovery") or {}
            found = (discovery.get("links_found") or {}).get("total")
            followed = discovery.get("links_followed")
            if isinstance(found, int) and isinstance(followed, int) and found > followed:
                discarded.append(f"{found - followed:,} by the host policy")
            if discarded:
                state = "**partial** — " + ", ".join(discarded)

    return {
        "domain": domain,
        "runs": len(runs),
        "run": best.name,
        "rows": best_rows,
        "mb": size / 1e6,
        "html": kinds.get("text/html", 0),
        "pdf": kinds.get("application/pdf", 0),
        "img": sum(v for k, v in kinds.items() if k.startswith("image/")),
        "state": (
            # Damaged lines outrank every other verdict: a run whose records cannot be read is
            # not a run we have, whatever its crawl report says.
            f"**DAMAGED** — {unreadable:,} unreadable manifest line(s)"
            if unreadable and not coverage.get("in_progress")
            else state
        ),
        "unreadable": unreadable,
        "stopped": stopped,
        "reconstructed": coverage.get("reconstructed"),
        "in_progress": coverage.get("in_progress"),
        "budget": coverage.get("max_requests"),
        "by_depth": (coverage.get("dropped") or {}).get("by_depth"),
        "refused": (coverage.get("requests") or {}).get("refused_by_budget"),
    }


def generated_block() -> str:
    rows = [facts(domain) for domain, _ in PHASE_1]
    services = dict(PHASE_1)

    total_files = sum(1 for f in RAW.glob("*/*/*") if f.is_file())
    total_mb = sum(f.stat().st_size for f in RAW.glob("*/*/*") if f.is_file()) / 1e6

    complete = sum(1 for r in rows if r["state"].startswith("**complete**"))
    partial = sum(1 for r in rows if "partial" in r["state"])
    not_started = sum(1 for r in rows if r["state"] == "not started")

    out: list[str] = [BEGIN, ""]
    out.append(
        f"**Generated {datetime.date.today().isoformat()}** by "
        "`scripts/update_crawl_coverage.py`, from the files on disk. Re-run it after every crawl; "
        "do not hand-edit anything between the generated markers."
    )
    out.append("")
    out.append(f"**Totals on disk:** {total_mb:,.0f} MB across {total_files:,} files.")
    out.append("")
    out.append(
        f"**Phase 1 is {len(PHASE_1)} federal sites: {complete} complete, {partial} partial, "
        f"{not_started} not started.** A site is called complete only when its own report says the "
        "frontier was genuinely exhausted — never because it has data."
    )
    out.append("")
    out.append("| # | Site | Service | Pages | MB | State |")
    out.append("|---|---|---|---|---|---|")
    for i, row in enumerate(rows, start=1):
        pages = f"{row['rows']:,}" if row["rows"] else ("0" if row["runs"] else "—")
        mb = f"{row['mb']:,.0f}" if row["runs"] else "—"
        out.append(
            f"| {i} | `{row['domain']}` | {services[row['domain']]} | {pages} | {mb} | {row['state']} |"
        )
    out.append("")

    out.append("### Measured per site")
    out.append("")
    out.append("| Site | Run | HTML | PDF | Images | Budget | Behind depth | Refused |")
    out.append("|---|---|---|---|---|---|---|---|")
    for row in rows:
        if not row["runs"]:
            continue

        def show(value: object) -> str:
            # null means UNKNOWN (it lived only in a dead process), never zero. Keep that visible.
            return "unknown" if value is None else f"{value:,}" if isinstance(value, int) else str(value)

        out.append(
            f"| `{row['domain']}` | `{row.get('run', '—')}` | {row.get('html', 0):,} | "
            f"{row.get('pdf', 0):,} | {row.get('img', 0):,} | {show(row.get('budget'))} | "
            f"{show(row.get('by_depth'))} | {show(row.get('refused'))} |"
        )
    out.append("")
    out.append(
        "`unknown` is not zero. Those counters lived only in a crawl process that died, so the "
        "report records them as `null` rather than asserting a value."
    )
    out.append("")
    out.append(END)
    return "\n".join(out)


def main() -> int:
    if not DOC.is_file():
        print(f"missing {DOC}", file=sys.stderr)
        return 1
    text = DOC.read_text(encoding="utf-8")
    if BEGIN not in text or END not in text:
        print(
            f"{DOC.name} has no generated markers; add {BEGIN} / {END} around the measured section",
            file=sys.stderr,
        )
        return 1
    head, _, rest = text.partition(BEGIN)
    _, _, tail = rest.partition(END)
    DOC.write_text(head + generated_block() + tail, encoding="utf-8")
    print(f"regenerated the measured section of {DOC.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
