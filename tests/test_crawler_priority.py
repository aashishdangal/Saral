"""Request priority: text before images, as ORDERING only (crawler/priority.py).

Offline. The autouse guard refuses sockets in this process; the end-to-end crawls run in a
subprocess (tests/crawl_harness.py) against a fake site on a reserved `.example` host.
"""

import json
import os
import socket
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
from scrapy.http import HtmlResponse, Request

os.environ.setdefault("CRAWLER_CONTACT", "test@example.com")

from crawler.crawl_report import COVERAGE_FILENAME, CoverageTracker
from crawler.priority import (
    DISCOVERY_PRIORITY,
    IMAGE_PRIORITY,
    PRIORITY_CLASSES,
    SERVICE_BOOST,
    looks_like_service_path,
    priority_class,
    request_priority,
)
from crawler.site_config import (
    DEFAULT_CRAWL_CONFIG_PATH,
    DEFAULT_DEPTH_LIMIT,
    DEFAULT_MAX_REQUESTS,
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


# --- classification ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://a.gov.np/", "text"),
        ("https://a.gov.np/ne/process/-4", "text"),
        ("https://a.gov.np/news/page.html", "text"),
        ("https://a.gov.np/x/y.pdf", "document"),
        ("https://a.gov.np/x/Y.PDF?download=1", "document"),
        ("https://a.gov.np/f.docx", "document"),
        ("https://a.gov.np/f.xlsx", "document"),
        ("https://a.gov.np/upload/images/Control_000733.jpg", "image"),
        ("https://a.gov.np/images/cache/940x-photo.jpeg", "image"),
        ("https://a.gov.np/p.PNG", "image"),
        ("https://a.gov.np/files/all.zip", "other"),
        ("https://a.gov.np/v.mp4", "other"),
        # An unknown extension is treated as a page: the early, safe mistake.
        ("https://a.gov.np/en/Aaomehelkuna.moha.gov.np", "text"),
        # moha.gov.np serves uploads as /assets/2/<name>.jpg/file (observed in the pilot).
        ("https://a.gov.np/assets/2/TONER_%E0%A4%B8.jpg/file", "image"),
        ("https://a.gov.np/assets/2/report.pdf/file", "document"),
        # No extension anywhere: cannot be told from a page before fetching.
        ("https://a.gov.np/assets/2/%E0%A4%B8%E0%A4%BE%E0%A4%B2", "text"),
    ],
)
def test_priority_class_from_the_url(url, expected):
    assert priority_class(url) == expected


# --- the ordering guarantee --------------------------------------------------------------


def test_images_sort_after_text_and_documents():
    page = request_priority("https://a.gov.np/about")
    pdf = request_priority("https://a.gov.np/x.pdf")
    image = request_priority("https://a.gov.np/x.jpg")
    assert page > image and pdf > image


def test_a_service_boost_can_never_lift_an_image_above_a_plain_page():
    # The boost is for ordering inside a class. If it could cross classes, a photo in /forms/
    # would outrank an unremarkable page, and "images last" would be false.
    boosted_image = request_priority("https://a.gov.np/forms/photo.jpg")
    plain_page = request_priority("https://a.gov.np/about")
    assert looks_like_service_path("https://a.gov.np/forms/photo.jpg")
    assert boosted_image > request_priority("https://a.gov.np/about/photo.jpg")  # boost works
    assert boosted_image < plain_page  # but cannot cross a class
    assert SERVICE_BOOST < abs(IMAGE_PRIORITY)


def test_discovery_requests_outrank_everything_a_link_can_get():
    best = max(
        request_priority(u)
        for u in ("https://a.gov.np/forms", "https://a.gov.np/f.pdf", "https://a.gov.np/x.jpg")
    )
    assert DISCOVERY_PRIORITY > best


