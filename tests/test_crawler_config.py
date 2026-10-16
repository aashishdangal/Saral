"""Config-driven spider tests. Offline: nothing here may open a socket (see the autouse guard)."""

import hashlib
import json
import logging
import os
import socket

import pytest
from scrapy.crawler import Crawler
from scrapy.http import HtmlResponse, Request, Response
from scrapy.settings import Settings

os.environ.setdefault("CRAWLER_CONTACT", "test@example.com")

from crawler import replay
from crawler.items import RawResponse
from crawler.pipelines import is_soft_200
from crawler.site_config import (
    DEFAULT_DOWNLOAD_DELAY,
    CrawlConfigError,
    crawl_config_from_dict,
    known_domains,
    load_crawl_config,
)
from crawler.spiders.gov_site import (
    GovSiteSpider,
    apply_site_settings,
    build_ca_bundle,
    sitemap_locations,
)
from crawler.spiders.passports import PassportsSpider

PHASE_1 = {
    "nepalpassport.gov.np",
    "donidcr.gov.np",
    "dotm.gov.np",
    "ird.gov.np",
    "moha.gov.np",
    "ocr.gov.np",
    "dofe.gov.np",
    "immigration.gov.np",
    "mofa.gov.np",
    "nepalconsular.gov.np",
    "nepalpolice.gov.np",
    "election.gov.np",
    "ssf.gov.np",
    "customs.gov.np",
    # Added 2026-10-16 (developer's decision) after nepal.gov.np proved uncrawlable without a
    # rendered browser. nepal.gov.np was itself removed from the set later the same day, so
    # Phase 1 is 17 sites.
    "moest.gov.np",
    "mowcsc.gov.np",
    "opmcm.gov.np",
}
# docs/crawl-targets.md finding 1: these declare "Crawl-delay: 10" and Scrapy ignores it.
CRAWL_DELAY_10 = {
    "donidcr.gov.np",
    "dotm.gov.np",
    "ird.gov.np",
    "ocr.gov.np",
    "dofe.gov.np",
    "mofa.gov.np",
    "nepalconsular.gov.np",
    "customs.gov.np",
    # Added 2026-10-16. mowcsc and opmcm declare Crawl-delay: 10 in their own robots.txt; moest's
    # robots.txt could not be read (connection reset, as its homepage's first https attempt also
    # was), so its 10 s is CHOSEN to match its CMS siblings rather than measured. All three serve a
    # real /sitemap.xml sitemapindex.
    "moest.gov.np",
    "mowcsc.gov.np",
    "opmcm.gov.np",
}


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    # A test that reaches a government server by accident would be a real-world side effect.
    def refuse(*args, **kwargs):
        raise AssertionError("test tried to open a network connection")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)


# --- loader ------------------------------------------------------------------------------


def test_all_phase_1_sites_are_configured():
    assert set(known_domains()) == PHASE_1


def test_each_site_hosts_itself():
    for domain in PHASE_1:
        assert load_crawl_config(domain).host == domain


def test_passport_config_carries_what_the_old_spider_hardcoded():
    config = load_crawl_config("nepalpassport.gov.np")
    assert config.extra_seeds == ("https://nepalpassport.gov.np/en",)
    assert config.asset_hosts == ("verification1.nepalpassport.gov.np",)
    assert (config.download_delay, config.depth_limit, config.sitemap) == (2.0, 5, False)


def test_crawl_delay_sites_keep_their_ten_seconds():
    for domain in PHASE_1:
        expected = 10.0 if domain in CRAWL_DELAY_10 else DEFAULT_DOWNLOAD_DELAY
        assert load_crawl_config(domain).download_delay == expected, domain


def test_no_invented_seed_paths():
    # Only a site someone has actually opened may carry extra seeds. Homepage seeding is honest.
    for domain in PHASE_1 - {"nepalpassport.gov.np"}:
        assert load_crawl_config(domain).extra_seeds == (), domain


def test_sitemap_only_where_recon_saw_a_real_one():
    # Recon: the eight CMS sites serve a sitemap index; moha/ssf/nepalpolice/nepal.gov.np return
    # 404 and nepalpassport answers with the homepage.
    with_sitemap = {d for d in PHASE_1 if load_crawl_config(d).sitemap}
    assert with_sitemap == CRAWL_DELAY_10


def test_tls_sites_name_an_intermediate_bundle():
    for domain in ("immigration.gov.np", "election.gov.np"):
        assert load_crawl_config(domain).extra_ca_bundle == f"crawler/certs/{domain}.pem"
    assert load_crawl_config("ird.gov.np").extra_ca_bundle is None


