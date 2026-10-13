"""Runs a REAL Scrapy crawl against a fake in-memory site. Not a test module: pytest runs it as a
subprocess (tests/test_crawler_budget.py), because Twisted's reactor can start once per process.

    python tests/crawl_harness.py <raw_dir> <many|exact|down|mixed|tight|hang|oversize|resumable|empty|shell|revive> [run [reconstruct]]

Nothing here touches the network: the https/http download handlers are replaced by FakeHandler,
the host is under the reserved `.example` TLD, and DNS lookups are made to raise as a second
guard. The real engine, scheduler, dupefilter, depth limit, robots middleware, BudgetGate,
storage pipeline and spider.closed() all run, which is the point: "the run still closes cleanly"
cannot be shown by calling methods by hand.
"""

import asyncio
import functools
import os
import socket
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
os.environ["CRAWLER_CONTACT"] = "test@example.com"

HOST = "fixture-site.example"
PAGES = 3  # /p1../p3 under the homepage in "exact"; 30 in "many"
MODE = sys.argv[2] if len(sys.argv) > 2 else "many"
# Optional: the name of a run to resume (-a resume=<run>), as the real command line would.
RESUME = sys.argv[3] if len(sys.argv) > 3 else None
# Optional 4th argument "reconstruct": argv[3] names a run that was HARD-KILLED, to be continued
# with -a reconstruct_from= (a frontier rebuilt from its stored pages) rather than -a resume=.
RECONSTRUCT = len(sys.argv) > 4 and sys.argv[4] == "reconstruct"
os.environ["SARAL_RAW_DIR"] = sys.argv[1]
# Crawl state (JOBDIR) goes beside the fake raw tree, not next to it: by default it would land in the
# shared parent directory, where unrelated tests started in the same second would collide.
os.environ["SARAL_STATE_DIR"] = str(Path(sys.argv[1]) / "_state")


# "mixed" / "tight": the homepage lists two IMAGES first, then three pages and a PDF. If order did
# not matter the images would be fetched first; with priority they must come last, and with a
# budget too small for everything it is the images that go unfetched, never a page.
MIXED_FILES = {"/a.jpg": "image/jpeg", "/b.png": "image/png", "/doc.pdf": "application/pdf"}
MIXED_HOME_LINKS = "".join(
    f'<a href="{p}">{p}</a>' for p in ("/a.jpg", "/b.png", "/p1", "/p2", "/doc.pdf", "/p3")
)


# "resumable": a site of 10 pages. A first run is asked to stop cleanly after 4 pages, as Ctrl-C
# would; a second run, given the first one's name, must fetch the other pages into the same run.
RESUMABLE_PAGES = 10
RESUMABLE_STOP_AFTER = 4
# "revive": a plain 3-page site that never stalls or stops early, used as the SECOND process after a
# "hang" crawl was killed (same pages as "hang": the homepage and /p1../p3).
# "oversize": the homepage links two files Scrapy would refuse for their size, then a normal page.
OVERSIZE_HOME_LINKS = '<a href="/big.pdf">big</a><a href="/huge.pdf">huge</a><a href="/p1">p1</a>'


# "empty" / "shell": the homepage answers 200 but there is nothing to follow. "empty" is a bare page;
# "shell" is the nepal.gov.np case: a Next.js shell whose flight payload exists (so it is not a page
# with no payload) but carries no menu data, with only an asset href and an offsite anchor. The
# payload text is made up; nothing is copied from a real site.
SHELL_PAYLOAD = "x" * 40
SHELL_BODY = (
    '<html><head><link rel="stylesheet" href="/_next/static/app.css"></head><body>'
    '<a href="https://elsewhere.example/">elsewhere</a>'
    f'<script>self.__next_f.push([1,"{SHELL_PAYLOAD}"])</script></body></html>'
)


def _no_dns(*args, **kwargs):
    raise AssertionError("harness tried to resolve a host name")


socket.getaddrinfo = _no_dns
socket.create_connection = _no_dns

from scrapy.core.downloader.handlers.base import BaseDownloadHandler
from scrapy.crawler import CrawlerProcess
from scrapy.exceptions import DownloadCancelledError
from scrapy.http import HtmlResponse, Response, TextResponse
from scrapy.settings import Settings
from scrapy.utils._download_handlers import get_maxsize_msg

from crawler.site_config import CrawlConfig