@pytest.mark.parametrize(
    "url",
    [
        "https://a.gov.np/citizen-charter-3",
        "https://a.gov.np/en/services/passport",
        "https://a.gov.np/downloads",
        "https://a.gov.np/forms/pan",
        "https://a.gov.np/fee-scope-7",
        "https://a.gov.np/notices/2083",
        "https://a.gov.np/ne/%E0%A4%A8%E0%A4%BE%E0%A4%97%E0%A4%B0%E0%A4%BF%E0%A4%95-%E0%A4%AC%E0%A4%A1%E0%A4%BE%E0%A4%AA%E0%A4%A4%E0%A5%8D%E0%A4%B0",  # नागरिक-बडापत्र
        "https://a.gov.np/ne/%E0%A4%B8%E0%A5%87%E0%A4%B5%E0%A4%BE",  # सेवा
        "https://a.gov.np/ne/%E0%A4%AB%E0%A4%BE%E0%A4%B0%E0%A4%BE%E0%A4%AE",  # फाराम
        "https://a.gov.np/ne/%E0%A4%B6%E0%A5%81%E0%A4%B2%E0%A5%8D%E0%A4%95",  # शुल्क
    ],
)
def test_service_looking_paths_get_a_boost(url):
    assert looks_like_service_path(url)
    assert request_priority(url) == SERVICE_BOOST  # all of these are plain pages plus the boost


@pytest.mark.parametrize(
    "url",
    [
        "https://a.gov.np/information",  # contains "form" but is not a form
        "https://a.gov.np/platform/about",
        "https://a.gov.np/news/2083-05-01",
        "https://a.gov.np/",
    ],
)
def test_ordinary_paths_get_no_boost_and_are_not_demoted(url):
    assert not looks_like_service_path(url)
    assert request_priority(url) == 0  # same as any page: nothing is judged as non-content


# --- where it is applied -----------------------------------------------------------------


def spider_requests(links_html):
    spider = GovSiteSpider(domain="moha.gov.np")
    url = "https://moha.gov.np/"
    response = HtmlResponse(
        url,
        body=f"<html><body>{links_html}</body></html>".encode(),
        encoding="utf-8",
        request=Request(url),
    )
    return {r.url: r.priority for r in spider.parse(response) if isinstance(r, Request)}


def test_the_spider_gives_discovered_links_their_priority_and_drops_none():
    found = spider_requests(
        '<a href="/photo.jpg">p</a><a href="/about">a</a><a href="/f.pdf">f</a>'
        '<a href="/services">s</a><a href="/photo2.jpg">p2</a>'
    )
    assert len(found) == 5  # ordering only: every link is still requested
    assert found["https://moha.gov.np/about"] == 0
    assert found["https://moha.gov.np/f.pdf"] == 0
    assert found["https://moha.gov.np/services"] == SERVICE_BOOST
    assert found["https://moha.gov.np/photo.jpg"] == IMAGE_PRIORITY
    assert found["https://moha.gov.np/photo2.jpg"] == IMAGE_PRIORITY


def test_seeds_and_the_sitemap_outrank_discovered_links():
    spider = GovSiteSpider(domain="ird.gov.np")  # has sitemap = true
    seeds = spider.seed_requests()
    assert len(seeds) == 2
    assert {r.priority for r in seeds} == {DISCOVERY_PRIORITY}


# --- config: the new caps, and the passport pin -----------------------------------------


def test_new_defaults_for_unmeasured_sites():
    assert (DEFAULT_MAX_REQUESTS, DEFAULT_DEPTH_LIMIT) == (50_000, 15)
    assert load_crawl_config("moha.gov.np").depth_limit == 15
    # The wall that stopped moha was depth 5, with 12,661 URLs behind it: the default must clear it.
    assert DEFAULT_DEPTH_LIMIT > 5


def test_nepalpassport_still_resolves_to_its_measured_depth_5():
    assert load_crawl_config("nepalpassport.gov.np").depth_limit == 5
    assert GovSiteSpider(domain="nepalpassport.gov.np").config.depth_limit == 5


def test_the_passport_depth_is_pinned_in_the_toml_not_inherited_from_the_default():
    # If this relied on the default it would silently follow the next change to it.
    with DEFAULT_CRAWL_CONFIG_PATH.open("rb") as handle:
        sites = tomllib.load(handle)["sites"]
    assert sites["nepalpassport.gov.np"]["depth_limit"] == 5


