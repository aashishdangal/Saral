"""Scrapy settings for the Saral crawler.

Politeness is the point of this file: government servers are slow and flaky, and a real
administrator may be watching their logs.
"""

import os

import certifi
from dotenv import load_dotenv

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

# Why this exists: these sites declare "Crawl-delay: 10" in robots.txt, and Scrapy does NOT
# honour Crawl-delay. Verified in the installed scrapy 2.19.0: scrapy/robotstxt.py defines a
# crawl_delay() method, but nothing in scrapy/downloadermiddlewares/, scrapy/core/ or
# scrapy/extensions/ ever calls it, so ROBOTSTXT_OBEY enforces allow/disallow only. If we did
# not set this ourselves we would hit those servers 5x faster than they asked while
# appearing obedient.
CRAWL_DELAYS: dict[str, float] = {
    "donidcr.gov.np": 10.0,
    "dotm.gov.np": 10.0,
    "ird.gov.np": 10.0,
    "ocr.gov.np": 10.0,
    "dofe.gov.np": 10.0,
    "nepalconsular.gov.np": 10.0,
    "mofa.gov.np": 10.0,
    "customs.gov.np": 10.0,
}
DEFAULT_DELAY = 2.0


def delay_for(domain: str) -> float:
    return CRAWL_DELAYS.get(domain, DEFAULT_DELAY)


DOWNLOAD_DELAY = DEFAULT_DELAY
# Scrapy's default jitter is 0.5, i.e. every delay is randomised +/-50%: a 10 s Crawl-delay
# would really be 5-15 s and our 2 s would drop to 1 s, below CLAUDE.md's 1 request / 2 s floor.
# We want the delay to be a minimum, so no jitter.
DOWNLOAD_DELAY_JITTER = 0
CONCURRENT_REQUESTS = 1
CONCURRENT_REQUESTS_PER_DOMAIN = 1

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
