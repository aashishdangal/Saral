r"""Write a live, human-readable snapshot of a running crawl to crawling-info.md.

WHY this exists: a 12-hour crawl across 15 sites produces 15 separate coverage.json files and 15
separate Scrapy logs. Answering "how is it going?" from those by hand is slow and easy to get wrong,
and the interesting question is usually not the page count but "is anything broken, and what do I do
about it?". This script answers both in one file, rewritten on a timer.

It is deliberately NOT the same thing as docs/crawl-coverage.md:
  * crawl-coverage.md is the committed RECORD of what we have crawled. It is regenerated after a
    crawl and reviewed by a person.
  * crawling-info.md is a live DASHBOARD of a crawl in flight. It is gitignored, overwritten every
    few seconds, and is worthless once the crawl ends.
Mixing the two would mean committing a file that changes every 30 seconds.

This script only ever READS data/raw/ and logs/. It writes one Markdown file.

Run once:    .venv\Scripts\python.exe scripts/crawl_info.py
Run a watch: .venv\Scripts\python.exe scripts/crawl_info.py --watch 30
"""

from __future__ import annotations

import argparse
import datetime
import ipaddress
import json
import pathlib
import sys
import time
import tomllib

ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
LOGS = ROOT / "logs"
OUT = ROOT / "crawling-info.md"
SITES_TOML = ROOT / "crawler" / "sites.toml"

# What a Twisted/Scrapy failure reason actually means, and the action it implies. Keys are the
# reason strings Scrapy records in coverage.json's failures.by_reason.
#
# Each entry is (what it means, what to do). The advice is for a person: this script never changes
# configuration, because widening a crawl's scope or loosening a limit is a decision, not a cleanup.
DIAGNOSES: dict[str, tuple[str, str]] = {
    "TCPTimedOutError": (
        "the TCP connection was attempted but the server never answered in time",
        (
            "Check the scheme on the failed URLs. If they are http:// on a site served over https, "
            "the server is probably not listening on port 80 and the links are stale; the fix is "
            "to upgrade http->https for the site's own host before requesting. If they are "
            "https://, the server is slow or rate-limiting: raise download_delay in sites.toml."
        ),
    ),
    "TimeoutError": (
        "the request exceeded DOWNLOAD_TIMEOUT",
        (
            "Usually a slow government server under load. A handful is normal; if it is most of a "
            "site, raise download_delay rather than the timeout, so we press the server less."
        ),
    ),
    "DNSLookupError": (
        "the hostname did not resolve",
        (
            "The host is wrong, retired, or DNS is failing. Verify the domain in "
            "docs/crawl-targets.md by opening it yourself before changing crawler/sites.toml - "
            "never guess a replacement."
        ),
    ),
    "ConnectionRefusedError": (
        "the server actively refused the connection",
        "Nothing is listening on that port. Same first check as a timeout: look at the scheme.",
    ),
    "DownloadFailedError": (
        "the connection was made and then produced no usable response",
        (
            "Check which HOST the failed URLs are on, not which site reported them. MEASURED "
            "2026-10-16: all 13 of these were documents on giwmscdntwo.gov.np, a CDN twin that "
            "resolves and completes TLS and then closes every request, while giwmscdnone.gov.np "
            "serves the identical path (10 of 10 checked). That one is handled by DEAD_MIRRORS in "
            "crawler/discovery.py. A NEW host behaving this way needs the same check before any "
            "mapping is added: prove the twin serves the same file, never assume it."
        ),
    ),
    "ConnectionLost": (
        "the connection dropped mid-response",
        (
            "Common on flaky gov hosts; recon already recorded resets on donidcr and nepalpolice. "
            "Scrapy retries, so only worry if the count is large next to the pages fetched."
        ),
    ),
    "ResponseNeverReceived": (
        "the TLS handshake or the response failed after connecting",
        (
            "Most often an incomplete certificate chain. Run scripts/fetch_intermediates.py and "
            "check extra_ca_bundle for that site. NEVER disable TLS verification "
            "(crawl-targets.md rule 8)."
        ),
    ),
    "SSLError": (
        "TLS verification failed",
        (
            "Supply the missing intermediate via scripts/fetch_intermediates.py and "
            "extra_ca_bundle. Never turn verification off: an unverified chain lets anyone on the "
            "network path serve us forged government pages that Saral would then cite to a citizen "
            "as official."
        ),
    ),
}

