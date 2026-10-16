"""Request budget and coverage report tests.

Offline: the autouse guard refuses sockets in this process, and the end-to-end crawls run in a
subprocess (tests/crawl_harness.py) whose download handler is a fake and whose host is a reserved
`.example` name.
"""

import json
import logging
import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest
from scrapy.http import HtmlResponse, Request
from twisted.python.failure import Failure

os.environ.setdefault("CRAWLER_CONTACT", "test@example.com")

from crawler.crawl_report import COVERAGE_FILENAME, BudgetRefused, CoverageTracker
from crawler.middlewares import BudgetGate
from crawler.site_config import (
    DEFAULT_MAX_REQUESTS,
    CrawlConfigError,
    crawl_config_from_dict,
    known_domains,
    load_crawl_config,
)
from crawler.spiders.gov_site import GovSiteSpider

REPO = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("test tried to open a network connection")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)


def tracker(budget=3, **kwargs):
    return CoverageTracker(
        domain="a.gov.np", host="a.gov.np", max_requests=budget, config={}, **kwargs
    )


def fetch(t, n, start=0):
    """Ask to send n distinct fresh page requests; returns how many were admitted."""
    return sum(t.admit(f"https://a.gov.np/p{start + i}", {}) for i in range(n))


# --- config ------------------------------------------------------------------------------


def test_default_budget_is_50000_and_every_site_has_one():
    # CHOSEN, NOT MEASURED (2026-10-13): ~3.5x the ~14,000 URLs known for moha, the biggest site
    # measured. At Crawl-delay 10 that is ~139 hours, which is why runs must be resumable.
    assert DEFAULT_MAX_REQUESTS == 50_000
    for domain in known_domains():
        assert load_crawl_config(domain).max_requests == 50_000, domain


def test_a_site_can_set_its_own_budget():
    config = crawl_config_from_dict("a.gov.np", {"host": "a.gov.np", "max_requests": 40})
    assert config.max_requests == 40


@pytest.mark.parametrize("bad", [0, -5, "100", True, 1.5, None])
def test_bad_budget_is_rejected(bad):
    with pytest.raises(CrawlConfigError) as info:
        crawl_config_from_dict("a.gov.np", {"host": "a.gov.np", "max_requests": bad})
    assert "max_requests" in str(info.value)


# --- the budget: stops queueing ----------------------------------------------------------


def test_budget_stops_new_requests_and_counts_the_refused():
    t = tracker(budget=3)
    assert fetch(t, 10) == 3
    assert (t.requests_counted, t.refused_by_budget) == (3, 7)
    assert len(t.refused_sample) <= 10  # evidence, not an unbounded list


def test_robots_txt_is_never_refused_or_counted():
    t = tracker(budget=1)
    assert fetch(t, 1) == 1
    assert t.admit("https://a.gov.np/robots.txt", {}) is True
    assert (t.requests_counted, t.robots_requests) == (1, 1)


def test_in_flight_retries_and_redirects_finish_after_the_budget():
    t = tracker(budget=1)
    assert fetch(t, 1) == 1
    assert t.admit("https://a.gov.np/p0", {"retry_times": 1}) is True
    assert t.admit("https://a.gov.np/moved", {"redirect_urls": ["https://a.gov.np/p0"]}) is True
    assert t.refused_by_budget == 0
    assert t.admit("https://a.gov.np/fresh", {}) is False  # but a fresh request is refused


def test_gate_raises_budget_refused_and_not_a_plain_failure():
    class Crawler:
        spider = type("S", (), {"coverage": tracker(budget=1)})()

    gate = BudgetGate(Crawler)
    gate.process_request(Request("https://a.gov.np/one"))
    with pytest.raises(BudgetRefused):
        gate.process_request(Request("https://a.gov.np/two"))


def test_gate_does_nothing_for_a_spider_without_a_tracker():
    class Crawler:
        spider = object()

    BudgetGate(Crawler).process_request(Request("https://a.gov.np/x"))


# --- the honesty requirement -------------------------------------------------------------


def answered(t):
    t.record_response(200, "seed", False)
    return t


def test_budget_exhausted_is_true_when_something_was_refused():
    t = answered(tracker(budget=3))
    fetch(t, 4)
    report = t.build_report("finished")
    assert report["budget_exhausted"] is True
    assert report["stopped_because"] == "budget_exhausted"
    assert report["requests"]["refused_by_budget"] == 1
    assert report["max_requests"] == 3


