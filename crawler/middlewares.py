"""Downloader middlewares."""

import logging
from urllib.parse import urlparse

from scrapy.exceptions import IgnoreRequest

from crawler.crawl_report import BudgetRefused

logger = logging.getLogger(__name__)


class FailedRobotsBlocker:
    """Block a host whose robots.txt could not be fetched.

    Why: Scrapy's RobotsTxtMiddleware treats a failed robots.txt download as "no rules" and
    lets the request through. We cannot tell "no rules" from "server down", so we fail closed
    (docs/crawl-targets.md rule 9). Registered AFTER RobotsTxtMiddleware (order 100) and before
    RetryMiddleware (550), so process_exception only sees failures that retries did not fix.
    """

    def __init__(self):
        self.blocked: set[str] = set()

    def process_exception(self, request, exception):
        parsed = urlparse(request.url)
        if parsed.path == "/robots.txt" and parsed.netloc not in self.blocked:
            self.blocked.add(parsed.netloc)
            logger.error("robots.txt fetch failed for %s; blocking this host", parsed.netloc)
        # let other middlewares and the errback see the original failure

    def process_request(self, request):
        netloc = urlparse(request.url).netloc
        if netloc in self.blocked:
            raise IgnoreRequest(f"robots.txt unavailable for {netloc}")


class RecordContentEncoding:
    """Remember the wire Content-Encoding before Scrapy decompresses and deletes it.

    HttpCompressionMiddleware removes the header once the body is decoded, so by the time the
    spider runs it would wrongly look like nothing was ever compressed.
    """

    def process_response(self, request, response):
        value = response.headers.get("Content-Encoding")
        # Always overwrite: meta is copied across redirects, and a stale value from an earlier
        # hop must not be attributed to the final response.
        request.meta["content_encoding"] = value.decode("latin-1") if value else None
        return response


class BudgetGate:
    """Refuse new requests once the site's `max_requests` is spent.

    Why a downloader middleware and not a check in the spider: this is the last point before the
    network, AFTER the duplicate filter, depth limit and offsite filter. Every request that
    reaches it is one the crawl would genuinely have made, so refusing it is an honest "we stopped
    early", and a crawl that simply ran out of links never refuses anything. The queue then
    drains by refusal (quickly, no network, no download delay), the request in flight finishes,
    and the spider closes normally: no exception ends the run.

    Order 102: after the robots middlewares (100/101), so a robots-forbidden request is not
    counted as sent, and before retry (550) and redirect (600). Those re-enter this gate as
    continuations of an admitted request, which CoverageTracker.admit lets through.
    """

    def __init__(self, crawler):
        self.crawler = crawler

    @classmethod
    def from_crawler(cls, crawler):
        return cls(crawler)

    def process_request(self, request):
        tracker = getattr(self.crawler.spider, "coverage", None)
        # Tools and tests that run another spider have no tracker: nothing to enforce.
        if tracker is None or tracker.admit(request.url, request.meta):
            return
        raise BudgetRefused(f"max_requests={tracker.max_requests} spent")