def test_unknown_domain_error_lists_known_sites():
    with pytest.raises(CrawlConfigError) as info:
        load_crawl_config("not-configured.gov.np")
    assert "ird.gov.np" in str(info.value)


@pytest.mark.parametrize(
    ("data", "fragment"),
    [
        ({}, "host"),
        ({"host": "a.gov.np", "asset_host": ["b.gov.np"]}, "asset_host"),  # typo'd key
        # There is no way to switch TLS verification off, so asking is an unknown key.
        ({"host": "a.gov.np", "verify_tls": False}, "verify_tls"),
        ({"host": "https://a.gov.np"}, "bare lowercase hostname"),
        ({"host": "A.gov.np"}, "bare lowercase hostname"),
        ({"host": "a.gov.np", "download_delay": 1.0}, "floor"),
        ({"host": "a.gov.np", "download_delay": True}, "number"),
        ({"host": "a.gov.np", "depth_limit": 0}, "depth_limit"),
        ({"host": "a.gov.np", "sitemap": "yes"}, "sitemap"),
        ({"host": "a.gov.np", "extra_seeds": ["http://a.gov.np/x"]}, "https"),
        ({"host": "a.gov.np", "extra_seeds": ["https://other.gov.np/x"]}, "extra seed"),
        ({"host": "a.gov.np", "asset_hosts": ["a.gov.np"]}, "overlap"),
        ({"host": "a.gov.np", "extra_ca_bundle": "x.txt"}, ".pem"),
    ],
)
def test_bad_config_is_rejected_with_a_message(data, fragment):
    with pytest.raises(CrawlConfigError) as info:
        crawl_config_from_dict("a.gov.np", data)
    assert fragment in str(info.value)


def test_slower_than_the_floor_is_allowed():
    assert (
        crawl_config_from_dict(
            "a.gov.np", {"host": "a.gov.np", "download_delay": 10}
        ).download_delay
        == 10.0
    )


# --- spider wiring -----------------------------------------------------------------------


def test_spider_needs_a_domain():
    with pytest.raises(CrawlConfigError) as info:
        GovSiteSpider()
    assert "-a domain=" in str(info.value)


def test_unknown_domain_does_not_crawl_anything_else():
    with pytest.raises(CrawlConfigError):
        GovSiteSpider(domain="typo.gov.np")


def test_homepage_is_the_only_seed_for_an_unseen_site():
    spider = GovSiteSpider(domain="moha.gov.np")
    assert [r.url for r in spider.seed_requests()] == ["https://moha.gov.np/"]
    assert spider.domain == "moha.gov.np"
    assert spider.allowed_domains == ["moha.gov.np"]


def test_sitemap_seed_follows_the_homepage():
    urls = [r.url for r in GovSiteSpider(domain="ird.gov.np").seed_requests()]
    assert urls == ["https://ird.gov.np/", "https://ird.gov.np/sitemap.xml"]


def test_passports_alias_is_the_passport_config():
    spider = PassportsSpider()
    assert spider.name == "passports" and spider.domain == "nepalpassport.gov.np"
    assert [r.url for r in spider.seed_requests()] == [
        "https://nepalpassport.gov.np/",
        "https://nepalpassport.gov.np/en",
    ]
    assert spider.allowed_domains == ["nepalpassport.gov.np"]  # asset host is already a subdomain


def _page(spider, url, body):
    response = HtmlResponse(url, body=body.encode(), encoding="utf-8", request=Request(url))
    return list(spider.parse(response))


def test_other_subdomains_are_skipped_but_the_page_is_recorded():
    spider = GovSiteSpider(domain="dotm.gov.np")
    out = _page(
        spider,
        "https://dotm.gov.np/",
        '<a href="https://applydl.dotm.gov.np/x">apply</a><a href="/license">l</a>'
        '<a href="https://evil.example/">e</a>',
    )
    assert isinstance(out[0], RawResponse)
    assert [r.url for r in out[1:]] == ["https://dotm.gov.np/license"]


def test_configured_asset_host_serves_documents_only():
    spider = GovSiteSpider(domain="nepalpassport.gov.np")
    page = (
        '<a href="https://verification1.nepalpassport.gov.np/a.pdf">pdf</a>'
        '<a href="https://verification1.nepalpassport.gov.np/page">page</a>'
    )
    # The pdf is found twice (as a document and as an anchor); Scrapy's dupefilter drops the copy.
    urls = {r.url for r in _page(spider, "https://nepalpassport.gov.np/", page)[1:]}
    assert urls == {"https://verification1.nepalpassport.gov.np/a.pdf"}
    # The same markup on a site with no asset host follows neither.
    assert _page(GovSiteSpider(domain="moha.gov.np"), "https://moha.gov.np/", page)[1:] == []


