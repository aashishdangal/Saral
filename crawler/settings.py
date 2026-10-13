"""Scrapy settings for the Saral crawler.

Politeness is the point of this file: government servers are slow and flaky, and a real
administrator may be watching their logs.
"""

import os

import certifi
from dotenv import load_dotenv

from crawler.site_config import (
    BYTES_PER_MB,
    DEFAULT_DOWNLOAD_DELAY,
    DEFAULT_DOWNLOAD_MAXSIZE_MB,
    DEFAULT_DOWNLOAD_WARNSIZE_MB,
)

load_dotenv()

# OpenSSL (which Twisted verifies through) has no CA roots on this Windows machine: its default
# paths C:\Program Files\Common Files\SSL/cert.pem and .../SSL/certs do not exist. CPython's
# urllib works only because ssl reads the Windows certificate store itself. Without a bundle,
# DOWNLOAD_VERIFY_CERTIFICATES = True rejects every site, including good ones. setdefault so a
# deliberate override still wins; this runs before Twisted sets up TLS.
os.environ.setdefault("SSL_CERT_FILE", certifi.where())


class CrawlerConfigError(RuntimeError):
    """The crawler is not configured well enough to run responsibly."""


def build_user_agent(contact: str | None) -> str:
    # A government administrator who wants us to stop must have a way to reach us, so an
    # unidentified crawl is a bug, not a default. Pure function so tests can exercise it.
    if contact is None or not contact.strip():
        raise CrawlerConfigError(
            "CRAWLER_CONTACT is not set. Add CRAWLER_CONTACT=you@example.com to .env so site "
            "administrators can reach us."
        )
    return f"SaralBot/0.1 (+https://github.com/aashishdangal/Saral; contact: {contact.strip()})"


BOT_NAME = "saral"
SPIDER_MODULES = ["crawler.spiders"]
NEWSPIDER_MODULE = "crawler.spiders"

USER_AGENT = build_user_agent(os.getenv("CRAWLER_CONTACT"))
ROBOTSTXT_OBEY = True

# Scrapy ships with this False (a "non-peer-certificate verifying" context). We store what we
# fetch and later cite it to citizens as official guidance; without verification a
# man-in-the-middle, hijacked DNS or captive portal could hand us fabricated fee schedules that
# we would republish with a citation. docs/crawl-targets.md rule 8: never disable TLS
# verification. Consequence: sites with a broken certificate chain (immigration.gov.np,
# election.gov.np lack their intermediate certificates) will FAIL until the chain is supplied.
# That is the correct outcome, not a regression.
DOWNLOAD_VERIFY_CERTIFICATES = True

# Per-site delays live in crawler/sites.toml (`download_delay`), applied by the spider. Why they
# exist at all: eight sites declare "Crawl-delay: 10" in robots.txt, and Scrapy does NOT honour
# Crawl-delay. Verified in the installed scrapy 2.19.0: scrapy/robotstxt.py defines a
# crawl_delay() method, but nothing in scrapy/downloadermiddlewares/, scrapy/core/ or
# scrapy/extensions/ ever calls it, so ROBOTSTXT_OBEY enforces allow/disallow only. Without a
# per-site value we would hit those servers 5x faster than they asked while appearing obedient.
# This global value is only the floor for a site whose config says nothing.
DEFAULT_DELAY = DEFAULT_DOWNLOAD_DELAY

DOWNLOAD_DELAY = DEFAULT_DELAY
# Scrapy's default jitter is 0.5, i.e. every delay is randomised +/-50%: a 10 s Crawl-delay
# would really be 5-15 s and our 2 s would drop to 1 s, below CLAUDE.md's 1 request / 2 s floor.
# We want the delay to be a minimum, so no jitter.
DOWNLOAD_DELAY_JITTER = 0
CONCURRENT_REQUESTS = 1
CONCURRENT_REQUESTS_PER_DOMAIN = 1

# Response size cap. Scrapy's default DOWNLOAD_MAXSIZE is 1 GB and we never set it, which on this
# machine is "no cap". The values come from crawler/site_config.py (CHOSEN, NOT MEASURED; basis:
# the largest file ever fetched was 35.9 MB) and can be overridden per site in sites.toml, which
# the spider applies in apply_site_settings. A response over the cap is cancelled by Scrapy and
# the spider RECORDS it in coverage.json (`oversize`); it is not silently lost.
DOWNLOAD_MAXSIZE = DEFAULT_DOWNLOAD_MAXSIZE_MB * BYTES_PER_MB
DOWNLOAD_WARNSIZE = DEFAULT_DOWNLOAD_WARNSIZE_MB * BYTES_PER_MB

# NO MEMORY CEILING ON THIS MACHINE. Scrapy ships MEMUSAGE_ENABLED = True, so the setting reads
# as if a guard were on, but the MemoryUsage extension imports the stdlib `resource` module, which
# does not exist on Windows (verified here: `import resource` -> ModuleNotFoundError), so the
# extension silently disables itself. MEMUSAGE_LIMIT_MB is 0 anyway ("no limit"). Setting
# MEMUSAGE_LIMIT_MB here would change nothing, so we do not pretend to: nothing stops a runaway
# crawl except the machine itself. What bounds memory instead is the response size cap above,
# the single request in flight, and the disk-backed frontier (JOBDIR, set per run by the spider;
# see crawler/jobdir.py).

AUTOTHROTTLE_ENABLED = True
AUTOTHROTTLE_START_DELAY = 2.0
AUTOTHROTTLE_MAX_DELAY = 60.0
AUTOTHROTTLE_TARGET_CONCURRENCY = 1.0

# Recon measured connection resets on donidcr and nepalpolice, and a 5.9 s homepage on
# nepalpolice: flaky is normal here, so retry and wait longer than Scrapy's default.
RETRY_ENABLED = True
RETRY_TIMES = 3
DOWNLOAD_TIMEOUT = 30

# Let 4xx/5xx responses reach the pipeline so the manifest reports coverage honestly
# (a 404 on a service page is exactly what we need to notice).
HTTPERROR_ALLOW_ALL = True

# Order 101: right after RobotsTxtMiddleware (100); see crawler/middlewares.py.
# Order 595 for RecordContentEncoding: requests go low -> high, but responses go HIGH -> LOW.
# HttpCompressionMiddleware is 590, so 595 sees the response first, while it is still encoded.
DOWNLOADER_MIDDLEWARES = {
    "crawler.middlewares.FailedRobotsBlocker": 101,
    # Right after the two robots checks: see BudgetGate for why this exact spot.
    "crawler.middlewares.BudgetGate": 102,
    "crawler.middlewares.RecordContentEncoding": 595,
}

# Measured on nepalpassport.gov.np: GET /suggestion-form with no cookies serves Nepali (200), but
# after GET /en sets NEXT_LOCALE=en, the same URL answers 307 -> /en/suggestion-form. Scrapy's
# CookiesMiddleware replays that cookie on every later request, so one English page silently turns
# every Nepali URL into English. Government service pages need no session, and here cookies only
# make one language overwrite the other, so we turn them off.
COOKIES_ENABLED = False

HTTPCACHE_ENABLED = False
LOG_LEVEL = "INFO"
FEED_EXPORT_ENCODING = "utf-8"

ITEM_PIPELINES = {"crawler.pipelines.RawStorePipeline": 300}