def test_spending_exactly_the_budget_with_nothing_left_is_not_exhaustion():
    # The opposite direction: 3 requests allowed, exactly 3 wanted. Nothing was refused, so we
    # must not claim we stopped early.
    t = answered(tracker(budget=3))
    t.record_discovery(["anchor"] * 3, followed=3)  # the seed linked to the three pages fetched
    fetch(t, 3)
    report = t.build_report("finished")
    assert report["requests"]["counted_against_budget"] == 3 == report["max_requests"]
    assert report["budget_exhausted"] is False
    assert report["stopped_because"] == "nothing_left_to_fetch"


def test_no_seed_answered_is_an_outage_not_empty_coverage():
    t = tracker(budget=3)
    t.begin(seeds_total=1)
    t.record_failure("TimeoutError", "https://a.gov.np/")
    report = t.build_report("finished")
    assert report["outage"] is True and report["seed_answered"] is False
    assert report["stopped_because"] == "outage"
    assert report["pages_fetched"] == 0
    assert report["failures"]["by_reason"] == {"TimeoutError": 1}
    assert report["budget_exhausted"] is False
    assert "never be read as 'no content'" in report["schema_notes"]["outage"]


def test_an_http_error_from_the_seed_is_still_an_answer_but_the_status_is_kept():
    t = tracker()
    t.record_response(503, "seed", False)
    report = t.build_report("finished")
    assert report["outage"] is False
    assert report["seeds"]["statuses"] == {"503": 1}  # a reader can still see it was a 503


def test_an_interrupted_run_never_claims_the_frontier_ran_dry():
    t = answered(tracker(budget=100))
    report = t.build_report("shutdown")
    assert report["stopped_because"] == "interrupted"
    assert report["budget_exhausted"] is False


def test_unavailable_scrapy_stats_are_null_not_zero():
    report = answered(tracker()).build_report("finished", stats=None)
    assert report["dropped"] == {"by_depth": None, "offsite": None, "already_seen": None}


def test_dropped_counts_come_from_scrapy_stats():
    class Stats:
        def get_value(self, name, default=0):
            return {
                "depth/request_ignored_count": 4,
                "offsite/filtered": 5,
                "dupefilter/filtered": 6,
            }.get(name, default)

    dropped = answered(tracker()).build_report("finished", Stats())["dropped"]
    assert dropped == {"by_depth": 4, "offsite": 5, "already_seen": 6}


def test_soft_200_and_status_counts_are_recorded():
    t = tracker()
    t.record_response(200, "seed", True)
    t.record_response(404, "anchor", False)
    report = t.build_report("finished")
    assert report["soft_200"] == 1 and report["pages_fetched"] == 2
    assert report["responses_by_status"] == {"200": 1, "404": 1}


# --- the file ----------------------------------------------------------------------------


def test_report_is_written_beside_the_manifest_as_sorted_utf8_json(tmp_path):
    t = answered(tracker(run_dir=tmp_path))
    t.record_failure("IgnoreRequest: Forbidden by robots.txt", "https://a.gov.np/नेपाल")
    target = t.write("finished")
    assert target == tmp_path / COVERAGE_FILENAME
    text = target.read_text(encoding="utf-8")
    assert "नेपाल" in text  # not \u-escaped
    data = json.loads(text)
    assert list(data) == sorted(data)
    assert list(data["requests"]) == sorted(data["requests"])
    assert not list(tmp_path.glob("*.part"))


def test_report_without_a_run_directory_writes_nothing():
    assert answered(tracker()).write("finished") is None


# --- the spider --------------------------------------------------------------------------


def failure_for(exc, url):
    failure = Failure(exc)
    failure.request = Request(url)
    return failure


def test_budget_refusal_is_not_counted_as_a_failure():
    spider = GovSiteSpider(domain="dotm.gov.np")
    spider.on_error(failure_for(BudgetRefused("spent"), "https://dotm.gov.np/x"))
    assert spider.failed_urls == []
    assert spider.coverage.failures_by_reason == {}


def test_a_real_failure_is_counted_with_its_reason():
    spider = GovSiteSpider(domain="dotm.gov.np")
    spider.on_error(failure_for(TimeoutError("slow"), "https://dotm.gov.np/x"))
    assert spider.failed_urls == ["https://dotm.gov.np/x"]
    assert spider.coverage.failures_by_reason == {"TimeoutError": 1}


