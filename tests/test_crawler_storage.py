"""Crawler storage tests. No network and no real crawl: responses and items are built by hand."""

import hashlib
import importlib
import json
import os
from datetime import UTC, datetime

import pytest
from scrapy.exceptions import IgnoreRequest
from scrapy.http import HtmlResponse, Request, Response

# crawler.settings builds the User-Agent at import time and (deliberately) refuses to import
# without a contact, so give it a fake one before importing. setdefault keeps any real value.
# (There is no autouse load_dotenv patch: settings calls load_dotenv() at import, so patching
# it afterwards would be a no-op.)
os.environ.setdefault("CRAWLER_CONTACT", "test@example.com")

from crawler import settings
from crawler.items import RawResponse
from crawler.middlewares import FailedRobotsBlocker, RecordContentEncoding
from crawler.pipelines import (
    RawStorePipeline,
    extension_for,
    is_soft_200,
    raw_root,
    run_dir_name,
)
from crawler.settings import CrawlerConfigError, build_user_agent
from crawler.site_config import load_crawl_config
from crawler.spiders.passports import PassportsSpider, language_for

HOME = "https://nepalpassport.gov.np/en"


def test_user_agent_contains_contact():
    ua = build_user_agent("me@example.com")
    assert ua == "SaralBot/0.1 (+https://github.com/aashishdangal/Saral; contact: me@example.com)"


@pytest.mark.parametrize("contact", [None, "", "   "])
def test_user_agent_requires_contact(contact):
    with pytest.raises(CrawlerConfigError) as info:
        build_user_agent(contact)
    assert "CRAWLER_CONTACT" in str(info.value)


@pytest.mark.parametrize(
    ("content_type", "ext"),
    [
        ("text/html", ".html"),
        ("application/xhtml+xml", ".html"),
        ("application/pdf", ".pdf"),
        ("application/xml", ".xml"),
        ("text/xml", ".xml"),
        ("text/plain", ".txt"),
        ("application/json", ".json"),
        ("application/msword", ".doc"),
        (
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            ".docx",
        ),
        ("application/vnd.ms-excel", ".xls"),
        (
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            ".xlsx",
        ),
        ("text/html; charset=utf-8", ".html"),
        ("image/png", ".bin"),
        ("", ".bin"),
    ],
)
def test_extension_for(content_type, ext):
    assert extension_for(content_type) == ext


def test_run_dir_name_is_windows_safe():
    name = run_dir_name(datetime(2026, 10, 10, 8, 5, 3, tzinfo=UTC))
    assert name == "2026-10-10T080503Z"
    assert ":" not in name and name.endswith("Z")


def test_is_soft_200():
    assert is_soft_200("https://x.gov.np/robots.txt", "text/html; charset=utf-8")
    assert is_soft_200("https://x.gov.np/sitemap.xml", "text/html")
    assert not is_soft_200("https://x.gov.np/services", "text/html")
    assert not is_soft_200("https://x.gov.np/form.pdf", "application/pdf")
    # Office documents: HTML back for a .doc/.xlsx URL is a soft 200; the real file is not.
    assert is_soft_200("https://x.gov.np/form.docx", "text/html")
    assert is_soft_200("https://x.gov.np/fees.XLSX", "text/html")
    assert not is_soft_200("https://x.gov.np/form.doc", "application/msword")


def test_per_site_delay_comes_from_the_crawl_config():
    # Delays moved from settings.CRAWL_DELAYS into crawler/sites.toml; same values.
    assert load_crawl_config("ird.gov.np").download_delay == 10.0
    assert load_crawl_config("nepalpassport.gov.np").download_delay == 2.0
    assert settings.DEFAULT_DELAY == 2.0


def test_delay_has_no_jitter():
    # Jitter would make a 2 s delay as short as 1 s, below our politeness floor.
    assert settings.DOWNLOAD_DELAY_JITTER == 0


