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
    ("nepal.gov.np", "national portal"),
    ("mofa.gov.np", "attestation"),
    ("nepalconsular.gov.np", "attestation"),
    ("nepalpolice.gov.np", "police clearance"),
    ("election.gov.np", "voter registration"),
    ("ssf.gov.np", "social security"),
    ("customs.gov.np", "customs, baggage"),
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


def run_dirs(domain: str) -> list[pathlib.Path]:
    base = RAW / domain
    return sorted((p for p in base.glob("*/") if p.is_dir()), key=lambda p: p.name) if base.is_dir() else []


def facts(domain: str) -> dict:
    """Everything we can say about a domain, read only from disk."""
    runs = run_dirs(domain)
    best: pathlib.Path | None = None
    best_rows = -1
    for run in runs:
        manifest = run / "manifest.jsonl"
        rows = sum(1 for _ in manifest.open(encoding="utf-8")) if manifest.is_file() else 0
        if rows > best_rows:
            best, best_rows = run, rows
    if best is None:
        return {"domain": domain, "runs": 0, "rows": 0, "mb": 0.0, "state": "not started"}
    # On a tie (commonly 0 rows for a site that never answered), prefer the most recent attempt.
    for run in runs:
        manifest = run / "manifest.jsonl"
        rows = sum(1 for _ in manifest.open(encoding="utf-8")) if manifest.is_file() else 0
        if rows == best_rows:
            best = run

    kinds: collections.Counter[str] = collections.Counter()
    manifest = best / "manifest.jsonl"
    if manifest.is_file():
        for line in manifest.open(encoding="utf-8"):
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue  # a torn last line: counted as unreadable, never guessed at
            kinds[(row.get("content_type") or "").split(";")[0]] += 1

    size = sum(f.stat().st_size for f in best.iterdir() if f.is_file())
    report = best / "coverage.json"
    coverage = json.loads(report.read_text(encoding="utf-8")) if report.is_file() else {}
    stopped = coverage.get("stopped_because")

    if not report.is_file():
        state = "crawled, no report" if best_rows else "**failed** — nothing fetched"
    else:
        state = STATE.get(stopped, f"`{stopped}`")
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
        "state": state,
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
