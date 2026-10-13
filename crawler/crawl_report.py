"""Per-site request budget and the honest per-run coverage report.

Why this exists (developer decision, 2026-10-13): eight Phase 1 sites declare `Crawl-delay: 10`
and publish sitemaps whose children cover news and galleries. Unbounded, that is many hours per
site. So each site gets a recorded request budget (`max_requests` in sites.toml) and sitemaps are
followed normally.

What we deliberately do NOT do: skip news/gallery URLs at crawl time. A recorded finding for
ird.gov.np says the substantive PAN/VAT material lives in PDFs and in DATED NOTICES, not in the
nine static pages, so a crawl-time "news" skip could drop the very notice that defines a fee.
Deciding what is service content is step 006's job, made on stored pages with evidence. The crawler
only decides how MANY requests it is willing to spend, and then says plainly whether it ran out.

The report is `coverage.json`, written next to `manifest.jsonl` in the raw run directory. The
manifest format and storage layout are untouched.

WHEN IT IS WRITTEN: SNAPSHOTS, THEN A FINAL REPORT
--------------------------------------------------
Written only in spider.closed(), the report is lost to a hard kill (SIGKILL, the OOM killer, a
power cut): closed() never runs. That really happened (nepalpolice.gov.np, 2026-10-13: 759
manifest rows, 190 MB, no report), and "did it finish, hit the budget, or die?" is exactly the
question the report exists to answer. So while the crawl runs the tracker also writes SNAPSHOTS
(cadence: site_config.SNAPSHOT_EVERY_*), each an atomic replace of the same file. A snapshot is
unmistakable:

    in_progress: true          and  stopped_because: "running"
    close_reason / ended_at: null

and it never makes a claim only a finished run can make: `budget_exhausted` is `true` (a refusal
already happened, and that cannot be undone) or `null` (not known yet), never `false`; `outage`
is `false` (a seed already answered) or `null`, never `true`. A clean close then replaces the
snapshot with the final report (`in_progress: false`). If the process dies instead, the last
snapshot stays: a reader sees `in_progress: true` on a directory nothing is writing to and knows
the run died, with the counters as of `written_at`. Snapshot counters can run one response ahead
of the manifest (a response is counted in the spider, stored a moment later in the pipeline).

When there is no report at all (a run from before snapshots), crawler/recover_coverage.py builds
one from the manifest and marks everything it cannot know as `null` / "unknown_process_died".

THE DISTINCTION THIS FILE EXISTS TO PROTECT
-------------------------------------------
    `stopped_because` == "budget_exhausted"      We REFUSED at least one request we would
                                                 otherwise have made. Coverage is PARTIAL.
    `stopped_because` == "nothing_left_to_fetch" Every URL the spider was willing to request
                                                 was requested. The frontier ran dry.
    `stopped_because` == "outage"                No seed got any HTTP answer. The site was down,
                                                 blocked, or failing TLS. This says NOTHING
                                                 about its content; never read it as "empty".
    `stopped_because` == "interrupted"           The run ended for another reason (Ctrl-C ...);
                                                 `close_reason` says which. Coverage is PARTIAL.
    `stopped_because` == "no_links_discovered"   A seed answered, but discovery found NOT ONE
                                                 followable link on any page. The frontier was not
                                                 exhausted: we never found one. Coverage is
                                                 UNKNOWN, probably tiny. See `discovery`.
    `stopped_because` == "running"               A SNAPSHOT: the crawl was still going when this
                                                 was written. Not a result. Only ever seen with
                                                 `in_progress: true`.
    `stopped_because` == "nothing_left_in_reconstructed_frontier"
                                                 A run resumed after a HARD KILL from a frontier
                                                 reassembled from the stored pages (crawler/
                                                 frontier.py) ran that frontier dry. Weaker than
                                                 "nothing_left_to_fetch": the dead queue is gone.
    `stopped_because` == "unknown_process_died"  RECONSTRUCTED from the manifest after the process
                                                 was killed. Coverage is PARTIAL by an unknown
                                                 amount; see `reconstruction.unknown_fields`.

The first four keep the meaning they were written with. "no_links_discovered" was added later
(first real multi-site crawl, 2026-10-13) and IS produced by a live spider's final write, as is
"nothing_left_in_reconstructed_frontier" (added with crawler/frontier.py);
"running" and "unknown_process_died" were added later too and are never produced by closed().

WHY "no_links_discovered" IS NOT "nothing_left_to_fetch"
--------------------------------------------------------
nepal.gov.np answered its homepage (a Next.js shell that loads its content with client-side API
calls), discovery found 0 links in it, and the crawl "finished" with one page. Every counter in the
report was literally true and the impression, "covered", was false. "nothing_left_to_fetch" says the
frontier ran dry; here there never was a frontier. The trigger is the plain fact: the seed(s)
answered, the run closed normally, nothing was refused, and `discovery.links_followed` is 0, i.e.
not one link survived the host policy on any page. A page count would need a threshold nobody has
measured, so there is none. `discovery` is the evidence behind the verdict, so it can be audited
instead of trusted: a page whose payload decoded to thousands of characters but produced no links
is a different diagnosis from a page with no payload at all.

`budget_exhausted` is true only when a request was actually refused. Spending exactly the budget
and having nothing left is NOT exhaustion. That is why the counter that matters is
`requests.refused_by_budget`, not `requests.counted_against_budget == max_requests`.

"nothing_left_to_fetch" is still bounded by the depth limit, by failures and by the size cap: URLs
dropped by depth (`dropped.by_depth`), requests that failed (`failures`) and responses refused for
size (`oversize`) are reported beside it and are not "fetched". It means "the budget did not cut this run short", not "the site is fully archived".

Schema (schema_version 1; keys are sorted, so two reports diff cleanly)
-----------------------------------------------------------------------
    schema_version        int
    domain, host          str
    started_at, ended_at  ISO-8601 UTC. started_at is null if the spider never started.
    close_reason          Scrapy's finish reason ("finished", "shutdown", ...); null if unknown
    stopped_because       one of the values above
    in_progress           bool: true only in a snapshot written by a still-running crawl
    reconstructed         bool: true only in a report rebuilt by recover_coverage.py
    written_at            ISO-8601 UTC: when this file was written (snapshot freshness)
    outage                bool: no seed got any HTTP answer (null = not known)
    seed_answered         bool: at least one seed got an HTTP answer, any status (null = not known)
    budget_exhausted      bool: see above (null = not known: a snapshot with nothing refused yet,
                              or a reconstruction; null is NOT false)
    max_requests          the budget
    requests              counted_against_budget: page requests sent. A retry or a redirect hop
                              is a real request and is counted, but is never refused mid-flight,
                              so this can exceed max_requests by a few.
                          robots_txt: robots.txt fetches (not counted against the budget)
                          refused_by_budget: requests the spider had queued and we refused
    refused_sample        first few refused URLs (evidence, not a full list)
    oversize              total: responses refused for exceeding the size cap (DOWNLOAD_MAXSIZE).
                              They are NOT stored, so NOT in the manifest: a known gap in
                              coverage, never "no content".
                          limit_bytes: the cap in force for this run
                          sample: first few {url, bytes, bytes_are}. `bytes_are` says what the
                              number means, because it is not always the file's size:
                              "declared_content_length" (the server announced it: the real size),
                              "received_before_abort" / "decompressed_before_abort" (we stopped
                              at about the cap: the file is AT LEAST this big).
                          If one of these might matter (a fee schedule, a citizen charter), a
                          human fetches it by hand. Added after schema_version 1 was first
                          written; purely additive.
    resume                null for a fresh run. Otherwise this file covers ONE process of a resumed
                              run (crawler/jobdir.py): its segment number, the earlier reports
                              (kept as coverage.segment-N.json) and the baselines carried over.
                              Every other counter is THIS process only; the whole run's page
                              count is the manifest's row count.
                          kind: "graceful" (a saved queue was continued) or
                              "reconstructed_frontier" (the earlier process was hard-killed and
                              this one was seeded with a frontier rebuilt from the stored pages,
                              crawler/frontier.py). frontier_reconstructed is the same fact as a
                              bool. A reconstructed resume also carries `frontier` (how it was
                              assembled) and `frontier_note` (what it cannot know).
    pages_fetched         responses stored in the manifest, any HTTP status
    responses_by_status   {"200": n, "404": n, ...}
    soft_200              responses that are HTTP 200 but the wrong kind of file
    seeds                 total, answered, statuses
    failures              total, by_reason, sample_urls. Budget refusals are NOT failures.
    dropped               by_depth, offsite, already_seen (null = Scrapy stats unavailable, or
                          the process died and they went with it; null is NOT 0)
    discovery             what link discovery found, as the evidence for "no_links_discovered".
                          Counted as discovery returns them: the same URL found by two sources, or
                          on two pages, counts each time, so these are "finds", not unique URLs.
                          documents_scanned: pages (and sitemaps) discovery ran on. A seed that
                              answered 503, or with a PDF, is never scanned, so 0 here beside an
                              answered seed means "no page was HTML 200", not "a page had no links".
                          links_found: total, and by_source (payload, anchor, iframe, document,
                              sitemap): everything discovery returned, before the host policy.
                          links_followed: the finds that passed the host policy and were queued
                              (the rest were offsite, an unlisted subdomain, or a non-document on
                              an asset host). The verdict is made on this number.
                          payload: pages_with_payload, chunks, decoded_chars: how much Next.js
                              flight payload the pages carried. Payload present with
                              links_found.by_source.payload 0 means the payload was there and held
                              no menu data our parser reads.
                          rejected_by_host_policy: the finds the host policy THREW AWAY, so
                              links_found.total - links_followed is explained and attributed
                              instead of silent. (Nothing else shows it: the spider filters hosts
                              before yielding a request, so Scrapy's own offsite counter,
                              dropped.offsite, reads 0.)
                              total: rejected finds. documents: those whose path ends in a
                              document extension. by_host: the busiest rejected hosts, a LIST
                              (busiest first, since keys are sorted on write), each
                              {host, links, documents}; hosts_total is how many distinct hosts
                              were rejected, so a list cut at REJECTED_HOSTS_REPORTED is visible.
                              sample / document_sample: first few {url, source, host} of each.
                              A site whose PDFs live on a host missing from asset_hosts shows up
                              as documents > 0 with that host on top (donidcr.gov.np and
                              dotm.gov.np: giwmscdnone.gov.np, 2026-10-13). null in a
                              reconstruction, never 0.
                          This process only, like the counters above. null throughout in a
                          reconstruction (the dead process's counters are gone). Added after
                          schema_version 1 was first written; purely additive.
    priority_classes     per class (text, document, image, other): requests (admitted, so they
                          sum to requests.counted_against_budget), fetched (responses stored,
                          sum to pages_fetched) and refused (refused_by_budget). It shows what
                          the budget bought. Classes come from the URL (crawler/priority.py), so
                          they are an ordering label, not a verified file type. Added after
                          schema_version 1 was first written; purely additive.
    config                the effective crawl config, so a report is read against what was asked
    schema_notes          the distinctions above, repeated inside the file itself

There is no spider version number to record; the effective `config` is the provenance we have.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

from scrapy.exceptions import DownloadCancelledError, IgnoreRequest

from crawler.discovery import looks_like_document
from crawler.priority import PRIORITY_CLASSES, priority_class
from crawler.site_config import SNAPSHOT_EVERY_RESPONSES, SNAPSHOT_EVERY_SECONDS

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 1
COVERAGE_FILENAME = "coverage.json"
# Every source a link can be discovered by: discovery.DiscoveredLink.source, plus the spider's
# own "sitemap". Listed so a report always has all keys (a 0 beside "payload" is evidence).
LINK_SOURCES = ("payload", "anchor", "iframe", "document", "sitemap")
SAMPLE_LIMIT = 10  # evidence lists are capped so a 50,000-URL queue cannot bloat the report
# Rejected hosts: the report lists this many (busiest first); the tracker remembers at most
# MAX_TRACKED_HOSTS distinct ones, after which new hosts are pooled under OTHER_HOSTS, so a page
# full of unique hostnames cannot grow memory without bound. Both CHOSEN, NOT MEASURED: a real
# site links a few dozen outside hosts, not thousands.
REJECTED_HOSTS_REPORTED = 20
MAX_TRACKED_HOSTS = 1000
OTHER_HOSTS = "(other hosts)"
NO_HOST = "(no host)"

SCHEMA_NOTES = {
    "budget_exhausted": (
        "true only if a request was refused because the budget was spent; coverage is partial. "
        "Spending exactly the budget with nothing left to fetch is false."
    ),
    "nothing_left_to_fetch": (
        "every URL the spider was willing to request was requested. Still bounded by "
        "dropped.by_depth and by failures; it is not a claim that the site is fully archived."
    ),
    "no_links_discovered": (
        "a seed answered but discovery found no followable link on any page, so the crawl never "
        "had a frontier. It is not 'nothing left to fetch' and says nothing about how big the "
        "site is: the site needs its own discovery work. See discovery for the evidence."
    ),
    "discovery": (
        "links found per source and links queued, plus how much Next.js payload the pages "
        "carried. Counts are finds (not unique URLs) for THIS process only; null in a "
        "reconstruction, never 0."
    ),
    "rejected_by_host_policy": (
        "links discovery found that the host policy discarded before any request was made, by "
        "host, with the document links counted separately. total always equals "
        "discovery.links_found.total - discovery.links_followed for this process. Documents here "
        "are files this crawl never fetched: a host holding many of them probably belongs in "
        "asset_hosts. null in a reconstruction, never 0."
    ),
    "outage": (
        "no seed got any HTTP answer: the site was unreachable or blocked. It says nothing "
        "about the site's content and must never be read as 'no content'."
    ),
    "running": (
        "a snapshot: the crawl was still going when this was written (in_progress is true). It "
        "is not a result. If nothing is writing to this directory any more, the process died; "
        "the counters are as of written_at."
    ),
    "oversize": (
        "responses refused because they exceeded the size cap. They are not in the manifest, so "
        "they are a known gap in coverage, not absent content. Each sample entry says whether "
        "its byte count is the file's real size or only how far we read before stopping."
    ),
    "resume": (
        "null for a fresh run. A resumed run has one report per process: this file covers the "
        "last one only and earlier ones are coverage.segment-N.json. The manifest is the whole run. "
        "resume.kind is 'graceful' (a saved queue was continued) or 'reconstructed_frontier' "
        "(the process was killed and the frontier was rebuilt from the stored pages)."
    ),
    "nothing_left_in_reconstructed_frontier": (
        "the run was resumed after a hard kill from a frontier REASSEMBLED from the stored pages "
        "(resume.kind is reconstructed_frontier), and that frontier ran dry. It is not "
        "nothing_left_to_fetch: the dead process's queue is gone, so anything it knew that no "
        "stored page links to is unknown. See resume.frontier_note."
    ),
    "unknown_process_died": (
        "rebuilt from manifest.jsonl after the process was killed (reconstructed is true). Every "
        "field the manifest cannot tell us is null, which means unknown. null is never 0 and "
        "never false: reconstruction.unknown_fields lists them."
    ),
}


class BudgetRefused(IgnoreRequest):
    """A queued request was refused because the site's budget is spent.

    A subclass of IgnoreRequest so Scrapy treats it as 'skip quietly' rather than as a crash, and
    so the spider's errback can tell it apart from a real failure.
    """


# How Scrapy 2.19.0 reports a response over DOWNLOAD_MAXSIZE. There is no dedicated exception
# class, only a message, so we parse it. The wording is copied from
# scrapy/utils/_download_handlers.py (get_maxsize_msg) and scrapy/downloadermiddlewares/
# httpcompression.py; tests/test_crawler_resume.py builds the message with Scrapy's OWN function,
# so if a Scrapy upgrade rewords it the test goes red instead of oversize files quietly turning
# into anonymous "DownloadCancelledError" failures.
_SIZE_MSG = re.compile(
    r"^(Expected to receive|Received) (\d+) bytes which is larger than download max size"
)
_DECOMPRESSED_MSG = re.compile(r"(\d+) B decompressed so far\) exceeded DOWNLOAD_MAXSIZE")


def oversize_from_exception(exc: BaseException) -> tuple[int, str] | None:
    """(bytes, bytes_are) if `exc` is Scrapy refusing a response for its size, else None.

    None means "some other failure": the caller must keep treating that as a failure, so a
    cancelled download we do not recognise is never mislabelled as a size refusal.
    """
    message = str(exc)
    if isinstance(exc, DownloadCancelledError):
        found = _SIZE_MSG.match(message)
        if found:
            # "Expected" = the server's Content-Length header (the real size). "Received" = we
            # were streaming a body with no usable length and stopped just past the cap.
            if found[1].startswith("Expected"):
                return int(found[2]), "declared_content_length"
            return int(found[2]), "received_before_abort"
    elif isinstance(exc, IgnoreRequest):
        # A compressed body that inflates past the cap (HttpCompressionMiddleware).
        found = _DECOMPRESSED_MSG.search(message)
        if found:
            return int(found[1]), "decompressed_before_abort"
    return None


def _iso(moment: datetime | None) -> str | None:
    return moment.astimezone(UTC).isoformat() if moment else None


@dataclass
class CoverageTracker:
    """Counts what the spider did. Pure Python: no Scrapy objects, so tests need no crawl."""

    domain: str
    host: str
    max_requests: int
    config: dict
    seeds_total: int = 0
    run_dir: Path | None = None  # set by the storage pipeline once it has made the run directory
    started_at: datetime | None = None

    requests_counted: int = 0
    robots_requests: int = 0
    refused_by_budget: int = 0
    refused_sample: list[str] = field(default_factory=list)
    # Responses refused for exceeding the size cap: counted, with a bounded sample of what they
    # were, so the gap is visible instead of silent. `download_maxsize_bytes` is only for the report.
    download_maxsize_bytes: int | None = None
    oversize_total: int = 0
    oversize_sample: list[dict] = field(default_factory=list)
    # Set only on a resumed run (crawler/jobdir.py). `budget_carried_over` is requests an earlier
    # process of this same run already spent, so a resume cannot quietly hand out a second budget.
    budget_carried_over: int = 0
    resume: dict | None = None
    pages_fetched: int = 0
    soft_200: int = 0
    seeds_answered: int = 0
    seed_statuses: Counter = field(default_factory=Counter)
    responses_by_status: Counter = field(default_factory=Counter)
    failures_by_reason: Counter = field(default_factory=Counter)
    failure_sample: list[str] = field(default_factory=list)
    # What discovery found (see the module docstring, "discovery"). `links_followed` is what the
    # "no_links_discovered" verdict is made on.
    documents_scanned: int = 0
    links_found: Counter = field(default_factory=Counter)
    links_followed: int = 0
    payload_pages: int = 0
    payload_chunks: int = 0
    payload_chars: int = 0
    # What the host policy rejected, by the host it rejected. Always equals links_found.total -
    # links_followed, because the spider derives both from the same loop.
    rejected_total: int = 0
    rejected_documents: int = 0
    rejected_by_host: Counter = field(default_factory=Counter)
    rejected_documents_by_host: Counter = field(default_factory=Counter)
    rejected_sample: list[dict] = field(default_factory=list)
    rejected_document_sample: list[dict] = field(default_factory=list)
    # Per priority class (crawler/priority.py): what the budget was spent on, and what it refused.
    class_requests: Counter = field(default_factory=Counter)
    class_fetched: Counter = field(default_factory=Counter)
    class_refused: Counter = field(default_factory=Counter)

    # Snapshots (see the module docstring). `stats` is Scrapy's stats collector, set by the spider
    # once it has a crawler; without it a snapshot reports `dropped` as null, like a final one.
    snapshot_every_responses: int = SNAPSHOT_EVERY_RESPONSES
    snapshot_every_seconds: float = SNAPSHOT_EVERY_SECONDS
    stats: object | None = None
    clock: Callable[[], float] = time.monotonic  # injectable so tests need not sleep
    snapshots_written: int = field(default=0, init=False)
    _events_since_snapshot: int = field(default=0, init=False, repr=False)
    _last_snapshot_clock: float | None = field(default=None, init=False, repr=False)

    def begin(self, seeds_total: int, now: datetime | None = None) -> None:
        self.seeds_total = seeds_total
        self.started_at = now or datetime.now(UTC)

    # --- the budget ------------------------------------------------------------------

    def admit(self, url: str, meta: dict) -> bool:
        """Decide whether a request may go out, and count it if so.

        Called from the downloader middleware, which is the one place where a request has already
        survived Scrapy's duplicate filter, depth limit and offsite filter. So a refusal here means
        exactly "a request we would really have made", which is what `budget_exhausted` claims.
        (Refusing in the spider instead would also count links the dupefilter was about to drop,
        and call a finished crawl "exhausted".)
        """
        if urlparse(url).path == "/robots.txt":
            # Scrapy's robots check must always work, or the whole crawl fails closed.
            self.robots_requests += 1
            return True
        # A retry or a redirect hop continues a request already admitted ("let in-flight ones
        # finish"). Refusing the second half of a page we are in the middle of fetching would
        # leave a half-recorded page.
        continuation = "retry_times" in meta or "redirect_urls" in meta
        spent = self.budget_carried_over + self.requests_counted
        if spent >= self.max_requests and not continuation:
            self.refused_by_budget += 1
            self.class_refused[priority_class(url)] += 1
            if len(self.refused_sample) < SAMPLE_LIMIT:
                self.refused_sample.append(url)
            if self.refused_by_budget == 1:
                logger.warning(
                    "BUDGET REACHED for %s: %d requests sent (max_requests=%d). No new request "
                    "will be made; the one in flight finishes and the rest of the queue is "
                    "refused. This site's coverage is PARTIAL.",
                    self.domain,
                    self.requests_counted,
                    self.max_requests,
                )
            return False
        self.requests_counted += 1
        # A retry or redirect hop is counted by its own URL, so the classes still sum to
        # requests_counted exactly.
        self.class_requests[priority_class(url)] += 1
        return True

    # --- what happened ---------------------------------------------------------------

    def record_response(
        self, status: int, discovered_via: str, soft_200: bool, url: str | None = None
    ) -> None:
        self.pages_fetched += 1
        # `url` is the URL as requested (before any redirect), the one admit() classified.
        if url is not None:
            self.class_fetched[priority_class(url)] += 1
        self.responses_by_status[str(status)] += 1
        self.soft_200 += int(soft_200)
        if discovered_via == "seed":
            self.seeds_answered += 1
            self.seed_statuses[str(status)] += 1
        self.maybe_snapshot()

    def record_discovery(
        self,
        sources: Iterable[str],
        followed: int,
        payload_chunks: Sequence[str] = (),
        rejected: Iterable[tuple[str, str]] = (),
    ) -> None:
        """One page (or sitemap) was searched for links.

        `sources` has one entry per link discovery returned, `followed` is how many of those
        passed the host policy, `payload_chunks` the page's decoded Next.js payload (empty if it
        has none), `rejected` the (absolute url, source) of each find the host policy threw away.
        Recorded even when the answer is zero: a page that yielded nothing is the evidence
        "no_links_discovered" rests on.
        """
        self.documents_scanned += 1
        self.links_found.update(sources)
        self.links_followed += followed
        for url, source in rejected:
            self.record_rejected(url, source)
        if payload_chunks:
            self.payload_pages += 1
            self.payload_chunks += len(payload_chunks)
            self.payload_chars += sum(len(chunk) for chunk in payload_chunks)

    def record_rejected(self, url: str, source: str) -> None:
        """The host policy refused to queue this link. Counted per host, never silently dropped.

        Why here and not in Scrapy's offsite middleware: the spider filters hosts BEFORE yielding
        a request, so Scrapy never sees these links and `dropped.offsite` reads 0. This is the only
        place the discard can be counted.
        """
        host = urlparse(url).hostname or NO_HOST
        if host not in self.rejected_by_host and len(self.rejected_by_host) >= MAX_TRACKED_HOSTS:
            host = OTHER_HOSTS
        self.rejected_total += 1
        self.rejected_by_host[host] += 1
        entry = {"url": url, "source": source, "host": host}
        if len(self.rejected_sample) < SAMPLE_LIMIT:
            self.rejected_sample.append(entry)
        # "Document" = the same URL test the policy itself applies to asset hosts, so the number
        # means "links to files we would have fetched had the host been allowed". Plain anchors
        # are skipped here because discovery reports every PDF anchor a SECOND time as a
        # "document" find; counting both would double every PDF. (Same reason the brief's 302 is
        # links_found.document.) Anchors still count in `total` and `by_host[].links`.
        if source != "anchor" and looks_like_document(url):
            self.rejected_documents += 1
            self.rejected_documents_by_host[host] += 1
            if len(self.rejected_document_sample) < SAMPLE_LIMIT:
                self.rejected_document_sample.append(entry)

    def top_rejected_hosts(self, limit: int, by_documents: bool = False) -> list[dict]:
        """Busiest rejected hosts first: [{host, links, documents}]. Ties break on the host name
        so two reports of the same crawl are identical."""
        counter = self.rejected_documents_by_host if by_documents else self.rejected_by_host
        ranked = sorted(counter.items(), key=lambda item: (-item[1], item[0]))[:limit]
        return [
            {
                "host": host,
                "links": self.rejected_by_host[host],
                "documents": self.rejected_documents_by_host[host],
            }
            for host, _count in ranked
        ]

    def record_oversize(self, url: str, size: int, bytes_are: str) -> None:
        """A response was refused for its size. Not a failure and not a budget refusal: a third
        kind of gap, reported on its own so nobody reads it as 'the site had nothing there'."""
        self.oversize_total += 1
        if len(self.oversize_sample) < SAMPLE_LIMIT:
            self.oversize_sample.append({"url": url, "bytes": size, "bytes_are": bytes_are})
        logger.error(
            "OVERSIZE for %s: %s was NOT stored (%d bytes, %s; cap %s). This is a gap in "
            "coverage; fetch it by hand if it might matter.",
            self.domain,
            url,
            size,
            bytes_are,
            self.download_maxsize_bytes,
        )
        self.maybe_snapshot()

    def record_failure(self, reason: str, url: str) -> None:
        self.failures_by_reason[reason] += 1
        if len(self.failure_sample) < SAMPLE_LIMIT:
            self.failure_sample.append(url)
        # A site that only fails still has to leave a trace of that if the process is killed.
        self.maybe_snapshot()

    # --- snapshots -------------------------------------------------------------------

    def maybe_snapshot(self) -> bool:
        """Write a snapshot if one is due. Called after every response and failure.

        Due = the first event of the run (so even a crawl killed after one page leaves a file),
        or N events, or T seconds since the last one. Checking the clock is a single subtraction,
        so doing it on every event costs nothing; the file write (a few KB) happens only when due.
        The time rule matters on the Crawl-delay: 10 sites, where 25 responses take over four
        minutes.
        """
        self._events_since_snapshot += 1
        now = self.clock()
        due = (
            self._last_snapshot_clock is None
            or self._events_since_snapshot >= self.snapshot_every_responses
            or now - self._last_snapshot_clock >= self.snapshot_every_seconds
        )
        if not due:
            return False
        # Reset first: if the write fails we try again at the next cadence, not on every event.
        self._events_since_snapshot = 0
        self._last_snapshot_clock = now
        try:
            written = self.write(close_reason=None, stats=self.stats, in_progress=True)
        except OSError:
            # A snapshot is a safety net. Failing to write one must never crash the crawl.
            logger.warning("Could not write a coverage snapshot for %s", self.domain, exc_info=True)
            return False
        if written:
            self.snapshots_written += 1
        return written is not None

    # --- the report ------------------------------------------------------------------

    def stopped_because(self, close_reason: str) -> str:
        # Order matters: an outage explains everything else, and an interruption means we cannot
        # claim the frontier ran dry even if the budget never bit.
        if not self.seeds_answered:
            return "outage"
        if close_reason != "finished":
            return "interrupted"
        if self.refused_by_budget:
            return "budget_exhausted"
        if self.frontier_was_reconstructed():
            # The queue ran dry, but it was a queue we reassembled after a kill, so "nothing left
            # to fetch" would claim more than we know. A value of its own says what is true.
            return "nothing_left_in_reconstructed_frontier"
        if self.found_no_frontier():
            return "no_links_discovered"
        return "nothing_left_to_fetch"

    def frontier_was_reconstructed(self) -> bool:
        """True for a resume that started from a frontier rebuilt after a hard kill (see
        crawler/frontier.py), as opposed to a graceful resume that continued a saved queue."""
        return bool(self.resume and self.resume.get("frontier_reconstructed"))

    def found_no_frontier(self) -> bool:
        """True if a seed answered and not one followable link was ever found.

        Only claimed for a fresh run: on a resumed one this process's counters cover only the tail
        of the crawl, and "this tail found no new links" is the normal way a resume ends. The
        earlier segments (coverage.segment-N.json) hold the rest of the story.
        """
        return self.resume is None and self.links_followed == 0

    def build_report(
        self,
        close_reason: str | None,
        stats=None,
        now: datetime | None = None,
        in_progress: bool = False,
    ) -> dict:
        """The report. `in_progress=True` builds a snapshot (close_reason is then None).

        A snapshot may only state what is already permanently true. A refusal that happened stays
        happened, so `budget_exhausted: true` is safe; "nothing refused yet" is not a verdict, so
        it is null. Likewise an answered seed stays answered, but "no seed yet" may just be early.
        """

        def stat(name: str) -> int | None:
            # None, not 0, when Scrapy's stats are unavailable: "unknown" must not read as "none".
            return int(stats.get_value(name, 0)) if stats is not None else None

        moment = now or datetime.now(UTC)
        if in_progress:
            stopped = "running"
            ended_at = None
            outage = False if self.seeds_answered else None
            seed_answered = True if self.seeds_answered else None
            budget_exhausted = True if self.refused_by_budget else None
        else:
            stopped = self.stopped_because(close_reason)
            ended_at = _iso(moment)
            outage = not self.seeds_answered
            seed_answered = bool(self.seeds_answered)
            budget_exhausted = self.refused_by_budget > 0

        return {
            "schema_version": SCHEMA_VERSION,
            "domain": self.domain,
            "host": self.host,
            "started_at": _iso(self.started_at),
            "ended_at": ended_at,
            "written_at": _iso(moment),
            "close_reason": None if in_progress else close_reason,
            "stopped_because": stopped,
            "in_progress": in_progress,
            "reconstructed": False,
            "outage": outage,
            "seed_answered": seed_answered,
            "budget_exhausted": budget_exhausted,
            "max_requests": self.max_requests,
            "requests": {
                "counted_against_budget": self.requests_counted,
                "robots_txt": self.robots_requests,
                "refused_by_budget": self.refused_by_budget,
            },
            "refused_sample": list(self.refused_sample),
            "oversize": {
                "total": self.oversize_total,
                "limit_bytes": self.download_maxsize_bytes,
                "sample": list(self.oversize_sample),
            },
            "resume": self.resume,
            "pages_fetched": self.pages_fetched,
            "responses_by_status": dict(self.responses_by_status),
            "soft_200": self.soft_200,
            "seeds": {
                "total": self.seeds_total,
                "answered": self.seeds_answered,
                "statuses": dict(self.seed_statuses),
            },
            "failures": {
                "total": sum(self.failures_by_reason.values()),
                "by_reason": dict(self.failures_by_reason),
                "sample_urls": list(self.failure_sample),
            },
            "discovery": {
                "documents_scanned": self.documents_scanned,
                "links_found": {
                    "total": sum(self.links_found.values()),
                    "by_source": {name: self.links_found[name] for name in LINK_SOURCES},
                },
                "links_followed": self.links_followed,
                "rejected_by_host_policy": {
                    "total": self.rejected_total,
                    "documents": self.rejected_documents,
                    "by_host": self.top_rejected_hosts(REJECTED_HOSTS_REPORTED),
                    "hosts_total": len(self.rejected_by_host),
                    "sample": list(self.rejected_sample),
                    "document_sample": list(self.rejected_document_sample),
                },
                "payload": {
                    "pages_with_payload": self.payload_pages,
                    "chunks": self.payload_chunks,
                    "decoded_chars": self.payload_chars,
                },
            },
            "dropped": {
                "by_depth": stat("depth/request_ignored_count"),
                "offsite": stat("offsite/filtered"),
                "already_seen": stat("dupefilter/filtered"),
            },
            "priority_classes": {
                name: {
                    "requests": self.class_requests[name],
                    "fetched": self.class_fetched[name],
                    "refused": self.class_refused[name],
                }
                for name in PRIORITY_CLASSES
            },
            "config": self.config,
            "schema_notes": SCHEMA_NOTES,
        }

    def write(
        self,
        close_reason: str | None,
        stats=None,
        now: datetime | None = None,
        in_progress: bool = False,
    ) -> Path | None:
        """Write coverage.json beside the manifest. None if there is no run directory."""
        if self.run_dir is None:
            return None
        report = self.build_report(close_reason, stats, now, in_progress)
        return write_report(self.run_dir, report)


def write_report(run_dir: Path, report: dict) -> Path:
    """Atomically write `report` as run_dir/coverage.json (spider and recovery tool share it)."""
    # sort_keys makes the key order deterministic; ensure_ascii=False keeps URLs readable.
    text = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    target = run_dir / COVERAGE_FILENAME
    # Temp name then rename, as the pipeline does: a kill mid-write leaves a stray .part file,
    # never a truncated coverage.json. os.replace is atomic on Windows and POSIX, so a reader
    # sees the old complete file or the new complete file, nothing between.
    part = target.with_name(target.name + ".part")
    part.write_text(text, encoding="utf-8", newline="\n")
    os.replace(part, target)
    return target