def test_tls_verification_is_on():
    # Scrapy's own default is False; we cite what we fetch, so it must be verified.
    assert settings.DOWNLOAD_VERIFY_CERTIFICATES is True


def test_cookies_are_disabled():
    # The site's NEXT_LOCALE=en cookie would otherwise redirect every Nepali URL to English.
    assert settings.COOKIES_ENABLED is False


def test_ca_bundle_is_configured():
    assert os.path.isfile(os.environ["SSL_CERT_FILE"])


def test_preset_ca_bundle_is_not_overwritten(monkeypatch):
    monkeypatch.setenv("SSL_CERT_FILE", "dummy-bundle.pem")
    importlib.reload(settings)
    try:
        assert os.environ["SSL_CERT_FILE"] == "dummy-bundle.pem"
    finally:
        # Restore the real bundle first, then reload so module state matches the environment.
        monkeypatch.undo()
        importlib.reload(settings)


def test_raw_root_default_is_anchored_to_repo(monkeypatch):
    monkeypatch.delenv("SARAL_RAW_DIR", raising=False)
    assert raw_root().is_absolute()
    assert raw_root().parts[-2:] == ("data", "raw")


# --- spider -----------------------------------------------------------------------------


def _response(body: bytes, headers=None, status=200, url=HOME, meta=None, cls=HtmlResponse):
    request = Request(url, meta=meta or {})
    return cls(
        url,
        body=body,
        status=status,
        headers=headers or {},
        request=request,
        **({"encoding": "utf-8"} if cls is HtmlResponse else {}),
    )


def _parse(response):
    return list(PassportsSpider().parse(response))


def test_redirected_response_records_original_url_and_chain():
    chain = ["https://nepalpassport.gov.np/old", "https://nepalpassport.gov.np/mid"]
    response = _response(
        b"<p>x</p>",
        headers={"Content-Type": "text/html"},
        url="https://nepalpassport.gov.np/new",
        meta={"redirect_urls": chain},
    )
    item = _parse(response)[0]
    assert item["url"] == chain[0]
    assert item["final_url"] == "https://nepalpassport.gov.np/new"
    assert item["redirect_urls"] == chain


@pytest.mark.parametrize(
    ("url", "language"),
    [
        ("https://nepalpassport.gov.np/", "ne"),
        ("https://nepalpassport.gov.np/en", "en"),
        ("https://nepalpassport.gov.np/en/process/process-26", "en"),
        ("https://nepalpassport.gov.np/process/process-26", "ne"),
        # Starts with the letters "en" but is not the locale segment.
        ("https://nepalpassport.gov.np/english-form", "ne"),
    ],
)
def test_language_for(url, language):
    assert language_for(url) == language


def test_item_language_comes_from_final_url():
    # A bare-path request that redirected into /en (as the NEXT_LOCALE cookie used to cause)
    # is an English page, whatever was asked for.
    request = Request("https://nepalpassport.gov.np/suggestion-form")
    response = HtmlResponse(
        "https://nepalpassport.gov.np/en/suggestion-form",
        body=b"<p>x</p>",
        headers={"Content-Type": "text/html"},
        request=request,
        encoding="utf-8",
    )
    assert _parse(response)[0]["language"] == "en"


def test_404_yields_item_but_no_links():
    response = _response(b'<a href="/a">a</a>', headers={"Content-Type": "text/html"}, status=404)
    out = _parse(response)
    assert len(out) == 1 and out[0]["status"] == 404


def test_pdf_yields_one_item_and_no_requests():
    # A bare Response (not HtmlResponse) is what Scrapy builds for a PDF.
    response = _response(
        b'%PDF-1.4 <a href="/a">', headers={"Content-Type": "application/pdf"}, cls=Response
    )
    out = _parse(response)
    assert len(out) == 1 and isinstance(out[0], RawResponse)