class FakeHandler(BaseDownloadHandler):
    served = 0  # pages answered so far (mode "hang" only)

    async def download_request(self, request):
        path = request.url.split(HOST, 1)[1] or "/"
        if path == "/robots.txt":
            return TextResponse(request.url, status=404, body=b"", encoding="utf-8")
        if MODE == "down":
            raise TimeoutError("fake outage")
        if MODE == "hang":
            # "hang": three pages answer, then the crawl stalls on the fourth request forever, so
            # a test can SIGKILL the process mid-flight (spider.closed() must never get to run).
            # Counted rather than keyed on a path: with one request at a time, which link goes
            # first is the scheduler's business, not the test's.
            FakeHandler.served += 1
            if FakeHandler.served > 3:
                await asyncio.sleep(3600)
        if MODE == "oversize" and path in ("/big.pdf", "/huge.pdf"):
            # Raise exactly what Scrapy's own HTTP handler raises, built with Scrapy's own message
            # function (scrapy/core/downloader/handlers/http11.py, _base_streaming.py). /big.pdf
            # announces its size (Content-Length); /huge.pdf is cut off while streaming.
            limit = self.crawler.settings.getint("DOWNLOAD_MAXSIZE")
            declared = path == "/big.pdf"
            size = 200 * 1024 * 1024 if declared else limit + 4096
            raise DownloadCancelledError(get_maxsize_msg(size, limit, request, expected=declared))
        if path in MIXED_FILES:
            return Response(
                request.url, body=b"fake-bytes", headers={"Content-Type": MIXED_FILES[path]}
            )
        if path == "/" and MODE in ("empty", "shell"):
            body = SHELL_BODY if MODE == "shell" else "<html><body>nothing here</body></html>"
            return HtmlResponse(
                request.url,
                body=body.encode(),
                encoding="utf-8",
                headers={"Content-Type": "text/html; charset=utf-8"},
            )
        count = 30 if MODE == "many" else RESUMABLE_PAGES if MODE == "resumable" else PAGES
        if path == "/" and MODE in ("mixed", "tight"):
            links = MIXED_HOME_LINKS
        elif path == "/" and MODE == "oversize":
            links = OVERSIZE_HOME_LINKS
        elif path == "/":
            links = "".join(f'<a href="/p{i}">p{i}</a>' for i in range(1, count + 1))
        else:
            links = '<a href="/">home</a>'  # a duplicate: must be filtered, never refused
        return HtmlResponse(
            request.url,
            body=f"<html><body>{path}{links}</body></html>".encode(),
            encoding="utf-8",
            headers={"Content-Type": "text/html; charset=utf-8"},
        )


def main() -> int:
    budget = 5 if MODE == "many" else 100
    if MODE == "exact":
        budget = PAGES + 1  # the homepage plus every page it links to, and not one more
    if MODE == "tight":
        budget = 1 + 4  # the homepage plus the 3 pages and the PDF: no room for the 2 images
    config = CrawlConfig(domain=HOST, host=HOST, max_requests=budget)

    from crawler.crawl_report import CoverageTracker
    from crawler.spiders import gov_site

    gov_site.load_crawl_config = lambda domain: config
    if MODE == "hang":
        # Snapshot every 2nd response instead of every 25th: three pages are all this site has.
        gov_site.CoverageTracker = functools.partial(CoverageTracker, snapshot_every_responses=2)

    settings = Settings()
    settings.setmodule("crawler.settings", priority="project")
    settings.setdict(
        {
            "DOWNLOAD_HANDLERS": {"https": f"{__name__}.FakeHandler"},
            # "cmdline" outranks the spider's own delay, so the test does not sleep 2 s a page.
            "DOWNLOAD_DELAY": 0,
            "AUTOTHROTTLE_ENABLED": False,
            "LOG_LEVEL": "INFO",
            # Both extensions open a listening port on localhost; a test has no use for either.
            "TELNETCONSOLE_ENABLED": False,
            "REMOTE_CONTROL_ENABLED": False,
        },
        priority="cmdline",
    )
    if MODE == "resumable" and not RESUME:
        # A graceful stop (reason "closespider_pagecount"): the same clean close Ctrl-C produces.
        settings.set("CLOSESPIDER_PAGECOUNT", RESUMABLE_STOP_AFTER, priority="cmdline")
    process = CrawlerProcess(settings, install_root_handler=True)
    crawler = process.create_crawler(gov_site.GovSiteSpider)
    if RECONSTRUCT:
        process.crawl(crawler, domain=HOST, reconstruct_from=RESUME)
    else:
        process.crawl(crawler, domain=HOST, resume=RESUME)
    process.start()
    reason = crawler.stats.get_value("finish_reason")
    print(f"finish_reason={reason}")
    # Facts the tests assert on: the settings that actually reached Scrapy, and whether requests
    # really went through the pickling disk queue.
    print(f"download_maxsize={crawler.settings.getint('DOWNLOAD_MAXSIZE')}")
    print(f"download_warnsize={crawler.settings.getint('DOWNLOAD_WARNSIZE')}")
    print(f"jobdir={crawler.settings.get('JOBDIR')}")
    print(f"enqueued_disk={crawler.stats.get_value('scheduler/enqueued/disk', 0)}")
    print(f"enqueued_memory={crawler.stats.get_value('scheduler/enqueued/memory', 0)}")
    print(f"unserializable={crawler.stats.get_value('scheduler/unserializable', 0)}")
    return 0 if reason == "finished" else 3


if __name__ == "__main__":
    sys.exit(main())