def test_allowed_extra_host_is_crawled_like_the_main_one():
    config = crawl_config_from_dict("a.gov.np", {"host": "a.gov.np", "allowed_hosts": ["b.gov.np"]})
    spider = GovSiteSpider(domain="moha.gov.np")
    spider.config = config
    out = _page(spider, "https://a.gov.np/", '<a href="https://b.gov.np/p">b</a>')
    assert [r.url for r in out[1:]] == ["https://b.gov.np/p"]


# --- settings the spider applies ---------------------------------------------------------


def test_apply_site_settings_sets_delay_and_depth():
    settings = Settings({"DOWNLOAD_DELAY": 2.0})
    apply_site_settings(settings, load_crawl_config("ird.gov.np"))
    assert settings.getfloat("DOWNLOAD_DELAY") == 10.0
    assert settings.getint("DEPTH_LIMIT") == 15  # ird is unmeasured: the default


def test_from_crawler_applies_them_before_settings_freeze(tmp_path, monkeypatch):
    # from_crawler now also creates this run's JOBDIR; keep it out of the real data/ tree.
    monkeypatch.setenv("SARAL_RAW_DIR", str(tmp_path / "raw"))
    monkeypatch.setenv("SARAL_STATE_DIR", str(tmp_path / "state"))
    crawler = Crawler(GovSiteSpider, Settings())
    GovSiteSpider.from_crawler(crawler, domain="dotm.gov.np")
    assert crawler.settings.getfloat("DOWNLOAD_DELAY") == 10.0
    assert not crawler.settings.frozen


def test_tls_site_fails_closed_without_its_intermediate(monkeypatch):
    # immigration.gov.np and election.gov.np now HAVE their intermediates (crawler/certs/), so this
    # uses a site whose configured bundle does not exist: the rule under test is "no file, no
    # crawl, and verification is never skipped", not a fact about those two sites.
    monkeypatch.setenv("SSL_CERT_FILE", "unchanged")
    monkeypatch.setattr(
        "crawler.spiders.gov_site.load_crawl_config",
        lambda domain: crawl_config_from_dict(
            domain,
            {"host": domain, "extra_ca_bundle": "crawler/certs/not-fetched-yet.gov.np.pem"},
        ),
    )
    crawler = Crawler(GovSiteSpider, Settings())
    with pytest.raises(CrawlConfigError) as info:
        GovSiteSpider.from_crawler(crawler, domain="immigration.gov.np")
    assert "verification is not skipped" in str(info.value).lower()
    assert os.environ["SSL_CERT_FILE"] == "unchanged"


# --- per-site CA bundle ------------------------------------------------------------------

FAKE_PEM = "-----BEGIN CERTIFICATE-----\nAAAA\n-----END CERTIFICATE-----\n"


@pytest.fixture
def fake_repo(tmp_path, monkeypatch):
    monkeypatch.setattr("tempfile.gettempdir", lambda: str(tmp_path / "tmp"))
    root = tmp_path / "repo"
    (root / "crawler" / "certs").mkdir(parents=True)
    return root


def test_ca_bundle_is_certifi_plus_the_intermediate(fake_repo):
    import certifi

    (fake_repo / "crawler" / "certs" / "x.gov.np.pem").write_text(FAKE_PEM, encoding="utf-8")
    target = build_ca_bundle("crawler/certs/x.gov.np.pem", "x.gov.np", repo_root=fake_repo)
    text = target.read_text(encoding="utf-8")
    roots = open(certifi.where(), encoding="utf-8").read().rstrip()  # noqa: SIM115
    assert text.startswith(roots)
    assert text.rstrip().endswith("-----END CERTIFICATE-----")
    assert "AAAA" in text


def test_ca_bundle_missing_file_says_what_to_do(fake_repo):
    with pytest.raises(CrawlConfigError) as info:
        build_ca_bundle("crawler/certs/x.gov.np.pem", "x.gov.np", repo_root=fake_repo)
    assert "does not exist" in str(info.value)


