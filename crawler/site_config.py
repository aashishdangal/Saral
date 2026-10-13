"""Per-site crawl configuration: which hosts a spider may touch, and how politely.

Adding a government site to Saral's crawl = adding a `[sites."<domain>"]` table to
crawler/sites.toml. No new spider module.

Why a crawler-owned TOML instead of a `.crawl` sub-table in processing/site_rules.toml:
the crawler must not import `processing/` (crawling and cleaning are separate stages, and
`data/raw/` is the only contract between them). The loader below deliberately copies the
*pattern* of processing/site_rules.py (frozen dataclass + KEYS tuples + `load_*` function +
an error that names the missing key) without importing it. Keep this module free of Scrapy
and of `crawler.settings` (which refuses to import without CRAWLER_CONTACT) so tests and
tools can load a config without any environment.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

DEFAULT_CRAWL_CONFIG_PATH = Path(__file__).resolve().parent / "sites.toml"

# CLAUDE.md: 1 request / 2 seconds is the floor. A site's own `Crawl-delay` may be slower, and a
# config may ask for slower, but never faster: see the check in crawl_config_from_dict.
DEFAULT_DOWNLOAD_DELAY = 2.0
# CHOSEN, NOT MEASURED. nepalpassport.gov.np is the only site whose depth we measured (an
# uncapped crawl ended naturally at depth 5), and it pins depth_limit = 5 in sites.toml so the
# offline regression in crawler/replay.py keeps comparing like with like. For every other site
# this is a developer decision (2026-10-13), made because the moha.gov.np pilot was still
# widening at depth 5 (600 pages there, 12,661 URLs dropped by the cap). It is also the guard
# against crawl traps (calendars, endless pagination). Revisit it once a site's coverage.json
# shows where that site actually ends.
DEFAULT_DEPTH_LIMIT = 7
# Requests a site may spend per run (see crawler/crawl_report.py for what happens at the limit).
# CHOSEN, NOT MEASURED (developer decision 2026-10-13, raised from 1500). The moha.gov.np pilot
# spent all 1500 and was still widening, i.e. roughly a tenth of that site. The only size we
# actually know is nepalpassport.gov.np: a full crawl made ~156 requests, so 5000 cannot change
# its behaviour. It is also the time bound: at the sites with `Crawl-delay: 10`, 5000 requests x
# 10 s = ~13.9 hours at most, so plan those runs as overnight jobs. A site that hits the budget
# is reported as budget_exhausted (partial coverage); tune it per site once a coverage report
# shows how big that site really is.
DEFAULT_MAX_REQUESTS = 5000

# Largest single response a crawl will download, and the size above which Scrapy logs a warning.
# CHOSEN, NOT MEASURED. The only observation behind these numbers: the largest file we have ever
# actually fetched is 35.9 MB (several real files sit at 24-36 MB), so 64 MB leaves headroom over
# every file seen so far, and 16 MB makes the warning fire for the first genuinely big downloads
# instead of only for the extreme ones. Scrapy's own defaults are 1 GB / 32 MB; with one request
# in flight (CONCURRENT_REQUESTS = 1) a body is held in memory while it downloads, so a 1 GB cap
# is "effectively no cap" on this machine. A response over the cap is NEVER silently dropped: it
# is recorded in coverage.json under `oversize` (see crawler/crawl_report.py) so a human can fetch
# the file by hand. MiB (1024 * 1024 bytes), the same unit Scrapy's own defaults use.
DEFAULT_DOWNLOAD_MAXSIZE_MB = 64
DEFAULT_DOWNLOAD_WARNSIZE_MB = 16
BYTES_PER_MB = 1024 * 1024

# How often a running crawl rewrites coverage.json as an in-progress snapshot (see
# crawler/crawl_report.py). A hard kill skips spider.closed(), so without snapshots a killed crawl
# leaves no report at all. A snapshot is whichever of these comes first:
#   - every 25 responses/failures, and
#   - every 30 seconds (the time rule matters at Crawl-delay: 10, where 25 pages = ~4 minutes).
# The file is a few KB, so 5000 requests / 25 = ~200 writes is negligible next to the 190 MB of
# pages being stored. CHOSEN, NOT MEASURED: the aim is "lose at most a few minutes of counters",
# not an optimum. Per run, not per site, because the cost does not depend on the site.
SNAPSHOT_EVERY_RESPONSES = 25
SNAPSHOT_EVERY_SECONDS = 30.0

REQUIRED_KEYS = ("host",)
OPTIONAL_KEYS = (
    "extra_seeds",
    "asset_hosts",
    "allowed_hosts",
    "download_delay",
    "depth_limit",
    "max_requests",
    "download_maxsize_mb",
    "download_warnsize_mb",
    "sitemap",
    "extra_ca_bundle",
)

# A bare hostname: labels of letters, digits and hyphens. No scheme, port, path or wildcard.
_HOSTNAME_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}$")


class CrawlConfigError(ValueError):
    """The crawl config for a site is missing or invalid; the message says what to fix."""


@dataclass(frozen=True)
class CrawlConfig:
    domain: str  # the table name; also the directory name under data/raw/
    host: str  # the one host whose pages are crawled in full
    # Seeds are always the homepage of `host`. These are ADDITIONAL start URLs that someone has
    # actually looked at (e.g. the English homepage). Never guess a path for a site nobody opened.
    extra_seeds: tuple[str, ...] = ()
    # Hosts that serve DOCUMENTS ONLY (pdf, doc, xls ...), typically a separate upload server.
    # We fetch the files they hold and never follow HTML from them.
    asset_hosts: tuple[str, ...] = ()
    # Further hosts crawled like `host` itself. Every other subdomain is skipped on purpose:
    # online application portals are separate systems with their own robots.txt.
    allowed_hosts: tuple[str, ...] = ()
    download_delay: float = DEFAULT_DOWNLOAD_DELAY
    depth_limit: int = DEFAULT_DEPTH_LIMIT
    max_requests: int = DEFAULT_MAX_REQUESTS
    # Per-response size cap and warning threshold, in MiB. See DEFAULT_DOWNLOAD_MAXSIZE_MB.
    download_maxsize_mb: int = DEFAULT_DOWNLOAD_MAXSIZE_MB
    download_warnsize_mb: int = DEFAULT_DOWNLOAD_WARNSIZE_MB
    # True only where a real /sitemap.xml was seen. Even then, the response is checked to be a
    # sitemap, because some sites answer that URL with HTTP 200 and the homepage.
    sitemap: bool = False
    # Repo-relative path to a PEM file with the intermediate certificate(s) a server forgets to
    # send. It EXTENDS verification; there is no option that turns verification off.
    extra_ca_bundle: str | None = None

    @property
    def crawlable_hosts(self) -> frozenset[str]:
        return frozenset((self.host, *self.allowed_hosts))


def _hostname(domain: str, key: str, value: object) -> str:
    if not isinstance(value, str) or not _HOSTNAME_RE.match(value):
        raise CrawlConfigError(
            f"Site {domain!r}: {key} must be a bare lowercase hostname such as 'example.gov.np' "
            f"(no scheme, port or path), got {value!r}"
        )
    return value


def _hostnames(domain: str, key: str, value: object) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise CrawlConfigError(f"Site {domain!r}: {key} must be a list of hostnames")
    return tuple(_hostname(domain, key, item) for item in value)


def crawl_config_from_dict(domain: str, data: dict) -> CrawlConfig:
    # An unknown key is almost always a typo ("asset_host"), and a typo'd key would silently
    # fall back to its default, e.g. crawling without the document host. Fail loudly instead.
    unknown = sorted(set(data) - set(REQUIRED_KEYS) - set(OPTIONAL_KEYS))
    if unknown:
        raise CrawlConfigError(
            f"Site {domain!r}: unknown key(s) {', '.join(unknown)}. "
            f"Allowed: {', '.join((*REQUIRED_KEYS, *OPTIONAL_KEYS))}"
        )
    for key in REQUIRED_KEYS:
        if key not in data:
            raise CrawlConfigError(
                f"Site {domain!r} is missing required key {key!r}. Add it under "
                f'[sites."{domain}"] in crawler/sites.toml.'
            )

    host = _hostname(domain, "host", data["host"])
    asset_hosts = _hostnames(domain, "asset_hosts", data.get("asset_hosts", []))
    allowed_hosts = _hostnames(domain, "allowed_hosts", data.get("allowed_hosts", []))
    if host in asset_hosts or host in allowed_hosts or set(asset_hosts) & set(allowed_hosts):
        raise CrawlConfigError(
            f"Site {domain!r}: host, asset_hosts and allowed_hosts must not overlap "
            "(a host is either crawled in full or documents-only, not both)"
        )

    seeds = data.get("extra_seeds", [])
    if not isinstance(seeds, list):
        raise CrawlConfigError(f"Site {domain!r}: extra_seeds must be a list of URLs")
    for seed in seeds:
        parsed = urlparse(seed) if isinstance(seed, str) else None
        # https only (we never fetch government content over plain http), and on a host we crawl
        # in full: a seed on an unlisted host would be fetched and then its links ignored.
        if not parsed or parsed.scheme != "https" or parsed.hostname not in {host, *allowed_hosts}:
            raise CrawlConfigError(
                f"Site {domain!r}: extra seed {seed!r} must be an https URL on {host!r} "
                "or one of allowed_hosts"
            )

    delay = data.get("download_delay", DEFAULT_DOWNLOAD_DELAY)
    if isinstance(delay, bool) or not isinstance(delay, (int, float)):
        raise CrawlConfigError(f"Site {domain!r}: download_delay must be a number of seconds")
    if delay < DEFAULT_DOWNLOAD_DELAY:
        raise CrawlConfigError(
            f"Site {domain!r}: download_delay {delay} is below the {DEFAULT_DOWNLOAD_DELAY} s "
            "floor (1 request / 2 seconds). It may be slower, never faster."
        )

    depth = data.get("depth_limit", DEFAULT_DEPTH_LIMIT)
    if isinstance(depth, bool) or not isinstance(depth, int) or depth < 1:
        raise CrawlConfigError(f"Site {domain!r}: depth_limit must be an integer >= 1")

    max_requests = data.get("max_requests", DEFAULT_MAX_REQUESTS)
    if isinstance(max_requests, bool) or not isinstance(max_requests, int) or max_requests < 1:
        raise CrawlConfigError(f"Site {domain!r}: max_requests must be an integer >= 1")

    maxsize_mb = data.get("download_maxsize_mb", DEFAULT_DOWNLOAD_MAXSIZE_MB)
    warnsize_mb = data.get("download_warnsize_mb", DEFAULT_DOWNLOAD_WARNSIZE_MB)
    for key, value in (("download_maxsize_mb", maxsize_mb), ("download_warnsize_mb", warnsize_mb)):
        # 0 would mean "no limit" to Scrapy, which is exactly the unbounded exposure this guards
        # against, so it is rejected rather than allowed as a way to switch the cap off.
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise CrawlConfigError(f"Site {domain!r}: {key} must be an integer >= 1 (MiB)")
    if warnsize_mb > maxsize_mb:
        raise CrawlConfigError(
            f"Site {domain!r}: download_warnsize_mb ({warnsize_mb}) is above download_maxsize_mb "
            f"({maxsize_mb}), so the warning could never fire"
        )

    sitemap = data.get("sitemap", False)
    if not isinstance(sitemap, bool):
        raise CrawlConfigError(f"Site {domain!r}: sitemap must be true or false")

    bundle = data.get("extra_ca_bundle")
    if bundle is not None and (not isinstance(bundle, str) or not bundle.endswith(".pem")):
        raise CrawlConfigError(
            f"Site {domain!r}: extra_ca_bundle must be a repo-relative path to a .pem file"
        )

    return CrawlConfig(
        domain=domain,
        host=host,
        extra_seeds=tuple(seeds),
        asset_hosts=asset_hosts,
        allowed_hosts=allowed_hosts,
        download_delay=float(delay),
        depth_limit=depth,
        max_requests=max_requests,
        download_maxsize_mb=maxsize_mb,
        download_warnsize_mb=warnsize_mb,
        sitemap=sitemap,
        extra_ca_bundle=bundle,
    )


def _read_sites(path: Path) -> dict:
    with path.open("rb") as handle:  # tomllib wants bytes and always reads UTF-8
        return tomllib.load(handle).get("sites", {})


def known_domains(path: Path = DEFAULT_CRAWL_CONFIG_PATH) -> list[str]:
    return sorted(_read_sites(path))


def load_crawl_config(domain: str, path: Path = DEFAULT_CRAWL_CONFIG_PATH) -> CrawlConfig:
    sites = _read_sites(path)
    if domain not in sites:
        # No silent default: a typo in `-a domain=` must not crawl some other host.
        raise CrawlConfigError(
            f'No crawl config for {domain!r} in {path}. Add a [sites."{domain}"] block with at '
            f"least `host`. Known sites: {', '.join(sorted(sites)) or '(none)'}"
        )
    return crawl_config_from_dict(domain, sites[domain])