def test_spider_reaches_the_tracker_with_its_configured_budget():
    spider = GovSiteSpider(domain="dotm.gov.np")
    assert spider.coverage.max_requests == load_crawl_config("dotm.gov.np").max_requests
    assert spider.coverage.config["host"] == "dotm.gov.np"


def test_a_parsed_seed_page_counts_as_an_answered_seed():
    spider = GovSiteSpider(domain="dotm.gov.np")
    url = "https://dotm.gov.np/"
    response = HtmlResponse(url, body=b"<html></html>", encoding="utf-8", request=Request(url))
    list(spider.parse(response))
    assert spider.seeds_answered == 1 and spider.coverage.pages_fetched == 1


def test_closing_an_outage_writes_it_to_the_report_as_well_as_the_log(tmp_path, caplog):
    spider = GovSiteSpider(domain="dotm.gov.np")
    spider.coverage.run_dir = tmp_path
    with caplog.at_level(logging.ERROR):
        spider.closed("finished")
    assert "NO SEED ANSWERED" in caplog.text  # the existing log line survives
    data = json.loads((tmp_path / COVERAGE_FILENAME).read_text(encoding="utf-8"))
    assert data["outage"] is True and data["stopped_because"] == "outage"


def test_closing_at_the_budget_logs_it_and_writes_it(tmp_path, caplog):
    spider = GovSiteSpider(domain="dotm.gov.np")
    spider.coverage.run_dir = tmp_path
    spider.coverage.max_requests = 1
    spider.coverage.record_response(200, "seed", False)
    fetch(spider.coverage, 2)
    with caplog.at_level(logging.ERROR):
        spider.closed("finished")
    assert "STOPPED AT BUDGET" in caplog.text and "not 'there was nothing left" in caplog.text
    data = json.loads((tmp_path / COVERAGE_FILENAME).read_text(encoding="utf-8"))
    assert data["budget_exhausted"] is True


def test_closing_a_hand_built_spider_without_a_run_directory_does_not_crash():
    GovSiteSpider(domain="dotm.gov.np").closed("finished")


# --- a real crawl, end to end (subprocess, fake site) -------------------------------------


def crawl(tmp_path, mode):
    """Run the harness; returns (completed process, coverage dict, manifest rows)."""
    done = subprocess.run(
        [sys.executable, str(REPO / "tests" / "crawl_harness.py"), str(tmp_path), mode],
        check=False,  # the return code is asserted by each test
        cwd=REPO,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )
    runs = list((tmp_path / "fixture-site.example").glob("*"))
    assert len(runs) == 1, done.stderr[-2000:]
    coverage = json.loads((runs[0] / COVERAGE_FILENAME).read_text(encoding="utf-8"))
    manifest = (runs[0] / "manifest.jsonl").read_text(encoding="utf-8").splitlines()
    return done, coverage, manifest


def test_crawl_that_hits_the_budget_closes_cleanly_and_says_so(tmp_path):
    done, report, manifest = crawl(tmp_path, "many")
    assert done.returncode == 0 and "finish_reason=finished" in done.stdout
    assert "Traceback" not in done.stderr
    assert "BUDGET REACHED" in done.stderr
    assert report["budget_exhausted"] is True and report["stopped_because"] == "budget_exhausted"
    assert report["max_requests"] == 5
    assert report["requests"]["counted_against_budget"] == 5 == len(manifest)
    assert report["requests"]["refused_by_budget"] > 0
    assert report["failures"]["total"] == 0  # refusals are not failures
    assert report["dropped"]["already_seen"] > 0  # duplicate "/" links: filtered, not refused
    assert report["started_at"] and report["ended_at"]


def test_crawl_that_runs_out_of_links_is_not_reported_as_exhausted(tmp_path):
    # Budget is exactly the number of pages the fake site has (home + 3).
    done, report, manifest = crawl(tmp_path, "exact")
    assert done.returncode == 0
    assert report["requests"]["counted_against_budget"] == report["max_requests"] == 4
    assert len(manifest) == 4
    assert report["budget_exhausted"] is False
    assert report["stopped_because"] == "nothing_left_to_fetch"
    assert "BUDGET REACHED" not in done.stderr