@pytest.mark.parametrize(
    ("content", "fragment"),
    [
        ("not a certificate", "no PEM certificate"),
        (FAKE_PEM + "-----BEGIN PRIVATE KEY-----\nzz\n-----END PRIVATE KEY-----\n", "private key"),
    ],
)
def test_ca_bundle_rejects_bad_files(fake_repo, content, fragment):
    (fake_repo / "crawler" / "certs" / "x.gov.np.pem").write_text(content, encoding="utf-8")
    with pytest.raises(CrawlConfigError) as info:
        build_ca_bundle("crawler/certs/x.gov.np.pem", "x.gov.np", repo_root=fake_repo)
    assert fragment in str(info.value)


def test_ca_bundle_path_cannot_leave_the_repo(fake_repo):
    with pytest.raises(CrawlConfigError):
        build_ca_bundle("../outside.pem", "x.gov.np", repo_root=fake_repo)


# --- sitemap -----------------------------------------------------------------------------

URLSET = b"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url><loc>https://ird.gov.np/a</loc></url>
  <url><loc>https://ird.gov.np/files/b.pdf</loc></url>
  <url><loc>https://elsewhere.example/c</loc></url>
  <url><loc>https://online.ird.gov.np/d</loc></url>
</urlset>"""
INDEX = b"""<?xml version="1.0" encoding="UTF-8"?>
<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <sitemap><loc>https://ird.gov.np/sitemap-one.xml</loc></sitemap>
</sitemapindex>"""
HOMEPAGE_HTML = (
    b"<!DOCTYPE html><html><head><title>Home</title></head><body><a href='/x'>x</a></body></html>"
)


def test_sitemap_locations_recognises_real_sitemaps():
    assert sitemap_locations(URLSET)[0] == "urlset"
    assert sitemap_locations(INDEX) == ("sitemapindex", ["https://ird.gov.np/sitemap-one.xml"])


@pytest.mark.parametrize("body", [HOMEPAGE_HTML, b"", b"\x00\x01 not xml", b"<rss></rss>"])
def test_sitemap_locations_rejects_everything_else(body):
    # The first case is the real failure mode: HTTP 200 with the homepage at /sitemap.xml.
    assert sitemap_locations(body) == (None, [])


def _sitemap_response(body, content_type="application/xml", status=200):
    url = "https://ird.gov.np/sitemap.xml"
    return Response(
        url, body=body, status=status, headers={"Content-Type": content_type}, request=Request(url)
    )


def test_urlset_yields_page_requests_on_crawlable_hosts_only():
    spider = GovSiteSpider(domain="ird.gov.np")
    out = list(spider.parse_sitemap(_sitemap_response(URLSET)))
    assert isinstance(out[0], RawResponse)
    requests = out[1:]
    assert [r.url for r in requests] == ["https://ird.gov.np/a", "https://ird.gov.np/files/b.pdf"]
    assert all(r.callback == spider.parse for r in requests)
    assert requests[0].meta["discovered_via"] == "sitemap"
    assert requests[0].meta["title_hint"] is None


def test_index_yields_sitemap_requests():
    spider = GovSiteSpider(domain="ird.gov.np")
    (_, child) = list(spider.parse_sitemap(_sitemap_response(INDEX)))
    assert child.callback == spider.parse_sitemap


def test_soft_200_sitemap_is_stored_flagged_and_ignored():
    spider = GovSiteSpider(domain="ird.gov.np")
    response = _sitemap_response(HOMEPAGE_HTML, content_type="text/html; charset=utf-8")
    out = list(spider.parse_sitemap(response))
    assert len(out) == 1 and isinstance(out[0], RawResponse)
    assert is_soft_200(out[0]["final_url"], out[0]["content_type"])


def test_missing_sitemap_is_stored_but_not_parsed():
    spider = GovSiteSpider(domain="ird.gov.np")
    out = list(spider.parse_sitemap(_sitemap_response(URLSET, status=404)))
    assert len(out) == 1 and out[0]["status"] == 404


# --- outages are not "no content" --------------------------------------------------------


def test_closing_with_no_answer_says_it_was_an_outage(caplog):
    spider = GovSiteSpider(domain="dotm.gov.np")
    with caplog.at_level(logging.ERROR):
        spider.closed("finished")
    assert "NO SEED ANSWERED" in caplog.text
    assert "says nothing about its content" in caplog.text


def test_closing_after_an_answer_and_a_failure_reports_incomplete(caplog):
    spider = GovSiteSpider(domain="dotm.gov.np")
    _page(spider, "https://dotm.gov.np/", "<html></html>")
    spider.failed_urls.append("https://dotm.gov.np/slow")
    with caplog.at_level(logging.ERROR):
        spider.closed("finished")
    assert "NO SEED ANSWERED" not in caplog.text
    assert "CRAWL INCOMPLETE" in caplog.text and "https://dotm.gov.np/slow" in caplog.text


# --- replay ------------------------------------------------------------------------------


def _write_run(run_dir, pages):
    """pages: list of dicts with url, body (bytes) and optional manifest overrides."""
    run_dir.mkdir(parents=True)
    lines = []
    for page in pages:
        body = page["body"]
        name = hashlib.sha256(body).hexdigest() + ".html"
        (run_dir / name).write_bytes(body)
        row = {
            "url": page["url"],
            "final_url": page["url"],
            "redirect_urls": [],
            "status": 200,
            "content_type": "text/html; charset=utf-8",
            "content_encoding": None,
            "stored_file": name,
            "depth": 0,
            "referer": None,
            "title_hint": None,
            "discovered_via": "seed",
            "discovered_language": None,
        }
        row.update(page.get("row", {}))
        lines.append(json.dumps(row, ensure_ascii=False))
    (run_dir / "manifest.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")


HOME = "https://moha.gov.np/"
HOME_BODY = b'<html><a href="/forms">\xe0\xa4\xab\xe0\xa4\xbe\xe0\xa4\xb0\xe0\xa4\xae</a></html>'
FORMS_ROW = {
    "depth": 1,
    "referer": HOME,
    "title_hint": "फारम",
    "discovered_via": "anchor",
    "discovered_language": "ne",
}


def test_replay_of_a_matching_run_is_identical(tmp_path):
    _write_run(
        tmp_path / "run",
        [
            {"url": HOME, "body": HOME_BODY},
            {"url": "https://moha.gov.np/forms", "body": b"<html></html>", "row": FORMS_ROW},
        ],
    )
    report = replay.replay(GovSiteSpider(domain="moha.gov.np"), tmp_path / "run")
    assert report.identical
    assert report.enqueued == [HOME, "https://moha.gov.np/forms"]


def test_replay_reports_each_kind_of_difference(tmp_path):
    wrong_title = {**FORMS_ROW, "title_hint": "something else"}
    _write_run(
        tmp_path / "run",
        [
            {"url": HOME, "body": HOME_BODY},
            {"url": "https://moha.gov.np/forms", "body": b"<html></html>", "row": wrong_title},
            # Fetched in the manifest, but no stored page links to it.
            {"url": "https://moha.gov.np/unlinked", "body": b"<html>u</html>", "row": FORMS_ROW},
        ],
    )
    report = replay.replay(GovSiteSpider(domain="moha.gov.np"), tmp_path / "run")
    assert not report.identical
    assert report.not_predicted == ["https://moha.gov.np/unlinked"]
    assert len(report.field_differences) == 1 and "title_hint" in report.field_differences[0]


def test_replay_reports_a_requested_url_that_was_never_fetched(tmp_path):
    _write_run(tmp_path / "run", [{"url": HOME, "body": HOME_BODY}])
    report = replay.replay(GovSiteSpider(domain="moha.gov.np"), tmp_path / "run")
    assert report.never_fetched == ["https://moha.gov.np/forms"]


# ------------------------------------------------- www.<host> is the same site as <host>


def test_crawlable_hosts_includes_the_www_variant():
    # Measured 2026-10-16: nepalpolice.gov.np threw away 5 document links to
    # www.nepalpolice.gov.np, i.e. links to itself, while still reporting a clean finish.
    config = crawl_config_from_dict("example.gov.np", {"host": "example.gov.np"})
    assert config.crawlable_hosts == frozenset({"example.gov.np", "www.example.gov.np"})


def test_the_www_variant_is_added_alongside_allowed_hosts():
    config = crawl_config_from_dict(
        "example.gov.np",
        {"host": "example.gov.np", "allowed_hosts": ["other.example.gov.np"]},
    )
    assert config.crawlable_hosts == frozenset({
        "example.gov.np", "www.example.gov.np", "other.example.gov.np",
    })


def test_a_host_that_is_already_www_gains_no_second_prefix():
    config = crawl_config_from_dict("www.example.gov.np", {"host": "www.example.gov.np"})
    assert config.crawlable_hosts == frozenset({"www.example.gov.np"})
    assert not any(h.startswith("www.www.") for h in config.crawlable_hosts)


def test_other_subdomains_are_still_not_crawlable():
    # The whole point of the host policy: a portal subdomain is a separate system.
    config = crawl_config_from_dict("example.gov.np", {"host": "example.gov.np"})
    assert "apply.example.gov.np" not in config.crawlable_hosts
