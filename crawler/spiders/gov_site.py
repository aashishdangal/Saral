"""One spider for every government site, driven by crawler/sites.toml.

    scrapy crawl gov_site -a domain=nepalpassport.gov.np

Why one parameterised spider instead of one module per site: the per-site differences are data
(which host, which document host, how slow), not behaviour. The first spider was 165 lines and
fourteen more sites were due; fourteen near-copies would drift apart, and a bug fixed in one
(a soft-200 guard, a TLS rule) would silently survive in the rest.

This spider does exactly what the original passports spider did, plus two things that only
switch on when the site's config asks for them: a sitemap seed, and an extra CA bundle.
"""

from __future__ import annotations

import hashlib
import os
import tempfile
from dataclasses import asdict
from datetime import UTC, datetime
from itertools import islice
from pathlib import Path
from typing import ClassVar
from urllib.parse import urldefrag, urlparse

import certifi
import scrapy
from scrapy.exceptions import IgnoreRequest
from scrapy.http import HtmlResponse
from scrapy.utils.sitemap import Sitemap

from crawler.crawl_report import BudgetRefused, CoverageTracker, oversize_from_exception
from crawler.discovery import (
    anchor_links,
    canonical_host,
    document_links,
    looks_like_document,
    payload_chunks,
    payload_links,
    rewrite_dead_mirror,
    strip_userinfo,
    upgrade_scheme,
)
from crawler.items import RawResponse
from crawler.jobdir import (
    FINISHED,
    INTERRUPTED,
    JobDirError,
    begin_resumed_report,
    check_reconstructable,
    mark_status,
    reconstruct_job,
    resume_job,
    start_new_job,
    state_root,
)
from crawler.pipelines import is_soft_200, raw_root
from crawler.priority import DISCOVERY_PRIORITY, request_priority
from crawler.site_config import (
    BYTES_PER_MB,
    REJECTED_DOCUMENTS_ALERT,
    CrawlConfig,
    CrawlConfigError,
    known_domains,
    load_crawl_config,
)

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
# The sitemap protocol allows at most 50,000 URLs per file. A server returning more is broken
# or hostile, and an unbounded loop over its answer is not our problem to solve.
MAX_SITEMAP_URLS = 50_000


def language_for(url: str) -> str:
    # The path is the site's own language marker (English lives under /en, Nepali at bare
    # paths). Guessing from the body would misfire on pages that mix scripts, e.g. an English
    # form name inside a Nepali page. Match the whole segment so "/english-form" stays Nepali.
    # Only measured on nepalpassport.gov.np; for other sites this is a stored guess that
    # processing/ overrides once it has the extracted text (steps 007/008).
    path = urlparse(url).path
    return "en" if path == "/en" or path.startswith("/en/") else "ne"


def _menu_locale(page_url: str, link_url: str) -> str:
    # The locale of the menu that advertised a link: the page it was found on, unless the
    # link's own path says /ne or /en. Not a claim about the target's body language.
    path = urlparse(link_url).path
    if path == "/ne" or path.startswith("/ne/"):
        return "ne"
    if path == "/en" or path.startswith("/en/"):
        return "en"
    return language_for(page_url)


def _header(message, name: str) -> str | None:
    value = message.headers.get(name)
    return value.decode("latin-1") if value else None


def sitemap_locations(body: bytes) -> tuple[str | None, list[str]]:
    """(kind, urls) for a real sitemap; (None, []) for anything else.

    kind is "urlset" (pages) or "sitemapindex" (more sitemaps). The body is judged by what it
    IS, not by the HTTP status or URL: nepalpassport.gov.np answers /sitemap.xml with HTTP 200
    and its homepage HTML, which parses to an <html> root and is rejected here.
    """
    try:
        # Scrapy's own parser: lxml with entity resolution off, so a hostile "billion laughs"
        # file cannot blow up memory the way a naive xml.etree parse could.
        sitemap = Sitemap(body)
        if sitemap.type not in ("urlset", "sitemapindex"):
            return None, []
        urls = [entry["loc"] for entry in islice(sitemap, MAX_SITEMAP_URLS) if entry.get("loc")]
    except Exception:  # noqa: BLE001 - never let a hostile or broken file crash the crawl
        # Garbage in any shape (empty body, broken XML) simply means "not a sitemap".
        return None, []
    return sitemap.type, urls