def test_crawl_where_the_site_never_answers_is_recorded_as_an_outage(tmp_path):
    done, report, manifest = crawl(tmp_path, "down")
    assert done.returncode == 0  # an outage closes the run normally; the report says what it was
    assert manifest == []
    assert report["outage"] is True and report["stopped_because"] == "outage"
    assert report["seed_answered"] is False and report["pages_fetched"] == 0
    assert report["failures"]["total"] > 0
    assert "NO SEED ANSWERED" in done.stderr


# --- "we never found a frontier" is not "we fetched everything" -----------------------------
# nepal.gov.np (2026-10-13): one 9.7 KB Next.js shell page, a payload that carries no links, and a
# report that said nothing_left_to_fetch with zero failures. Every field true, the impression false.


def test_a_seed_that_answers_but_yields_no_followable_link_is_not_nothing_left_to_fetch():
    t = answered(tracker())
    # One page searched: it had a payload (3 chunks, 500 chars) and one anchor, but that anchor
    # was offsite, so nothing was followable.
    t.record_discovery(["anchor"], followed=0, payload_chunks=["a" * 200, "b" * 200, "c" * 100])
    report = t.build_report("finished")
    assert report["stopped_because"] == "no_links_discovered"
    assert report["stopped_because"] != "nothing_left_to_fetch"
    # The existing fields keep their meaning: this is not an outage and not a budget stop.
    assert report["outage"] is False and report["seed_answered"] is True
    assert report["budget_exhausted"] is False
    assert report["schema_version"] == 1
    # The evidence, so the verdict can be audited: the payload existed but produced no links.
    assert report["discovery"] == {
        "documents_scanned": 1,
        "links_found": {
            "total": 1,
            "by_source": {"payload": 0, "anchor": 1, "iframe": 0, "document": 0, "sitemap": 0},
        },
        "links_followed": 0,
        # This call passed no rejected URLs, so the block exists and is all zeros (not null).
        "rejected_by_host_policy": {
            "total": 0,
            "documents": 0,
            "by_host": [],
            "hosts_total": 0,
            "sample": [],
            "document_sample": [],
        },
        "payload": {"pages_with_payload": 1, "chunks": 3, "decoded_chars": 500},
    }
    assert "no_links_discovered" in report["schema_notes"]


def test_a_seed_that_answered_without_any_page_to_scan_is_also_not_a_finished_crawl():
    # A 503 homepage is an HTTP answer (not an outage) and is never searched for links. Reporting
    # it as nothing_left_to_fetch would be the same false "covered"; the evidence shows why.
    t = tracker()
    t.record_response(503, "seed", False)
    report = t.build_report("finished")
    assert report["stopped_because"] == "no_links_discovered"
    assert report["discovery"]["documents_scanned"] == 0
    assert report["seeds"]["statuses"] == {"503": 1}


def test_following_even_one_link_keeps_the_old_verdict():
    t = answered(tracker())
    t.record_discovery(["payload", "anchor"], followed=1)
    assert t.build_report("finished")["stopped_because"] == "nothing_left_to_fetch"


def test_the_other_verdicts_outrank_no_links_discovered():
    outage = tracker()
    outage.record_failure("TimeoutError", "https://a.gov.np/")
    assert outage.build_report("finished")["stopped_because"] == "outage"
    interrupted = answered(tracker())
    assert interrupted.build_report("shutdown")["stopped_because"] == "interrupted"
    refused = answered(tracker(budget=1))
    fetch(refused, 2)
    assert refused.build_report("finished")["stopped_because"] == "budget_exhausted"


def test_a_resumed_segment_with_no_new_links_does_not_claim_no_frontier():
    # On a resume the counters cover only the tail of the crawl; "the tail found nothing new" is
    # how a resume normally ends. The verdict stays what it was before this signal existed.
    t = answered(tracker())
    t.resume = {"segment": 2}
    assert t.build_report("finished")["stopped_because"] == "nothing_left_to_fetch"


def test_a_snapshot_never_carries_the_no_links_verdict():
    t = answered(tracker())
    report = t.build_report(None, in_progress=True)
    assert report["stopped_because"] == "running"
    assert report["discovery"]["links_followed"] == 0  # a fact so far, not a verdict


def _parse(spider, body: bytes, url="https://dotm.gov.np/"):
    response = HtmlResponse(url, body=body, encoding="utf-8", request=Request(url))
    return list(spider.parse(response))