def test_html_without_content_type_is_stored_as_html_and_followed():
    out = _parse(_response(b'<html><a href="/a">a</a></html>'))
    assert out[0]["content_type"] == "text/html"
    assert extension_for(out[0]["content_type"]) == ".html"
    assert [r.url for r in out[1:]] == ["https://nepalpassport.gov.np/a"]


def test_only_exact_host_is_followed():
    html = (
        b'<a href="https://online.nepalpassport.gov.np/x">sub</a>'
        b'<a href="https://nepalpassport.gov.np/ok#frag">ok</a>'
        b'<a href="https://example.com/">other</a>'
        b'<a href="mailto:x@y.z">m</a><a href="tel:1">t</a><a href="javascript:void(0)">j</a>'
    )
    out = _parse(_response(html, headers={"Content-Type": "text/html"}))
    assert [r.url for r in out[1:]] == ["https://nepalpassport.gov.np/ok"]


# --- middleware -------------------------------------------------------------------------


def test_failed_robots_blocks_only_that_host():
    mw = FailedRobotsBlocker()
    robots = Request("https://emrtds.nepalpassport.gov.np/robots.txt")
    assert mw.process_exception(robots, TimeoutError()) is None
    with pytest.raises(IgnoreRequest):
        mw.process_request(Request("https://emrtds.nepalpassport.gov.np/page"))
    assert mw.process_request(Request("https://nepalpassport.gov.np/page")) is None


def test_non_robots_failure_does_not_block():
    mw = FailedRobotsBlocker()
    mw.process_exception(Request("https://nepalpassport.gov.np/page"), TimeoutError())
    assert mw.process_request(Request("https://nepalpassport.gov.np/other")) is None


def test_content_encoding_is_captured_before_decompression():
    request = Request(HOME)
    response = Response(HOME, headers={"Content-Encoding": "gzip"}, request=request)
    assert RecordContentEncoding().process_response(request, response) is response
    assert request.meta["content_encoding"] == "gzip"


def test_content_encoding_overwrites_stale_value():
    request = Request(HOME, meta={"content_encoding": "gzip"})  # e.g. copied from a redirect
    RecordContentEncoding().process_response(request, Response(HOME, request=request))
    assert request.meta["content_encoding"] is None


def test_spider_puts_content_encoding_meta_into_item():
    response = _response(b"<p>x</p>", headers={"Content-Type": "text/html"})
    response.request.meta["content_encoding"] = "br"
    assert _parse(response)[0]["content_encoding"] == "br"


# --- pipeline ---------------------------------------------------------------------------


def _item(
    body: bytes,
    url="https://nepalpassport.gov.np/x",
    content_type="text/html",
    status=200,
    language="ne",
):
    return RawResponse(
        url=url,
        final_url=url,
        redirect_urls=[],
        status=status,
        content_type=content_type,
        content_encoding=None,
        language=language,
        body=body,
        body_sha256=hashlib.sha256(body).hexdigest(),
        fetched_at="2026-10-10T00:00:00+00:00",
        depth=1,
        referer=None,
        etag=None,
        last_modified=None,
    )


@pytest.fixture
def pipeline(tmp_path, monkeypatch):
    monkeypatch.setenv("SARAL_RAW_DIR", str(tmp_path))
    pipe = RawStorePipeline(domain="nepalpassport.gov.np", now=datetime(2026, 10, 10, tzinfo=UTC))
    pipe.open_spider()
    yield pipe
    pipe.close_spider()