def apply_site_settings(settings, config: CrawlConfig) -> None:
    """Copy the per-site knobs into Scrapy settings.

    Spider-priority beats settings.py but not an explicit `-s` on the command line. Scrapy reads
    `custom_settings` from the CLASS before `-a domain=` is known, which is why a generic spider
    cannot use it and does this from from_crawler instead (settings are still unfrozen there).
    """
    settings.setdict(
        {
            "DOWNLOAD_DELAY": config.download_delay,
            "DEPTH_LIMIT": config.depth_limit,
            # Read by Scrapy's HTTP handler (wire size) and by HttpCompressionMiddleware
            # (decompressed size) when the engine builds the downloader, i.e. after this runs.
            "DOWNLOAD_MAXSIZE": config.download_maxsize_mb * BYTES_PER_MB,
            "DOWNLOAD_WARNSIZE": config.download_warnsize_mb * BYTES_PER_MB,
        },
        priority="spider",
    )


def build_ca_bundle(extra_relative: str, domain: str, repo_root: Path = REPO_ROOT) -> Path:
    """certifi's roots + the site's missing intermediate(s), written to one PEM file.

    OpenSSL accepts a single bundle file, so the extra certificates are appended to certifi's
    rather than supplied alongside. The intermediate does not become a trust anchor on its own:
    OpenSSL still requires the chain to end at a root, and only certifi's roots are roots. All
    this does is let it complete a chain the server left incomplete. Verification stays on.
    """
    extra = (repo_root / extra_relative).resolve()
    if not extra.is_relative_to(repo_root.resolve()):
        raise CrawlConfigError(f"{domain}: extra_ca_bundle {extra_relative!r} leaves the repo")
    if not extra.is_file():
        raise CrawlConfigError(
            f"{domain}: the intermediate certificate {extra_relative!r} does not exist, so this "
            "site cannot be crawled yet. Its server omits the intermediate; save the CA's "
            "published intermediate there as PEM. TLS verification is not skipped to work "
            "around this."
        )
    pem = extra.read_text(encoding="utf-8")
    if "-----BEGIN CERTIFICATE-----" not in pem:
        raise CrawlConfigError(f"{domain}: {extra_relative!r} contains no PEM certificate")
    # A bundle is public by nature. A private key in this file is an accident we refuse to copy
    # into a temp file and point OpenSSL at.
    if "PRIVATE KEY" in pem:
        raise CrawlConfigError(f"{domain}: {extra_relative!r} contains a private key; refusing")
    roots = Path(certifi.where()).read_text(encoding="utf-8")
    target = Path(tempfile.gettempdir()) / "saral-ca" / f"{domain}.pem"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(f"{roots.rstrip()}\n{pem.strip()}\n", encoding="utf-8", newline="\n")
    return target