def test_the_spider_counts_what_discovery_found_before_the_host_policy():
    spider = GovSiteSpider(domain="dotm.gov.np")
    out = _parse(
        spider,
        b'<a href="/services">s</a><a href="https://elsewhere.example/">x</a>'
        b'<iframe src="/charter.pdf"></iframe>'
        b'<script>self.__next_f.push([1,"hello"])</script>',
    )
    found = spider.coverage.links_found
    # anchor: /services + the offsite one; iframe: /charter.pdf. Two survive the host policy.
    assert (found["anchor"], found["iframe"], found["payload"]) == (2, 1, 0)
    assert spider.coverage.links_followed == 2
    assert spider.coverage.documents_scanned == 1
    assert (spider.coverage.payload_pages, spider.coverage.payload_chars) == (1, 5)
    assert sum(1 for item in out if isinstance(item, Request)) == 2


def test_closing_with_no_links_discovered_says_so_loudly_and_writes_it(tmp_path, caplog):
    spider = GovSiteSpider(domain="dotm.gov.np")
    spider.coverage.run_dir = tmp_path
    _parse(spider, b'<html><script>self.__next_f.push([1,"abc"])</script></html>')
    with caplog.at_level(logging.ERROR):
        spider.closed("finished")
    assert "NO LINKS DISCOVERED for dotm.gov.np" in caplog.text
    assert "needs its own discovery work" in caplog.text
    assert "NO SEED ANSWERED" not in caplog.text
    data = json.loads((tmp_path / COVERAGE_FILENAME).read_text(encoding="utf-8"))
    assert data["stopped_because"] == "no_links_discovered"
    assert data["discovery"]["payload"]["decoded_chars"] == 3


def test_closing_a_normal_crawl_does_not_shout_about_links(tmp_path, caplog):
    spider = GovSiteSpider(domain="dotm.gov.np")
    spider.coverage.run_dir = tmp_path
    _parse(spider, b'<a href="/services">s</a>')
    with caplog.at_level(logging.ERROR):
        spider.closed("finished")
    assert "NO LINKS DISCOVERED" not in caplog.text


def test_crawl_whose_homepage_has_no_followable_links_is_reported_as_such(tmp_path):
    done, report, manifest = crawl(tmp_path, "empty")
    assert done.returncode == 0 and "Traceback" not in done.stderr
    assert len(manifest) == 1
    assert report["stopped_because"] == "no_links_discovered"
    assert report["stopped_because"] != "nothing_left_to_fetch"
    assert report["seed_answered"] is True and report["outage"] is False
    assert report["discovery"]["links_found"]["total"] == 0
    assert report["discovery"]["links_followed"] == 0
    assert report["discovery"]["payload"]["pages_with_payload"] == 0
    assert "NO LINKS DISCOVERED for fixture-site.example" in done.stderr
    assert "needs its own discovery work" in done.stderr


def test_crawl_of_a_shell_page_with_a_payload_but_no_links_shows_the_payload_as_evidence(tmp_path):
    # The nepal.gov.np diagnosis: the payload exists, it just produced nothing.
    done, report, _manifest = crawl(tmp_path, "shell")
    assert report["stopped_because"] == "no_links_discovered"
    discovery = report["discovery"]
    assert discovery["payload"] == {"pages_with_payload": 1, "chunks": 1, "decoded_chars": 40}
    assert discovery["links_found"]["by_source"]["payload"] == 0
    assert discovery["links_found"]["by_source"]["anchor"] == 1  # the offsite one
    assert discovery["links_followed"] == 0
    assert "NO LINKS DISCOVERED" in done.stderr


def test_crawl_that_genuinely_exhausts_its_frontier_still_says_nothing_left_to_fetch(tmp_path):
    # The new signal must not swallow the old one.
    done, report, _manifest = crawl(tmp_path, "exact")
    assert report["stopped_because"] == "nothing_left_to_fetch"
    assert report["discovery"]["links_followed"] >= 3
    assert "NO LINKS DISCOVERED" not in done.stderr


# --- the host policy's discards are counted, attributed and reported ---------------------------
# donidcr.gov.np (4,016 links) and dotm.gov.np (1,413) finished "cleanly" with zero PDFs: their
# files sit on a shared CDN that was not in asset_hosts, and `dropped.offsite` read 0 because the
# spider filters hosts before it yields a request. The CDN below is that host.

