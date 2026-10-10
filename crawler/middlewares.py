"""Downloader middlewares."""

import logging
from urllib.parse import urlparse

from scrapy.exceptions import IgnoreRequest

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