# Non-failure outcomes that still need a person to decide something.
STOP_ADVICE: dict[str, tuple[str, str]] = {
    "budget_exhausted": (
        "the run spent its max_requests budget and stopped cleanly, so coverage is partial",
        (
            "Raise max_requests for that site in crawler/sites.toml and re-crawl, remembering the "
            "time cost: at 10s per request, 50,000 requests is about 139 hours."
        ),
    ),
    "no_links_discovered": (
        "a seed answered but no followable link was found, so the crawl never had a frontier",
        (
            "This is NOT coverage and says nothing about the site's size. The site needs its own "
            "discovery work (client-side rendering or an API), the way step 005b solved "
            "nepalpassport."
        ),
    ),
    "closespider_timeout": (
        "the run hit the deadline passed to run_crawls.py and closed gracefully",
        (
            "Expected on big sites in a fixed window. The queue was saved because the close was "
            "clean, so the run can be continued with -a resume=<run> instead of started over."
        ),
    ),
    "nothing_left_to_fetch": (
        "every URL the spider was willing to request was requested",
        (
            "No action needed. Still bounded by depth drops and failures, so it is not a claim "
            "that the site is fully archived."
        ),
    ),
    "nothing_left_in_reconstructed_frontier": (
        "a frontier rebuilt after a hard kill ran dry; the dead process's own queue is gone",
        "Anything the killed process knew that no stored page links to is unknown. Treat as partial.",
    ),
}

UNKNOWN_REASON = (
    "a failure reason this script does not have advice for",
    "Read that site's log under logs/ and add the reason to DIAGNOSES in scripts/crawl_info.py.",
)

# Some reasons carry the offending host or URL inside the string, so they can never match a dict
# key exactly: Scrapy reports "IgnoreRequest: robots.txt unavailable for ebulletin.election.gov.np".
# Matched as substrings, in order, after an exact DIAGNOSES lookup fails.
REASON_PATTERNS: tuple[tuple[str, tuple[str, str]], ...] = (
    (
        "robots.txt unavailable",
        (
            (
                "a host's robots.txt could not be fetched, so the spider refused to request "
                "anything from it"
            ),
            (
                "This is the crawler being correct, not broken: when a server's rules cannot be "
                "read we do not guess at them. The host contributes nothing to this run. If it is "
                "a host we need, check by hand whether its robots.txt is merely slow or genuinely "
                "missing, and raise the matter before considering ROBOTSTXT_OBEY for that site - "
                "which is a decision, not a fix."
            ),
        ),
    ),
    (
        "robots.txt",
        (
            "a request was refused because of a host's robots.txt",
            (
                "Respecting robots.txt is non-negotiable (CLAUDE.md crawling rules), so there is "
                "nothing to fix in the crawler. Record the gap in coverage instead."
            ),
        ),
    ),
)


def is_reachable_host(host: str) -> bool:
    """False for a host no request from here could ever reach.

    MEASURED 2026-10-16: nepalpolice.gov.np publishes document links to `http://192.168.12.53/`,
    a private address on its own network. The host policy rightly discarded them, but the advice
    attached to that finding said "add it to asset_hosts" -- which would be nonsense for an address
    that does not exist outside their LAN. A government CMS leaking an internal host means the file
    is unavailable at source: a fact to record, not a gap to close.
    """
    bare = host.split(":")[0]
    try:
        address = ipaddress.ip_address(bare)
    except ValueError:
        # A name, not an address. Only a dotted name can be resolved publicly.
        return "." in bare
    return not (
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_reserved
        or address.is_unspecified
    )


def diagnose(reason: str) -> tuple[str, str]:
    """What a failure reason means and what to do, exact match first, then substrings."""
    if reason in DIAGNOSES:
        return DIAGNOSES[reason]
    for needle, advice in REASON_PATTERNS:
        if needle in reason:
            return advice
    return UNKNOWN_REASON