CDN = "giwmscdnone.gov.np"
CDN_TWO = "giwmscdntwo.gov.np"
# The eight sites on the shared CMS that uploads its documents to the CDN. Started as the two where
# the CDN was OBSERVED in stored pages (2026-10-13); widened to all eight on 2026-10-16, when the
# other six were crawled for the first time and discarded every document link they found
# (dofe 179, ocr 102, nepalconsular 13, customs 10, ird 5, mofa 2).
CDN_SITES = {
    "donidcr.gov.np", "dotm.gov.np", "ird.gov.np", "ocr.gov.np",
    "dofe.gov.np", "mofa.gov.np", "nepalconsular.gov.np", "customs.gov.np",
    # Added 2026-10-16 with the same CMS signature. The key is set before their document links have
    # been observed, because omitting it loses every PDF while the run still looks clean, and
    # including it wrongly costs nothing. See the CDN note in crawler/sites.toml.
    "moest.gov.np", "mowcsc.gov.np", "opmcm.gov.np",
}
# A site on a different stack, so it is the control for "not every site gets the CDN".
NON_CDN_SITE = "moha.gov.np"


def _cdn_page(count: int = 3) -> bytes:
    pdfs = "".join(f'<a href="https://{CDN}/uploads/form{i}.pdf">f</a>' for i in range(count))
    return (
        f'<a href="/services">s</a>{pdfs}<a href="https://{CDN}/index.html">cdn page</a>'
        '<a href="https://www.facebook.com/dept">fb</a>'
    ).encode()


def _requested(spider, body: bytes, url: str) -> list[str]:
    return [r.url for r in _parse(spider, body, url) if isinstance(r, Request)]


def _requested_sitemap(spider, body: bytes, url: str) -> list[str]:
    """The URLs parse_sitemap would request. A sitemap is XML, not HtmlResponse."""
    from scrapy.http import XmlResponse

    response = XmlResponse(url, body=body, encoding="utf-8", request=Request(url))
    return [r.url for r in spider.parse_sitemap(response) if isinstance(r, Request)]


def test_a_rejected_host_is_counted_and_attributed_not_silently_dropped():
    # moha.gov.np has no asset host, so the CDN is just another outside host to it.
    spider = GovSiteSpider(domain="moha.gov.np")
    followed = _requested(spider, _cdn_page(3), "https://moha.gov.np/")
    assert followed == ["https://moha.gov.np/services"]  # nothing on the CDN was requested
    c = spider.coverage
    # Each PDF is found twice (as a "document" and as an anchor); the cdn html page and
    # facebook once each. Finds, not unique URLs, like links_found. Documents count once per PDF.
    assert (c.rejected_total, c.rejected_documents) == (8, 3)
    assert c.rejected_by_host == {CDN: 7, "www.facebook.com": 1}
    assert c.rejected_documents_by_host == {CDN: 3}
    # The discard is fully explained: found - followed == rejected, so no find is unaccounted for.
    assert sum(c.links_found.values()) - c.links_followed == c.rejected_total
    block = c.build_report("finished")["discovery"]["rejected_by_host_policy"]
    assert block["total"] == 8 and block["documents"] == 3 and block["hosts_total"] == 2
    assert block["by_host"][0] == {"host": CDN, "links": 7, "documents": 3}  # busiest first
    assert block["document_sample"][0] == {
        "url": f"https://{CDN}/uploads/form0.pdf",
        "source": "document",
        "host": CDN,
    }


def test_sitemap_rejections_are_counted_too():
    spider = GovSiteSpider(domain="moha.gov.np")
    sitemap = (
        b'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        b"<url><loc>https://moha.gov.np/a</loc></url>"
        b"<url><loc>https://other.example/b.pdf</loc></url></urlset>"
    )
    url = "https://moha.gov.np/sitemap.xml"
    response = HtmlResponse(url, body=sitemap, encoding="utf-8", request=Request(url))
    list(spider.parse_sitemap(response))
    c = spider.coverage
    assert c.rejected_by_host == {"other.example": 1} and c.rejected_documents == 1
    assert sum(c.links_found.values()) - c.links_followed == c.rejected_total == 1