def test_no_site_invents_a_seed_nobody_inspected():
    # Only the passport site has an inspected extra seed. Every other site is homepage-only (plus
    # the sitemap flag): a guessed /citizen-charter would be a made-up fact about a government site.
    for domain in known_domains():
        if domain != "nepalpassport.gov.np":
            assert load_crawl_config(domain).extra_seeds == (), domain


# --- the report: what the budget bought --------------------------------------------------


def test_class_counters_sum_to_the_existing_totals():
    t = CoverageTracker(domain="a.gov.np", host="a.gov.np", max_requests=4, config={})
    for u in ("https://a.gov.np/", "https://a.gov.np/f.pdf", "https://a.gov.np/p.jpg"):
        assert t.admit(u, {})
        t.record_response(200, "anchor", False, u)
    assert t.admit("https://a.gov.np/v.mp4", {})
    assert not t.admit("https://a.gov.np/q.jpg", {})  # refused: the budget of 4 is spent
    report = t.build_report("finished")
    classes = report["priority_classes"]
    assert set(classes) == set(PRIORITY_CLASSES)  # all four classes, always present
    assert classes["text"] == {"requests": 1, "fetched": 1, "refused": 0}
    assert classes["document"] == {"requests": 1, "fetched": 1, "refused": 0}
    assert classes["image"] == {"requests": 1, "fetched": 1, "refused": 1}
    assert classes["other"] == {"requests": 1, "fetched": 0, "refused": 0}
    sent = report["requests"]
    assert sum(c["requests"] for c in classes.values()) == sent["counted_against_budget"]
    assert sum(c["fetched"] for c in classes.values()) == report["pages_fetched"]
    assert sum(c["refused"] for c in classes.values()) == sent["refused_by_budget"]


def test_existing_report_fields_and_stopped_because_are_unchanged():
    t = CoverageTracker(domain="a.gov.np", host="a.gov.np", max_requests=1, config={})
    t.record_response(200, "seed", False)  # the old call shape still works
    t.admit("https://a.gov.np/a.jpg", {})
    t.admit("https://a.gov.np/b.jpg", {})
    report = t.build_report("finished")
    assert report["stopped_because"] == "budget_exhausted"
    for key in ("requests", "pages_fetched", "responses_by_status", "dropped", "failures", "seeds"):
        assert key in report


# --- a real crawl: ordering, not skipping ------------------------------------------------


def crawl(tmp_path, mode):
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
    report = json.loads((runs[0] / COVERAGE_FILENAME).read_text(encoding="utf-8"))
    lines = (runs[0] / "manifest.jsonl").read_text(encoding="utf-8").splitlines()
    # Manifest order is fetch order; keep only the path of each URL.
    order = [json.loads(line)["url"].split("fixture-site.example", 1)[1] or "/" for line in lines]
    return done, report, order


def test_images_are_fetched_last_but_still_fetched_when_budget_remains(tmp_path):
    done, report, order = crawl(tmp_path, "mixed")
    assert done.returncode == 0
    # Every link was fetched: nothing was skipped.
    assert sorted(order) == sorted(["/", "/a.jpg", "/b.png", "/p1", "/p2", "/doc.pdf", "/p3"])
    # Both images came out of the queue after every page and the PDF, although the homepage
    # listed them first.
    assert set(order[-2:]) == {"/a.jpg", "/b.png"}
    assert report["budget_exhausted"] is False
    assert report["priority_classes"]["image"] == {"requests": 2, "fetched": 2, "refused": 0}
    assert report["priority_classes"]["text"]["fetched"] == 4  # home + 3 pages
    assert report["priority_classes"]["document"]["fetched"] == 1


def test_when_the_budget_is_short_the_images_are_what_goes_unfetched(tmp_path):
    done, report, order = crawl(tmp_path, "tight")
    assert done.returncode == 0
    assert sorted(order) == sorted(["/", "/p1", "/p2", "/doc.pdf", "/p3"])
    assert report["stopped_because"] == "budget_exhausted"
    classes = report["priority_classes"]
    assert classes["image"] == {"requests": 0, "fetched": 0, "refused": 2}
    assert classes["text"]["refused"] == 0 and classes["document"]["refused"] == 0