class GovSiteSpider(scrapy.Spider):
    name = "gov_site"
    # Subclasses (e.g. the legacy `passports` spider) may pin a domain so `-a domain=` is optional.
    default_domain: ClassVar[str | None] = None

    def __init__(
        self,
        domain: str | None = None,
        resume: str | None = None,
        reconstruct_from: str | None = None,
        *args,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)
        # `-a resume=<run name>` continues an interrupted run (crawler/jobdir.py). Without it,
        # a crawl is always a fresh one: there is no implicit resume.
        self.resume_run = resume.strip() if resume else None
        # `-a reconstruct_from=<run name>` is the OTHER mechanism, for a run that was hard-killed:
        # a fresh crawl seeded with a frontier rebuilt from the stored pages (crawler/frontier.py).
        self.reconstruct_run = reconstruct_from.strip() if reconstruct_from else None
        if self.resume_run and self.reconstruct_run:
            raise JobDirError(
                "Give resume= (continue a run that stopped CLEANLY) or reconstruct_from= (rebuild "
                "the frontier of a run that was KILLED), not both."
            )
        self.frontier = None  # set by _begin_job for a reconstructed run
        self.run_name: str | None = None  # set by _begin_job; the raw run directory's name
        self.job = None
        wanted = (domain or self.default_domain or "").strip().lower()
        if not wanted:
            raise CrawlConfigError(
                "Say which site: scrapy crawl gov_site -a domain=<domain>. "
                f"Configured: {', '.join(known_domains())}"
            )
        self.config = load_crawl_config(wanted)
        self.domain = self.config.domain  # the pipeline uses this to pick the raw directory
        # Offsite filtering is by domain suffix, so subdomains pass it; _policy() is what keeps
        # unlisted subdomains out.
        # A listed host that is already a subdomain of another one adds nothing, so it is left out
        # (nepalpassport.gov.np already covers its asset host).
        wanted_hosts = [self.config.host, *self.config.allowed_hosts, *self.config.asset_hosts]
        self.allowed_domains = [
            h
            for h in wanted_hosts
            if not any(h != other and h.endswith("." + other) for other in wanted_hosts)
        ]
        # The hosts whose stale http:// links we are willing to upgrade to https. Only ours: we
        # have already proved https works on them, because that is how the seed was fetched.
        self._our_hosts = frozenset(self.config.crawlable_hosts | set(self.config.asset_hosts))
        self._skipped_hosts: set[str] = set()
        self._rewritten: set[str] = set()
        self.failed_urls: list[str] = []
        # Counts everything the coverage report needs. The BudgetGate middleware reaches it as
        # `crawler.spider.coverage`, and the storage pipeline tells it where the run directory is.
        self.coverage = CoverageTracker(
            domain=self.domain,
            host=self.config.host,
            max_requests=self.config.max_requests,
            config=asdict(self.config),
            download_maxsize_bytes=self.config.download_maxsize_mb * BYTES_PER_MB,
        )

    @property
    def seeds_answered(self) -> int:
        return self.coverage.seeds_answered

    @classmethod
    def from_crawler(cls, crawler, *args, **kwargs):
        spider = super().from_crawler(crawler, *args, **kwargs)
        apply_site_settings(crawler.settings, spider.config)
        if spider.config.extra_ca_bundle:
            # Twisted verifies through OpenSSL, which reads SSL_CERT_FILE when the first TLS
            # context is built. That happens when the engine starts, after this point. It
            # replaces crawler/settings.py's certifi-only value with certifi + the intermediate.
            bundle = build_ca_bundle(spider.config.extra_ca_bundle, spider.config.domain)
            os.environ["SSL_CERT_FILE"] = str(bundle)
        spider._begin_job(crawler.settings)
        return spider

    def _begin_job(self, settings) -> None:
        """Give the crawl its JOBDIR: a brand-new one, or the explicitly named run's.

        This disk-backed frontier is hardening against unbounded memory growth, plus the way to
        continue an interrupted crawl. See crawler/jobdir.py for why accidental resume is the
        danger and what it can and cannot resume.
        """
        if settings.get("JOBDIR"):
            # Scrapy resumes whatever a JOBDIR holds. One set from outside would bypass the
            # checks below and write an old frontier's pages into a new raw run.
            raise JobDirError(
                f"JOBDIR is already set ({settings.get('JOBDIR')!r}) by -s or a settings file. "
                "The spider manages it itself; to continue a run use -a resume=<run name>."
            )
        raw = raw_root()
        root = state_root(raw)
        if self.resume_run:
            job = resume_job(self.domain, self.resume_run, root, raw)
            baseline = begin_resumed_report(raw / self.domain / job.run_name, job)
            # Seeds are filtered as already seen on a resume; without this baseline the report
            # would call an answered site an OUTAGE.
            self.coverage.seeds_answered = baseline["seeds_answered_before"]
            self.coverage.budget_carried_over = baseline["budget_carried_over"]
            self.coverage.resume = baseline
        elif self.reconstruct_run:
            # NOT a resume of the dead job: its Scrapy state is never read (jobdir.py explains).
            # The frontier is worked out from the stored pages, then a brand-new JOBDIR is made
            # that already knows which URLs were fetched.
            from crawler.frontier import rebuild_frontier  # local: frontier imports this module

            run = raw / self.domain / self.reconstruct_run
            # Refusals first, because the replay below can take minutes on a big run.
            check_reconstructable(self.domain, self.reconstruct_run, root, raw)
            self.frontier = rebuild_frontier(type(self)(domain=self.domain), run)
            job = reconstruct_job(
                self.domain, self.reconstruct_run, self.frontier.seen_keys, root, raw
            )
            baseline = begin_resumed_report(run, job, self.frontier.facts())
            self.coverage.seeds_answered = baseline["seeds_answered_before"]
            self.coverage.budget_carried_over = baseline["budget_carried_over"]
            self.coverage.resume = baseline
        else:
            job = start_new_job(self.domain, datetime.now(UTC), root)
        self.job = job
        self.run_name = job.run_name
        settings.set("JOBDIR", str(job.path), priority="spider")
        self.logger.info(
            "JOBDIR %s (%s)",
            job.path,
            (
                f"RECONSTRUCTED FRONTIER, segment {job.segment}: {len(self.frontier.pending)} "
                "URL(s) rebuilt from stored pages; the dead queue is gone"
                if job.reconstructed
                else f"RESUMED, segment {job.segment}"
            )
            if job.resumed
            else "fresh",
        )

    # --- start -------------------------------------------------------------------------

    def seed_requests(self) -> list[scrapy.Request]:
        # Homepage first, then seeds someone has actually looked at. No guessed paths.
        urls = [f"https://{self.config.host}/", *self.config.extra_seeds]
        # Seeds and the sitemap outrank every discovered link (crawler/priority.py): they are how
        # the queue gets filled, so a boosted "/services" link must not push the sitemap behind it.
        requests = [
            scrapy.Request(
                u, callback=self.parse, errback=self.on_error, priority=DISCOVERY_PRIORITY
            )
            for u in urls
        ]
        if self.config.sitemap:
            sitemap_url = f"https://{self.config.host}/sitemap.xml"
            requests.append(
                scrapy.Request(
                    sitemap_url,
                    callback=self.parse_sitemap,
                    errback=self.on_error,
                    priority=DISCOVERY_PRIORITY,
                )
            )
        return requests

    def frontier_requests(self) -> list[scrapy.Request]:
        """The rebuilt frontier as requests, carrying the depth and discovery metadata the live
        spider would have given them, so the manifest rows they produce look like any others."""
        requests = []
        for pending in self.frontier.pending:
            fields = pending.fields
            requests.append(
                scrapy.Request(
                    pending.url,
                    callback=getattr(self, pending.callback),
                    errback=self.on_error,
                    priority=pending.priority,
                    headers={"Referer": fields["referer"]} if fields["referer"] else None,
                    # depth is read by Scrapy's DepthMiddleware, which adds 1 for this page's links.
                    meta={
                        "depth": fields["depth"],
                        "title_hint": fields["title_hint"],
                        "discovered_via": fields["discovered_via"],
                        "discovered_language": fields["discovered_language"],
                    },
                )
            )
        return requests

    async def start(self):
        # Overridden only to attach the errback to the start requests too. A reconstructed run
        # starts from its rebuilt frontier INSTEAD of the seeds: any seed that was fetched is in
        # the manifest (so not requested again) and any that was not is already in the frontier.
        seeds = self.frontier_requests() if self.frontier is not None else self.seed_requests()
        # In a reconstructed run only the frontier's own seed entries (seeds the dead process had
        # not yet answered) count as seeds; the other requests are ordinary discovered links.
        seeds_total = (
            sum(r.meta["discovered_via"] == "seed" for r in seeds)
            if self.frontier is not None
            else len(seeds)
        )
        self.coverage.begin(seeds_total=seeds_total)
        # Snapshots written mid-crawl read `dropped` from Scrapy's live stats, like the final
        # report. crawler.stats exists only once the crawl has started (not in from_crawler), and
        # a spider built by hand in a test has no crawler: then `dropped` stays null.
        crawler = getattr(self, "crawler", None)
        if crawler is not None:
            self.coverage.stats = crawler.stats
        for request in seeds:
            yield request

    def _count(self, stat: str) -> None:
        # No crawler when a spider is built by hand (tests, tools/replay): nothing to count into.
        crawler = getattr(self, "crawler", None)
        if crawler is not None:
            crawler.stats.inc_value(stat)

    def on_error(self, failure):
        # A request the BudgetGate refused is the budget working, not a failure: it must not
        # make the run look broken, and it is reported separately as "refused_by_budget".
        if failure.check(BudgetRefused):
            return
        # A response over the size cap is a known gap in coverage, recorded on its own so it is
        # visible in coverage.json (and the log) rather than lost among ordinary failures.
        oversize = oversize_from_exception(failure.value)
        if oversize is not None:
            self._count("saral/oversize_refused")
            self.coverage.record_oversize(failure.request.url, *oversize)
            return
        # Timeouts, DNS failures and robots-blocked hosts produce no response at all, so
        # without this they would vanish silently. Counted, not written to the manifest.
        self._count("saral/request_failures")
        reason = failure.type.__name__
        if failure.check(IgnoreRequest):
            # "Forbidden by robots.txt" and "robots.txt unavailable" are different stories.
            reason = f"{reason}: {str(failure.value)[:80]}"
        self.coverage.record_failure(reason, failure.request.url)
        self.failed_urls.append(failure.request.url)
        self.logger.error("Request failed: %s (%s)", failure.request.url, failure.value)

    def closed(self, reason):
        # Written first, so a crash in the logging below cannot cost us the report. A failure to
        # write it is loud but must not turn a finished crawl into a crashed one.
        try:
            stats = self.crawler.stats if getattr(self, "crawler", None) else None
            written = self.coverage.write(reason, stats)
        except OSError:
            written = None
            self.logger.exception("Could not write %s for %s", "coverage.json", self.domain)
        if written:
            self.logger.info("Coverage report: %s", written)
        # How this process ended, for the next `-a resume=`. A hard kill never reaches this line,
        # and that is exactly how a killed job is told apart from an interrupted one.
        if self.job is not None:
            try:
                mark_status(self.job, FINISHED if reason == "finished" else INTERRUPTED)
            except (OSError, JobDirError):
                self.logger.exception("Could not record how %s ended", self.job.path)
        report_says = self.coverage.stopped_because(reason)
        if report_says == "budget_exhausted":
            self.logger.error(
                "STOPPED AT BUDGET for %s: %d request(s) were refused, so coverage is PARTIAL. "
                "This is not 'there was nothing left to fetch'.",
                self.domain,
                self.coverage.refused_by_budget,
            )
        elif report_says == "interrupted":
            self.logger.error(
                "RUN ENDED EARLY for %s (reason %r): coverage is PARTIAL.", self.domain, reason
            )
        if self.coverage.oversize_total:
            self.logger.error(
                "SIZE CAP HIT for %s: %d response(s) were over the cap and were NOT stored, so "
                "coverage is PARTIAL. See oversize.sample in coverage.json and fetch any that "
                "might matter by hand.",
                self.domain,
                self.coverage.oversize_total,
            )
        stats = self.crawler.stats if getattr(self, "crawler", None) else None
        unserializable = stats.get_value("scheduler/unserializable", 0) if stats else 0
        if unserializable:
            # Scrapy does not fail on this: the request silently stays in the in-memory queue,
            # which defeats the disk frontier and is lost if the run is interrupted.
            self.logger.error(
                "%d request(s) could not be pickled onto the disk queue and stayed in memory: "
                "something in a request's meta is not picklable.",
                unserializable,
            )
        # An outage must never read as "this site has no content" (docs/crawl-targets.md, the
        # DOTM note). Failures never reach the manifest, so the log is where they are visible.
        if not self.seeds_answered:
            self.logger.error(
                "NO SEED ANSWERED for %s: the site was unreachable or blocked, which says "
                "nothing about its content. Do not treat this run as coverage.",
                self.domain,
            )
        self._log_rejected_links()
        if report_says == "no_links_discovered":
            c = self.coverage
            self.logger.error(
                "NO LINKS DISCOVERED for %s: a seed answered (statuses %s) but not one followable "
                "link was found, so only %d page(s) were fetched. This is NOT 'nothing left to "
                "fetch' and it is NOT coverage: the site has a frontier we cannot see, and it "
                "needs its own discovery work. Evidence: %d page(s) searched, %d link(s) found "
                "(%s), %d page(s) carried a Next.js payload (%d chunk(s), %d decoded chars).",
                self.domain,
                dict(c.seed_statuses),
                c.pages_fetched,
                c.documents_scanned,
                sum(c.links_found.values()),
                dict(c.links_found),
                c.payload_pages,
                c.payload_chunks,
                c.payload_chars,
            )
        if self.failed_urls:
            self.logger.error(
                "CRAWL INCOMPLETE for %s: %d request(s) failed, first: %s",
                self.domain,
                len(self.failed_urls),
                self.failed_urls[0],
            )

    def _log_rejected_links(self) -> None:
        """Say so when the host policy threw away the site's documents.

        donidcr.gov.np and dotm.gov.np finished "cleanly" with zero PDFs because their files sit on
        a shared CDN that was not in asset_hosts: 4,016 and 1,413 links discarded in silence. The
        trigger is DOCUMENT links, not the raw count: every site rejects social-media and
        other-agency links by the hundred, and a warning that always fires teaches nobody anything.
        """
        c = self.coverage
        if not c.rejected_total:
            return
        if c.rejected_documents < REJECTED_DOCUMENTS_ALERT:
            # Quiet, but never absent: a reader of the log can still see where links went.
            self.logger.info(
                "Host policy rejected %d link(s) on %d host(s); top: %s",
                c.rejected_total,
                len(c.rejected_by_host),
                ", ".join(f"{h['host']} ({h['links']})" for h in c.top_rejected_hosts(3)),
            )
            return
        # The documents of this run, fetched from anywhere we ARE allowed (the main host or an
        # asset host). Zero beside a pile of rejected ones is the donidcr/dotm signature.
        fetched = c.class_fetched["document"]
        self.logger.error(
            "DOCUMENT LINKS DISCARDED for %s: %d link(s) to document files were found and thrown "
            "away by the host policy (%d rejected link(s) in all), %s. Top hosts by documents: %s. "
            "If one of these is a government document host, add it to asset_hosts in "
            "crawler/sites.toml. See discovery.rejected_by_host_policy in coverage.json.",
            self.domain,
            c.rejected_documents,
            c.rejected_total,
            "and NOT ONE document was fetched, so this site's documents are missing"
            if not fetched
            else f"while {fetched} document(s) were fetched from allowed hosts",
            ", ".join(
                f"{h['host']} ({h['documents']})"
                for h in c.top_rejected_hosts(5, by_documents=True)
            ),
        )

    # --- link policy -------------------------------------------------------------------

    def _normalise(self, url: str) -> str:
        """Put a discovered URL into its one canonical form, before policy or request sees it.

        EVERY path that puts a URL into the frontier must go through here, which is why it lives
        next to _policy() rather than being inlined at a call site. The first version of these
        rewrites was applied only in the anchor/document/payload loop, and the SITEMAP path
        (parse_sitemap) was left untouched. opmcm.gov.np's sitemap lists www.opmcm.gov.np URLs, so
        on the 2026-10-16T131102Z run it was fetched 696 times as opmcm.gov.np and 632 times as
        www.opmcm.gov.np: two throttle buckets, 11.4 requests/min against its declared
        Crawl-delay of 10s, and 527 pages fetched twice. One shared helper, so a new entry point
        cannot quietly skip a rule again.
        """
        url, _fragment = urldefrag(url)
        # A credential or an email address in the authority must never reach a request or a log;
        # the host behind it is real, so strip rather than skip.
        url = strip_userinfo(url)
        # A site's own stale http:// links die on a port 80 that does not answer.
        url = upgrade_scheme(url, self._our_hosts)
        # One server must be one hostname: Scrapy keys both the delay and the dupefilter on the
        # hostname, so www.<host> beside <host> halves the delay and fetches every page twice.
        url = canonical_host(url, self.config.host)
        # The CMS links documents to a CDN twin that closes every connection; point them at the
        # working twin, same path.
        before = url
        url = rewrite_dead_mirror(url)
        if url != before and before not in self._rewritten:
            self._rewritten.add(before)
            self.logger.info(
                "Dead mirror rewritten: %s -> %s (see DEAD_MIRRORS in crawler/discovery.py)",
                urlparse(before).hostname,
                urlparse(url).hostname,
            )
        return url

    def _policy(self, url: str) -> str:
        """ "follow", "document" (only if it is a file) or "skip"."""
        host = urlparse(url).hostname or ""
        if host in self.config.asset_hosts:
            return "document" if looks_like_document(url) else "skip"
        if host in self.config.crawlable_hosts:
            return "follow"
        # allowed_domains would let subdomains through; skip them, noting each once.
        if host.endswith("." + self.config.host) and host not in self._skipped_hosts:
            self._skipped_hosts.add(host)
            self.logger.info("Skipping separate subdomain system: %s", host)
        return "skip"

    # --- parsing -----------------------------------------------------------------------

    def _raw_item(self, response) -> RawResponse:
        header_type = _header(response, "Content-Type")
        is_html = isinstance(response, HtmlResponse)
        # Scrapy already sniffed the body. If the server sent no Content-Type but the body is
        # HTML, record text/html so it is stored as .html rather than .bin.
        content_type = header_type or ("text/html" if is_html else "")
        redirect_urls = response.meta.get("redirect_urls", [])
        discovered_via = response.meta.get("discovered_via", "seed")
        # The URL the citizen actually clicked, not the post-redirect request.
        requested_url = redirect_urls[0] if redirect_urls else response.request.url
        self.coverage.record_response(
            response.status, discovered_via, is_soft_200(response.url, content_type), requested_url
        )
        return RawResponse(
            url=requested_url,
            final_url=response.url,
            redirect_urls=redirect_urls,
            status=response.status,
            content_type=content_type,
            # Captured by RecordContentEncoding; the header itself is deleted after decompression.
            content_encoding=response.meta.get("content_encoding"),
            # Final URL: the page we actually received, after any redirect.
            # Derived from the URL path only, so it is meaningless for a document on an asset
            # host: every /uploads/*.pdf has no /en prefix and resolves to "ne", even when an
            # English page embedded it. The honest signal is discovered_language (the referring
            # page's menu locale); the document's real language is decided in processing/ once
            # its text is extracted (steps 007/008).
            language=language_for(response.url),
            body=response.body,
            body_sha256=hashlib.sha256(response.body).hexdigest(),
            fetched_at=datetime.now(UTC).isoformat(),
            depth=response.meta.get("depth", 0),
            referer=_header(response.request, "Referer"),
            etag=_header(response, "ETag"),
            last_modified=_header(response, "Last-Modified"),
            # Seeds carry no meta, hence the defaults.
            title_hint=response.meta.get("title_hint"),
            discovered_via=discovered_via,
            discovered_language=response.meta.get("discovered_language"),
        )

    def parse(self, response):
        yield self._raw_item(response)

        # Links only from a successful HTML page: never from a PDF or an error page.
        if not (isinstance(response, HtmlResponse) and response.status == 200):
            return
        # Defence in depth: a server can answer a .pdf URL with HTML (the soft-200 case the
        # pipeline flags). Such a body is stored, but must never lead the crawl anywhere.
        if (urlparse(response.url).hostname or "") in self.config.asset_hosts:
            return
        # Menu (payload) links first: Scrapy's dupefilter drops the second request for a URL, so
        # the curated menu name wins over anchor text such as "यहाँ क्लिक गर्नुहोस" ("click here").
        links = [*payload_links(response.text), *document_links(response), *anchor_links(response)]
        followable = []
        rejected = []
        for link in links:
            url = self._normalise(response.urljoin(link.url))
            if self._policy(url) != "skip":
                followable.append((link, url))
            else:
                # Scrapy never sees a link we do not yield, so its offsite counter cannot tell us
                # about this one. Remember what was thrown away and which host it was on.
                rejected.append((url, link.source))
        # Recorded BEFORE anything is yielded, and recorded even when it is all zeros: a page that
        # gave us nothing to follow is the evidence behind "no_links_discovered" in coverage.json.
        # payload_chunks() is the same decoder payload_links() just used, called again only to
        # measure how much payload the page carried (a payload with no links is a diagnosis).
        self.coverage.record_discovery(
            [link.source for link in links],
            len(followable),
            payload_chunks(response.text),
            rejected=rejected,
        )
        for link, url in followable:
            # A document found by iframe/anchor inherits the referring page's name and locale
            # (the iframe itself carries none), so the charter PDF is stored as its page title.
            is_doc = link.source in ("iframe", "document")
            title = link.title or (response.meta.get("title_hint") if is_doc else None)
            language = (
                response.meta.get("discovered_language") or language_for(response.url)
                if is_doc
                else _menu_locale(response.url, url)
            )
            yield response.follow(
                url,
                callback=self.parse,
                errback=self.on_error,
                # Ordering only: text and documents leave the queue before images, which still
                # get fetched if budget remains (see crawler/priority.py for why).
                priority=request_priority(url),
                meta={
                    "title_hint": title or None,
                    "discovered_via": link.source,
                    "discovered_language": language,
                },
            )

    def parse_sitemap(self, response):
        # The response is stored whatever it is, so a soft-200 (homepage HTML at /sitemap.xml)
        # is recorded and flagged by the pipeline like any other raw response.
        yield self._raw_item(response)
        if response.status != 200:
            return
        kind, locations = sitemap_locations(response.body)
        if kind is None:
            self._count("saral/sitemap_not_a_sitemap")
            self.logger.warning("%s is not a real sitemap (soft-200?); ignoring it", response.url)
            return
        followable = []
        rejected = []
        for location in locations:
            url = self._normalise(response.urljoin(location))
            if self._policy(url) != "skip":
                followable.append(url)
            else:
                rejected.append((url, "sitemap"))
        # A sitemap that lists real pages IS a frontier even when the homepage links nothing.
        self.coverage.record_discovery(
            ["sitemap"] * len(locations), len(followable), rejected=rejected
        )
        for url in followable:
            # An index lists more sitemaps; a urlset lists pages. A sitemap carries no menu name
            # and no language claim, so title_hint and discovered_language stay empty.
            # Child sitemaps are .xml (which the URL classifier would rank as bulk), but they are
            # how pages are discovered, so they keep the discovery priority.
            yield response.follow(
                url,
                callback=self.parse_sitemap if kind == "sitemapindex" else self.parse,
                errback=self.on_error,
                priority=DISCOVERY_PRIORITY if kind == "sitemapindex" else request_priority(url),
                meta={"title_hint": None, "discovered_via": "sitemap", "discovered_language": None},
            )