def test_rejected_samples_and_host_list_are_bounded():
    from crawler.crawl_report import (
        MAX_TRACKED_HOSTS,
        OTHER_HOSTS,
        REJECTED_HOSTS_REPORTED,
        SAMPLE_LIMIT,
    )

    t = tracker()
    for i in range(MAX_TRACKED_HOSTS + 50):
        t.record_rejected(f"https://h{i}.example/x.pdf", "document")
    block = t.build_report(None, in_progress=True)["discovery"]["rejected_by_host_policy"]
    assert block["total"] == MAX_TRACKED_HOSTS + 50  # every find is still counted
    assert block["hosts_total"] == MAX_TRACKED_HOSTS + 1  # ... but hosts are pooled past the cap
    assert len(block["by_host"]) == REJECTED_HOSTS_REPORTED
    assert len(block["sample"]) == len(block["document_sample"]) == SAMPLE_LIMIT
    assert t.rejected_by_host[OTHER_HOSTS] == 50


def test_a_snapshot_carries_the_rejected_hosts_too():
    spider = GovSiteSpider(domain="moha.gov.np")
    _parse(spider, _cdn_page(2), "https://moha.gov.np/")
    snap = spider.coverage.build_report(None, in_progress=True)
    assert snap["stopped_because"] == "running"
    assert snap["discovery"]["rejected_by_host_policy"]["documents"] == 2


def test_the_cdn_is_an_asset_host_for_exactly_the_cms_sites():
    for domain in known_domains():
        hosts = load_crawl_config(domain).asset_hosts
        assert (CDN in hosts) == (domain in CDN_SITES), domain
    for domain in CDN_SITES:
        config = load_crawl_config(domain)
        assert CDN in config.asset_hosts
        assert CDN_TWO in config.asset_hosts  # the CMS's second CDN host
        # Documents only: neither CDN is ever crawled as a site.
        assert CDN not in config.crawlable_hosts
        assert CDN_TWO not in config.crawlable_hosts
    assert CDN not in load_crawl_config(NON_CDN_SITE).asset_hosts


def test_nepalpassport_keeps_its_measured_depth_limit():
    assert load_crawl_config("nepalpassport.gov.np").depth_limit == 5


def test_a_cdn_document_is_followed_for_the_sites_that_list_it_and_not_for_others():
    page = _cdn_page(2)
    for domain in sorted(CDN_SITES):
        spider = GovSiteSpider(domain=domain)
        urls = _requested(spider, page, f"https://{domain}/")
        # Both PDFs are followed; the CDN's HTML page is not (documents only); and no rejected
        # link is a document any more.
        assert f"https://{CDN}/uploads/form0.pdf" in urls, domain
        assert f"https://{CDN}/uploads/form1.pdf" in urls, domain
        assert f"https://{CDN}/index.html" not in urls, domain
        assert spider.coverage.rejected_documents == 0, domain
    # A site on another stack must still reject the CDN's documents rather than fetch them.
    other = GovSiteSpider(domain=NON_CDN_SITE)
    assert not [u for u in _requested(other, page, f"https://{NON_CDN_SITE}/") if CDN in u]
    assert other.coverage.rejected_documents == 2


def test_a_cdn_response_yields_no_links_even_for_a_site_that_lists_it():
    spider = GovSiteSpider(domain="dotm.gov.np")
    # A soft-200: the CDN answers a .pdf URL with HTML. It is stored but never walked.
    out = _parse(spider, b'<a href="/more">m</a>', f"https://{CDN}/uploads/form0.pdf")
    assert [r for r in out if isinstance(r, Request)] == []


def test_closing_loudly_names_the_rejected_host_when_documents_were_thrown_away(tmp_path, caplog):
    from crawler.site_config import REJECTED_DOCUMENTS_ALERT

    spider = GovSiteSpider(domain="moha.gov.np")
    spider.coverage.run_dir = tmp_path
    answered(spider.coverage)  # a seed answered, so this is not an outage
    _parse(spider, _cdn_page(REJECTED_DOCUMENTS_ALERT), "https://moha.gov.np/")
    with caplog.at_level(logging.ERROR):
        spider.closed("finished")
    assert "DOCUMENT LINKS DISCARDED for moha.gov.np" in caplog.text
    assert f"{CDN} ({REJECTED_DOCUMENTS_ALERT})" in caplog.text
    assert "NOT ONE document was fetched" in caplog.text  # nothing was fetched from allowed hosts
    assert "asset_hosts" in caplog.text
    data = json.loads((tmp_path / COVERAGE_FILENAME).read_text(encoding="utf-8"))
    assert data["stopped_because"] == "nothing_left_to_fetch"  # the verdicts keep their meaning
    assert data["discovery"]["rejected_by_host_policy"]["by_host"][0]["host"] == CDN