def format_duration(seconds: float) -> str:
    """'3h 07m', '12m 30s', '45s'. Negative clamps to 0s so a passed deadline still reads sanely."""
    seconds = int(max(0, seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}h {minutes:02d}m"
    if minutes:
        return f"{minutes}m {secs:02d}s"
    return f"{secs}s"


def human_mb(num_bytes: int) -> str:
    return f"{num_bytes / (1024 * 1024):,.0f} MB"


def parse_duration(text: str) -> int:
    """'12h' / '90m' / '3600s' / '3600' -> seconds. Same shape as scripts/run_crawls.py."""
    text = (text or "").strip().lower()
    if not text:
        raise ValueError("empty duration")
    unit, body = text[-1], text[:-1]
    factors = {"h": 3600, "m": 60, "s": 1}
    try:
        value = float(body) * factors[unit] if unit in factors else float(text)
    except ValueError as exc:
        raise ValueError(f"not a duration: {text!r}") from exc
    if value <= 0:
        raise ValueError(f"duration must be positive: {text!r}")
    return int(value)


def site_names() -> list[str]:
    """Every configured site, so one that has not started yet is still listed as not started."""
    try:
        data = tomllib.loads(SITES_TOML.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return sorted(data.get("sites", {}))


def newest_run(domain: str) -> pathlib.Path | None:
    site_dir = RAW / domain
    if not site_dir.is_dir():
        return None
    runs = [p for p in site_dir.iterdir() if p.is_dir() and (p / "coverage.json").exists()]
    # Run directories are UTC timestamps, so the lexically largest name is the newest run.
    return max(runs, key=lambda p: p.name) if runs else None


def load_coverage(run_dir: pathlib.Path) -> dict | None:
    """A live snapshot is rewritten while we read it, so a partial read is normal, not an error."""
    try:
        return json.loads((run_dir / "coverage.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def dir_bytes(path: pathlib.Path) -> tuple[int, int]:
    total = count = 0
    for item in path.rglob("*"):
        if item.is_file():
            try:
                total += item.stat().st_size
                count += 1
            except OSError:
                pass
    return total, count


def classify(cov: dict) -> str:
    """One short phrase for the State column.

    Mirrors the honesty rules in docs/crawl-coverage.md: 'complete' is only ever claimed from the
    report's own stopped_because, never because a site happens to have data.
    """
    if cov.get("in_progress"):
        return "crawling now"
    if cov.get("outage"):
        return "FAILED - no seed answered"
    stopped = cov.get("stopped_because") or cov.get("close_reason") or "unknown"
    return {
        "nothing_left_to_fetch": "complete",
        "no_links_discovered": "FAILED - no links found",
        "budget_exhausted": "partial - budget spent",
        "closespider_timeout": "partial - hit deadline",
        "nothing_left_in_reconstructed_frontier": "partial - rebuilt frontier",
    }.get(stopped, f"stopped - {stopped}")


def percent_done(cov: dict) -> str:
    """How much of this site is done, or "?" when that cannot honestly be answered.

    A crawl has no true denominator: nobody knows how many pages a site has until its frontier runs
    dry. So this is measured against the frontier DISCOVERED SO FAR -- pages fetched over pages
    fetched plus the unique URLs still queued -- and it is an estimate, not a fraction of the site.
    It can go DOWN, because a page just fetched may add twenty new URLs to the denominator. That is
    honest behaviour for a crawl, not a bug, and the table says so beneath it.

    Two cases are not estimates at all:
      * a report saying nothing_left_to_fetch is 100% by definition -- every URL the spider was
        willing to request was requested. (The formula agrees: every finished site measures exactly
        100%, which is what makes it trustworthy for the running ones.)
      * a site that FAILED is "?", never a number. nepal.gov.np fetched its one page and queued
        nothing, so the arithmetic would call it 100% done; its size is in fact unknown, and
        coverage.json's own schema note says no_links_discovered "says nothing about how big the
        site is". Printing 100% there would be the most misleading cell in the table.
    """
    if cov.get("outage") or cov.get("stopped_because") == "no_links_discovered":
        return "?"
    if cov.get("stopped_because") == "nothing_left_to_fetch":
        return "100%"
    followed = cov["discovery"].get("links_followed") if cov.get("discovery") else None
    if not isinstance(followed, int):
        return "?"  # null in a reconstructed report: unknown, which is never a number
    pages = cov.get("pages_fetched") or 0
    outstanding = max(0, followed - (cov.get("dropped") or {}).get("already_seen", 0) - pages)
    if pages + outstanding == 0:
        return "?"
    return f"{100 * pages / (pages + outstanding):.0f}%"


def rate_per_min(cov: dict) -> str:
    started = cov.get("started_at")
    written = cov.get("written_at") or cov.get("ended_at")
    if not (started and written):
        return "-"
    try:
        t0 = datetime.datetime.fromisoformat(started)
        t1 = datetime.datetime.fromisoformat(written)
    except ValueError:
        return "-"
    minutes = (t1 - t0).total_seconds() / 60
    if minutes <= 0:
        return "-"
    return f"{cov.get('pages_fetched', 0) / minutes:.1f}"


def problems_for(domain: str, cov: dict) -> list[tuple[str, str, str, str, list[str]]]:
    """Everything about this site that wants a human decision, as (domain, headline, means, do, eg)."""
    found = []
    failures = cov.get("failures") or {}
    for reason, count in (failures.get("by_reason") or {}).items():
        meaning, fix = diagnose(reason)
        found.append((domain, f"{count} x {reason}", meaning, fix,
                      list(failures.get("sample_urls") or [])[:4]))
    # A document link thrown away by the host policy is the quietest way to lose content: the run
    # still finishes "cleanly" and the page count still looks healthy, while every PDF went to a
    # host we never request. This is exactly how donidcr's first crawl reported success with zero
    # PDFs. coverage.json's own schema note says a host holding many of them probably belongs in
    # asset_hosts, so surface it rather than leaving it buried in the discovery block.
    rejected = (cov.get("discovery") or {}).get("rejected_by_host_policy")
    if isinstance(rejected, dict) and rejected.get("documents"):
        doc_hosts = sorted(
            (h for h in (rejected.get("by_host") or []) if h.get("documents")),
            key=lambda h: -h["documents"],
        )
        # by_host is only the TOP hosts by LINK count, so a host with few links but every one of
        # the documents is missing from it. nepalpolice.gov.np is exactly that: all 48 of its
        # discarded documents sit on 192.168.12.53, which is nowhere in its top-20 by links, so
        # reading by_host alone found no document host at all and the warning below never fired.
        # document_sample names the hosts that actually held documents, so fold it in.
        sampled = []
        for entry in rejected.get("document_sample") or []:
            host = (entry or {}).get("host")
            if host and host not in {h["host"] for h in doc_hosts} and host not in sampled:
                sampled.append(host)
        all_doc_hosts = [h["host"] for h in doc_hosts] + sampled
        unreachable = [h for h in all_doc_hosts if not is_reachable_host(h)]
        found.append((
            domain,
            f"{rejected['documents']} document link(s) discarded by the host policy",
            (
                "documents were linked on hosts this site does not crawl, so they were never "
                "fetched; the run can still finish 'cleanly' with no PDFs at all"
            ),
            (
                (
                    "Do NOT add these to asset_hosts: "
                    + ", ".join(unreachable)
                    + " cannot be reached from outside the site's own network (a private or "
                    "loopback address, or a bare hostname). A government CMS leaking an internal "
                    "host into public HTML means those files are unavailable AT SOURCE, which is a "
                    "finding to record, not a config gap to close. "
                )
                if unreachable
                else ""
            )
            + (
                "If one of these is a government document host, add it to that site's asset_hosts "
                "in crawler/sites.toml and re-crawl. asset_hosts fetches documents only and does "
                "not crawl the host's HTML, which is why it is the right key rather than "
                "allowed_hosts."
            ),
            [f"{h['host']} ({h['documents']} documents)" for h in doc_hosts[:4]]
            + [f"{h} (held documents; link count too low to be in by_host)" for h in sampled[:3]],
        ))

    stopped = cov.get("stopped_because")
    if stopped in STOP_ADVICE and stopped != "nothing_left_to_fetch":
        meaning, fix = STOP_ADVICE[stopped]
        found.append((domain, stopped, meaning, fix, []))
    if cov.get("outage"):
        found.append((
            domain, "outage", "no seed got any HTTP answer",
            (
                "The site was unreachable or blocked. This says nothing about its content and "
                "must never be read as 'no content'."
            ),
            [],
        ))
    oversize = cov.get("oversize") or {}
    if oversize.get("total"):
        found.append((
            domain, f"{oversize['total']} oversize response(s)",
            "a response exceeded download_maxsize_mb and was cancelled",
            (
                "These are a known gap in coverage, not absent content. Fetch them by hand, "
                "or raise download_maxsize_mb for that site."
            ),
            [s.get("url", "") for s in (oversize.get("sample") or [])[:4]],
        ))
    return found


def gather() -> list[dict]:
    rows = []
    for domain in site_names():
        run = newest_run(domain)
        if run is None:
            rows.append({"domain": domain, "state": "not started", "cov": None, "run": None})
            continue
        cov = load_coverage(run)
        if cov is None:
            rows.append({"domain": domain, "state": "snapshot unreadable", "cov": None, "run": run})
            continue
        size, files = dir_bytes(run)
        rows.append({"domain": domain, "cov": cov, "run": run, "state": classify(cov),
                     "bytes": size, "files": files})
    return rows


def render(rows: list[dict], deadline_seconds: int | None = None,
           log_dir: pathlib.Path | None = None, now: datetime.datetime | None = None) -> str:
    now = now or datetime.datetime.now()
    live = [r for r in rows if r["cov"] and r["cov"].get("in_progress")]
    done = [r for r in rows if r["cov"] and not r["cov"].get("in_progress")]
    pending = [r for r in rows if not r["cov"]]

    elapsed = left = None
    # Measured from the sites that are RUNNING, not from every site on disk.
    #
    # A `--only` run re-crawls part of the set, so the sites it left alone still carry started_at
    # from whenever they last ran. Taking the minimum across all of them dated the window to the
    # OLDEST crawl in data/raw: on the 2026-10-16T165125Z run, 41 minutes in, this reported
    # "elapsed 4h 20m, about 5h 39m left" because eight finished sites still held a 13:11 start.
    # Understating the remaining window by nearly four hours is exactly the kind of number someone
    # plans around, so the running set defines the clock and finished sites are only a fallback for
    # reading the file after everything has stopped.
    running = [r["cov"]["started_at"] for r in rows
               if r["cov"] and r["cov"].get("in_progress") and r["cov"].get("started_at")]
    starts = running or [
        r["cov"]["started_at"] for r in rows if r["cov"] and r["cov"].get("started_at")
    ]
    if starts:
        try:
            t0 = min(datetime.datetime.fromisoformat(s) for s in starts)
            elapsed = (datetime.datetime.now(datetime.UTC) - t0).total_seconds()
            if deadline_seconds:
                left = deadline_seconds - elapsed
        except ValueError:
            pass

    total_bytes = sum(r.get("bytes", 0) for r in rows)
    total_files = sum(r.get("files", 0) for r in rows)
    total_pages = sum((r["cov"] or {}).get("pages_fetched", 0) for r in rows)

    out = [
        "# Crawling info - live",
        "",
        f"**Written {now:%Y-%m-%d %H:%M:%S} local** by `scripts/crawl_info.py`.",
        "",
        "This file is MACHINE-GENERATED and overwritten on a timer, so a hand-edit will be gone",
        "within seconds. It is gitignored on purpose: it changes constantly and is worthless once",
        "the crawl ends. The committed record of coverage is `docs/crawl-coverage.md`.",
        "",
        "**Nothing here is a verified fact about a government service.** These are counts of files",
        "we fetched. Whether their contents are correct, current or safe to publish is decided",
        "later in the pipeline.",
        "",
        "## Run",
        "",
        (
            f"- **{len(done)} finished, {len(live)} crawling, {len(pending)} not started** "
            f"(of {len(rows)} configured sites)"
        ),
        (
            f"- **{total_pages:,} pages** fetched, **{human_mb(total_bytes)}** across "
            f"{total_files:,} files"
        ),
    ]
    if elapsed is not None:
        line = f"- elapsed **{format_duration(elapsed)}**"
        if left is not None and deadline_seconds:
            line += (f", about **{format_duration(left)}** left of the "
                     f"{format_duration(deadline_seconds)} window")
        out.append(line)
    if log_dir is not None:
        out.append(f"- logs: `{log_dir.name}`")

    out += ["", "## Progress", "",
            "| Site | Done | Pages | Size | Docs | Pages/min | State | Failures |",
            "|---|---:|---:|---:|---:|---:|---|---:|"]
    for row in sorted(rows, key=lambda r: -((r["cov"] or {}).get("pages_fetched") or 0)):
        cov = row["cov"]
        if not cov:
            out.append(f"| `{row['domain']}` | - | - | - | - | - | {row['state']} | - |")
            continue
        docs = ((cov.get("priority_classes") or {}).get("document") or {}).get("fetched", 0)
        fails = (cov.get("failures") or {}).get("total") or 0
        out.append(f"| `{row['domain']}` | {percent_done(cov)} "
                   f"| {cov.get('pages_fetched', 0):,} "
                   f"| {human_mb(row.get('bytes', 0))} | {docs:,} | {rate_per_min(cov)} "
                   f"| {row['state']} | {fails or ''} |")

    out += [
        "",
        (
            "**Done** is measured against the frontier discovered SO FAR, not against the site: "
            "nobody knows how many pages a site has until its frontier runs dry. It is an estimate "
            "and it can go DOWN, because one page just fetched may add twenty new URLs to the "
            "denominator - normal for a crawl, not a fault. `100%` is not an estimate: it is only "
            "ever printed when the site's own report says every URL it was willing to request was "
            "requested, and every finished site measures exactly 100% by the same formula, which is "
            "what makes it trustworthy for the running ones. `?` means the question cannot be "
            "answered honestly - a failed site's size is unknown, so no number is printed."
        ),
        "",
        "## Errors, and what to do about them",
        "",
    ]
    problems = [p for row in rows if row["cov"] for p in problems_for(row["domain"], row["cov"])]
    if not problems:
        out += [
            (
                "Nothing is wrong: no failures, no outages, no oversize responses, and no site "
                "has stopped for a reason that needs a decision."
            ),
            "",
        ]
    else:
        for domain, headline, meaning, fix, samples in problems:
            out += [f"### `{domain}` - {headline}", "",
                    f"**What it means:** {meaning}", "",
                    f"**What to do:** {fix}", ""]
            if samples:
                out.append("Examples:")
                out += [f"- `{s}`" for s in samples if s]
                out.append("")

    # "Nothing to answer for" means no problem of ANY kind, not merely failures.total == 0. A site
    # that fetched one page and found no links has zero failures and is still broken, so judging
    # this on the failure counter alone would list it as clean in the same file that calls it FAILED.
    clean = sorted(r["domain"] for r in rows
                   if r["cov"] and not problems_for(r["domain"], r["cov"]))
    out += ["## Nothing to answer for", "",
            ", ".join(f"`{d}`" for d in clean) or "(none)", ""]
    return "\n".join(out) + "\n"


def write_once(deadline_seconds: int | None = None) -> str:
    log_dirs = sorted(LOGS.glob("crawl-*")) if LOGS.is_dir() else []
    text = render(gather(), deadline_seconds, log_dirs[-1] if log_dirs else None)
    OUT.write_text(text, encoding="utf-8")
    return text


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Write a live crawl dashboard to crawling-info.md")
    parser.add_argument("--watch", type=int, default=0, metavar="SECONDS",
                        help="rewrite every N seconds until interrupted (0 = write once and exit)")
    parser.add_argument("--deadline", default="12h",
                        help="the window passed to run_crawls.py, used only to show time left")
    args = parser.parse_args(argv)

    try:
        deadline = parse_duration(args.deadline)
    except ValueError as exc:
        print(f"bad --deadline: {exc}", file=sys.stderr)
        return 2

    if args.watch <= 0:
        write_once(deadline)
        print(f"wrote {OUT.name}")
        return 0

    print(f"watching: rewriting {OUT.name} every {args.watch}s (Ctrl-C to stop)")
    while True:
        try:
            write_once(deadline)
        except Exception as exc:  # noqa: BLE001 - a dashboard must never die on one bad read
            print(f"skipped a tick: {type(exc).__name__}: {exc}", file=sys.stderr)
        time.sleep(args.watch)


if __name__ == "__main__":
    sys.exit(main())