def _manifest(pipe):
    text = (pipe.run_dir / "manifest.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


def test_body_round_trips_byte_for_byte(pipeline):
    body = "<p>नागरिकता</p>\r\n".encode()
    item = _item(body)
    pipeline.process_item(item)
    stored = pipeline.run_dir / f"{item['body_sha256']}.html"
    assert stored.read_bytes() == body  # CRLF and Nepali bytes untouched

    sidecar = json.loads((pipeline.run_dir / f"{stored.name}.json").read_text(encoding="utf-8"))
    assert sidecar["url"] == item["url"]
    assert "body" not in sidecar


def test_sidecar_keeps_nepali_unescaped(pipeline):
    item = _item(b"x", url="https://nepalpassport.gov.np/नागरिकता")
    pipeline.process_item(item)
    path = pipeline.run_dir / f"{item['body_sha256']}.html.json"
    assert "नागरिकता" in path.read_text(encoding="utf-8")  # not \u escapes


def test_duplicate_is_not_rewritten(pipeline):
    body = "नागरिकता".encode()
    first, second = _item(body), _item(body, url="https://nepalpassport.gov.np/y")
    pipeline.process_item(first)
    stored = pipeline.run_dir / f"{first['body_sha256']}.html"
    stored.write_bytes(b"SENTINEL")  # if the pipeline rewrote the file, this would be lost
    pipeline.process_item(second)
    pipeline.process_item(_item(b"other"))

    assert stored.read_bytes() == b"SENTINEL"
    lines = _manifest(pipeline)
    assert [line["duplicate"] for line in lines] == [False, True, False]
    assert lines[1]["url"].endswith("/y")
    assert {"soft_200", "stored_file", "body_sha256", "redirect_urls"} <= lines[0].keys()


def test_duplicate_body_keeps_each_urls_own_title(pipeline):
    # The passport site serves identical bodies at different URLs (e.g. /downloads and
    # /ne/downloads). Only one body/sidecar is kept, but each URL's manifest line must keep its
    # own menu title, because citations read titles from the manifest.
    body = "डाउनलोड".encode()
    first = _item(body, url="https://nepalpassport.gov.np/ne/downloads")
    second = _item(body, url="https://nepalpassport.gov.np/downloads")
    first["title_hint"], second["title_hint"] = "डाउनलोड", "Downloads"
    pipeline.process_item(first)
    pipeline.process_item(second)

    assert len(list(pipeline.run_dir.glob("*.html"))) == 1
    sidecars = list(pipeline.run_dir.glob("*.json"))
    assert len(sidecars) == 1
    assert json.loads(sidecars[0].read_text(encoding="utf-8"))["title_hint"] == "डाउनलोड"

    lines = _manifest(pipeline)
    assert [line["title_hint"] for line in lines] == ["डाउनलोड", "Downloads"]
    assert [line["duplicate"] for line in lines] == [False, True]


def test_discovered_via_iframe_reaches_manifest(pipeline):
    item = _item(b"%PDF-1.4", url="https://verification1.nepalpassport.gov.np/uploads/x.pdf")
    item["discovered_via"] = "iframe"
    pipeline.process_item(item)
    assert _manifest(pipeline)[0]["discovered_via"] == "iframe"


def test_language_reaches_manifest(pipeline):
    pipeline.process_item(_item(b"a", language="en"))
    pipeline.process_item(_item(b"b", language="ne"))
    assert [line["language"] for line in _manifest(pipeline)] == ["en", "ne"]


def test_404_reaches_manifest(pipeline):
    (item,) = _parse(
        _response(b"<p>missing</p>", headers={"Content-Type": "text/html"}, status=404)
    )
    pipeline.process_item(item)
    assert _manifest(pipeline)[0]["status"] == 404


def test_empty_body(pipeline):
    item = _item(b"")
    pipeline.process_item(item)
    assert item["body_sha256"] == hashlib.sha256(b"").hexdigest()
    assert (pipeline.run_dir / f"{item['body_sha256']}.html").stat().st_size == 0
    assert len(_manifest(pipeline)) == 1


def test_odd_url_cannot_add_files_outside_expected_set(pipeline):
    item = _item(b"a", url="https://nepalpassport.gov.np/../../etc/passwd")
    pipeline.process_item(item)
    h = item["body_sha256"]
    assert {p.name for p in pipeline.run_dir.iterdir()} == {
        f"{h}.html",
        f"{h}.html.json",
        "manifest.jsonl",
    }