def test_closing_says_when_some_documents_were_fetched_anyway(tmp_path, caplog):
    from crawler.site_config import REJECTED_DOCUMENTS_ALERT

    spider = GovSiteSpider(domain="moha.gov.np")
    spider.coverage.run_dir = tmp_path
    answered(spider.coverage)  # a seed answered, so this is not an outage
    _parse(spider, _cdn_page(REJECTED_DOCUMENTS_ALERT), "https://moha.gov.np/")
    spider.coverage.admit("https://moha.gov.np/a.pdf", {})
    spider.coverage.record_response(200, "document", False, "https://moha.gov.np/a.pdf")
    with caplog.at_level(logging.ERROR):
        spider.closed("finished")
    assert "DOCUMENT LINKS DISCARDED" in caplog.text
    assert "NOT ONE document" not in caplog.text
    assert "1 document(s) were fetched" in caplog.text


def test_closing_does_not_shout_about_ordinary_outside_links(tmp_path, caplog):
    # Every site links Facebook and a few other agencies' PDFs; that must not look like a defect.
    spider = GovSiteSpider(domain="moha.gov.np")
    spider.coverage.run_dir = tmp_path
    answered(spider.coverage)  # a seed answered, so this is not an outage
    _parse(spider, _cdn_page(2), "https://moha.gov.np/")
    with caplog.at_level(logging.INFO):
        spider.closed("finished")
    assert "DOCUMENT LINKS DISCARDED" not in caplog.text
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert "Host policy rejected" in caplog.text and CDN in caplog.text  # still visible, quietly


# ------------------------------------------------- every frontier entry point normalises


def test_sitemap_urls_are_normalised_like_anchors(tmp_path):
    """The regression this pins.

    The URL rewrites were first applied only in the anchor/document/payload loop, leaving the
    sitemap path untouched. opmcm.gov.np's sitemap lists www.opmcm.gov.np URLs, so on the
    2026-10-16T131102Z run it was fetched 696 times as opmcm.gov.np and 632 as www.opmcm.gov.np --
    two throttle buckets against a declared Crawl-delay of 10s, and 527 pages fetched twice.
    """
    spider = GovSiteSpider(domain="opmcm.gov.np")
    body = (
        b'<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        b"<url><loc>https://www.opmcm.gov.np/page-one</loc></url>"
        b"<url><loc>http://opmcm.gov.np/page-two</loc></url>"
        b"</urlset>"
    )
    requested = _requested_sitemap(spider, body, "https://opmcm.gov.np/sitemap.xml")
    assert "https://opmcm.gov.np/page-one" in requested, "www. must be canonicalised"
    assert not any(u.startswith("https://www.") for u in requested), requested
    assert "https://opmcm.gov.np/page-two" in requested, "http must be upgraded"
    assert not any(u.startswith("http://") for u in requested), requested


def test_the_normaliser_applies_every_rule_in_one_place():
    # A new frontier entry point must not be able to skip a rule, so the rules live together.
    spider = GovSiteSpider(domain="nepalpolice.gov.np")
    assert spider._normalise("https://www.nepalpolice.gov.np/x#frag") == (
        "https://nepalpolice.gov.np/x")
    assert spider._normalise("https://yukti@nepalpolice.gov.np/") == (
        "https://nepalpolice.gov.np/")
    assert spider._normalise("http://nepalpolice.gov.np/y") == "https://nepalpolice.gov.np/y"


def test_the_normaliser_redirects_the_dead_cdn_mirror():
    spider = GovSiteSpider(domain="ocr.gov.np")
    assert spider._normalise("https://giwmscdntwo.gov.np/media/files/a.pdf") == (
        "https://giwmscdnone.gov.np/media/files/a.pdf")


def test_the_normaliser_leaves_a_third_party_url_alone():
    spider = GovSiteSpider(domain="ocr.gov.np")
    for url in ("https://www.facebook.com/x", "http://example.com/y"):
        assert spider._normalise(url) == url
