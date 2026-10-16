"""Link/title discovery tests. Offline: they read a trimmed copy of a real page from
tests/fixtures/ (data/ is gitignored, so tests must never depend on it)."""

import json
import os
import unicodedata
from pathlib import Path

import pytest
from scrapy.http import HtmlResponse, Request
from scrapy.selector import Selector

os.environ.setdefault("CRAWLER_CONTACT", "test@example.com")

from crawler.discovery import (
    DiscoveredLink,
    anchor_links,
    canonical_host,
    document_links,
    normalize_title,
    payload_links,
    rewrite_dead_mirror,
    strip_userinfo,
    upgrade_scheme,
)
from crawler.items import RawResponse
from crawler.pipelines import RawStorePipeline
from crawler.spiders.passports import PassportsSpider

FIXTURE = Path(__file__).parent / "fixtures" / "nepalpassport_home_menu.html"


@pytest.fixture(scope="module")
def html() -> str:
    return FIXTURE.read_text(encoding="utf-8")


# --- payload_links -----------------------------------------------------------------------


def test_payload_titles_are_exact_nepali(html):
    by_url = {link.url: link.title for link in payload_links(html)}
    assert by_url["/ne/pages/CitizenCharter"] == "नागरिक बडापत्र"
    assert by_url["/ne/pages/PassportAct2076"] == "राहदानी ऐन, २०७६"
    assert by_url["/pages/passport-regulations-2081"] == "राहदानी नियमावली, २०८१"
    assert by_url["/ne/downloads"] == "डाउनलोड"


def test_payload_skips_dropdown_trigger_and_empty_links(html):
    urls = [link.url for link in payload_links(html)]
    assert "#" not in urls
    assert "/" in urls  # "/" (a real link) is kept; only "#" was the trigger
    # The "ऐन र नियमहरू" dropdown has link "#": its name must not appear as a title.
    assert "ऐन र नियमहरू" not in [link.title for link in payload_links(html)]


def test_payload_decodes_unicode_escapes(html):
    # The fixture's last chunk is the English-homepage entry whose name is "Press \u0026 Notice".
    # /press-and-notice also appears in the Nepali menu (first title wins), so isolate that chunk.
    english_chunk = html[html.rindex("<script>") :]
    by_url = {link.url: link.title for link in payload_links(english_chunk)}
    assert by_url["/press-and-notice"] == "Press & Notice"


def test_payload_keeps_document_order_and_marks_source(html):
    links = payload_links(html)
    urls = [link.url for link in links]
    assert urls.index("/ne") < urls.index("/ne/pages/CitizenCharter")
    assert all(link.source == "payload" for link in links)


def _chunk(items: list[dict]) -> str:
    # Build a flight chunk the way Next.js does: JSON, then JSON-encoded again as a JS string.
    inner = json.dumps({"items": items}, ensure_ascii=False, separators=(",", ":"))
    return f"<script>self.__next_f.push([1,{json.dumps(inner, ensure_ascii=False)}])</script>"


def test_payload_dedupes_by_url_keeping_first_title():
    page = _chunk(
        [
            {"name": "First", "link": "/a"},
            {"name": "Second", "link": "/a"},
            {"name": "Mail", "link": "mailto:x@example.com"},
            {"name": "Empty", "link": ""},
            {"name": "Js", "link": "javascript:void(0)"},
        ]
    )
    assert payload_links(page) == [DiscoveredLink("/a", "First", "payload")]


def test_payload_handles_escaped_quote_in_name():
    page = _chunk([{"name": 'He said "hi"', "link": "/q"}])
    assert payload_links(page)[0].title == 'He said "hi"'


def test_payload_with_no_flight_data_is_empty():
    assert payload_links("<html><body><a href='/x'>x</a></body></html>") == []


# --- anchor_links ------------------------------------------------------------------------


def test_anchor_text_includes_nested_span():
    sel = Selector(text='<a href="/x"><span>Citizen</span> <span><b>Charter</b></span></a>')
    assert anchor_links(sel) == [DiscoveredLink("/x", "Citizen Charter", "anchor")]


def test_anchor_text_in_fixture_is_not_empty(html):
    by_url = {link.url: link.title for link in anchor_links(Selector(text=html))}
    # Real anchor whose text sits inside nested <p>/<span> elements.
    assert by_url["/process/-4"] == "साधारण राहदानी बनाउन के गर्ने?"
    assert by_url["/ne/process/-4"] == "यहाँ क्लिक गर्नुहोस"


def test_anchor_skip_rules():
    sel = Selector(
        text=(
            '<a href="#">a</a><a href="">b</a><a>c</a><a href="mailto:a@b.c">d</a>'
            '<a href="tel:1">e</a><a href="javascript:void(0)">f</a><a href="/ok">ok</a>'
        )
    )
    assert [link.url for link in anchor_links(sel)] == ["/ok"]


def test_anchor_prefers_text_over_an_earlier_icon_only_link():
    sel = Selector(text='<a href="/x"><svg></svg></a><a href="/x">Named</a><a href="/x">Later</a>')
    assert anchor_links(sel) == [DiscoveredLink("/x", "Named", "anchor")]


# --- normalize_title ---------------------------------------------------------------------


def test_normalize_title_applies_nfc():
    decomposed = unicodedata.normalize("NFD", "é")  # e + combining acute
    assert decomposed != "é"
    assert normalize_title(decomposed) == "é"
    # Devanagari: न + nukta composes to the single letter ऩ (U+0929) under NFC.
    assert normalize_title("ऩ") == "ऩ"


def test_normalize_title_collapses_whitespace():
    assert normalize_title("  राहदानी \n\t ऐन  ") == "राहदानी ऐन"


@pytest.mark.parametrize("text", ["", "   \n\t", None])
def test_normalize_title_empty(text):
    assert normalize_title(text) == ""


def test_normalize_title_is_capped():
    assert len(normalize_title("क" * 1000)) == 300


# --- spider wiring -----------------------------------------------------------------------


def _parse(url: str, body: str, meta=None):
    response = HtmlResponse(
        url,
        body=body.encode("utf-8"),
        encoding="utf-8",
        request=Request(url, meta=meta or {}),
    )
    return list(PassportsSpider().parse(response))


def test_spider_requests_carry_title_and_menu_locale(html):
    out = _parse("https://nepalpassport.gov.np/en", html)
    requests = {r.url: r for r in out if isinstance(r, Request)}

    charter = requests["https://nepalpassport.gov.np/ne/pages/CitizenCharter"]
    assert charter.meta["title_hint"] == "नागरिक बडापत्र"
    assert charter.meta["discovered_via"] == "payload"
    # Found on an /en page, but the link's own /ne/ path wins.
    assert charter.meta["discovered_language"] == "ne"

    bare = requests["https://nepalpassport.gov.np/pages/passport-regulations-2081"]
    assert bare.meta["discovered_language"] == "en"  # bare path: inherits the menu's locale

    anchor = requests["https://nepalpassport.gov.np/process/-4"]
    assert anchor.meta["discovered_via"] == "anchor"


def test_spider_requests_payload_links_before_anchor_links(html):
    requests = [r for r in _parse("https://nepalpassport.gov.np/", html) if isinstance(r, Request)]
    vias = [r.meta["discovered_via"] for r in requests]
    assert "anchor" in vias and "payload" in vias
    assert vias.index("anchor") > max(i for i, v in enumerate(vias) if v == "payload")


def test_spider_item_reads_discovery_meta_and_defaults_for_seeds():
    url = "https://nepalpassport.gov.np/"
    seed = _parse(url, "<html></html>")[0]
    assert (seed["title_hint"], seed["discovered_via"], seed["discovered_language"]) == (
        None,
        "seed",
        None,
    )

    meta = {"title_hint": "नागरिक बडापत्र", "discovered_via": "payload", "discovered_language": "ne"}
    item = _parse(url, "<html></html>", meta=meta)[0]
    assert item["title_hint"] == "नागरिक बडापत्र"
    assert item["discovered_via"] == "payload"
    assert item["discovered_language"] == "ne"


def test_payload_link_to_subdomain_yields_no_request():
    # payload_links() is a pure parser and does not filter by host; the policy lives in the
    # spider. The real English homepage advertises online.nepalpassport.gov.np, a separate
    # application with its own robots.txt, so following it would break our politeness rules.
    page = _chunk(
        [
            {"name": "Apply for passport", "link": "https://online.nepalpassport.gov.np"},
            {"name": "Downloads", "link": "/downloads"},
        ]
    )
    out = _parse("https://nepalpassport.gov.np/en", page)

    assert isinstance(out[0], RawResponse)  # the page itself is still recorded
    urls = [r.url for r in out if isinstance(r, Request)]
    assert urls == ["https://nepalpassport.gov.np/downloads"]  # same-host link still followed
    assert not any("online." in u for u in urls)


def test_depth_limit_is_five():
    # Measured on the last uncapped run; now configured in crawler/sites.toml, not on the class.
    assert PassportsSpider().config.depth_limit == 5


def test_new_fields_reach_manifest_and_sidecar(tmp_path, monkeypatch):
    monkeypatch.setenv("SARAL_RAW_DIR", str(tmp_path))
    from datetime import UTC, datetime

    pipe = RawStorePipeline(domain="nepalpassport.gov.np", now=datetime(2026, 10, 10, tzinfo=UTC))
    pipe.open_spider()
    try:
        item = _parse("https://nepalpassport.gov.np/x", "<html>x</html>")[0]
        item["title_hint"] = "नागरिक बडापत्र"
        item["discovered_via"] = "payload"
        item["discovered_language"] = "ne"
        pipe.process_item(item)
    finally:
        pipe.close_spider()
    line = json.loads((pipe.run_dir / "manifest.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert line["title_hint"] == "नागरिक बडापत्र"
    assert line["discovered_via"] == "payload"
    assert line["discovered_language"] == "ne"
    sidecar = json.loads((pipe.run_dir / f"{line['stored_file']}.json").read_text(encoding="utf-8"))
    assert sidecar["title_hint"] == "नागरिक बडापत्र"
    assert sidecar["discovered_via"] == "payload"
    assert sidecar["discovered_language"] == "ne"


# --- document_links and asset-host policy ------------------------------------------------

CHARTER_FIXTURE = Path(__file__).parent / "fixtures" / "nepalpassport_citizen_charter_iframe.html"
CHARTER_PDF = "https://verification1.nepalpassport.gov.np/uploads/2083_5_17_1f414175c3.pdf"
ASSET_PDF = "https://verification1.nepalpassport.gov.np/uploads/x.pdf"
CHARTER_META = {"title_hint": "नागरिक बडापत्र", "discovered_language": "ne"}


def test_document_links_finds_the_real_charter_iframe():
    page = CHARTER_FIXTURE.read_text(encoding="utf-8")
    assert document_links(Selector(text=page)) == [DiscoveredLink(CHARTER_PDF, "", "iframe")]


def test_document_links_anchors_only_when_path_is_a_document():
    sel = Selector(
        text=(
            '<a href="/uploads/form.PDF?v=1">Form</a><a href="/a.docx">Doc</a>'
            '<a href="/pdf-guide">Guide</a><a href="mailto:a@b.c/x.pdf">m</a>'
            '<iframe src="javascript:void(0)"></iframe><iframe></iframe>'
        )
    )
    assert document_links(sel) == [
        DiscoveredLink("/uploads/form.PDF?v=1", "Form", "document"),
        DiscoveredLink("/a.docx", "Doc", "document"),
    ]


def _requests(url: str, body: str, meta=None) -> list[Request]:
    return [r for r in _parse(url, body, meta) if isinstance(r, Request)]


def test_spider_follows_iframe_pdf_on_asset_host_with_referrer_title():
    page = f'<html><body><iframe src="{ASSET_PDF}"></iframe></body></html>'
    (req,) = _requests("https://nepalpassport.gov.np/pages/CitizenCharter", page, CHARTER_META)
    assert req.url == ASSET_PDF
    assert req.meta["title_hint"] == "नागरिक बडापत्र"
    assert req.meta["discovered_language"] == "ne"
    assert req.meta["discovered_via"] == "iframe"


def test_spider_never_follows_html_on_asset_host():
    page = '<a href="https://verification1.nepalpassport.gov.np/admin">x</a>'
    assert _requests("https://nepalpassport.gov.np/", page) == []


def test_spider_extracts_no_links_from_an_asset_host_response():
    # Soft-200: the asset host answers a .pdf URL with an HTML page full of links.
    page = '<a href="/uploads/y.pdf">y</a><a href="https://nepalpassport.gov.np/x">x</a>'
    out = _parse(ASSET_PDF, page)
    assert isinstance(out[0], RawResponse)
    assert [r for r in out if isinstance(r, Request)] == []


def test_spider_follows_document_link_on_main_host():
    page = '<a href="/uploads/form.pdf">फारम</a>'
    # The same URL also appears as a plain anchor; Scrapy's dupefilter drops that second request,
    # so what matters is that the document-aware one (with the better label) comes first.
    req = _requests("https://nepalpassport.gov.np/ne/downloads", page)[0]
    assert req.url == "https://nepalpassport.gov.np/uploads/form.pdf"
    assert req.meta["discovered_via"] == "document"
    assert req.meta["title_hint"] == "फारम"  # the link's own text beats the referrer's title


def test_spider_follows_asset_host_pdf_with_query_and_uppercase_extension():
    # Goes through the spider, not just looks_like_document: the gate must agree with it.
    url = "https://verification1.nepalpassport.gov.np/uploads/Charter.PDF?v=2"
    page = f'<html><body><iframe src="{url}"></iframe></body></html>'
    (req,) = _requests("https://nepalpassport.gov.np/pages/CitizenCharter", page, CHARTER_META)
    assert req.url == url
    assert req.meta["discovered_via"] == "iframe"


def test_spider_ignores_asset_host_path_that_merely_contains_pdf():
    # urljoin normalises "..", so "/x.pdf/../page" becomes "/page" before the gate sees it.
    # Either way the final path is not a document, so the asset host must stay closed.
    url = "https://verification1.nepalpassport.gov.np/x.pdf/../page"
    page = f'<iframe src="{url}"></iframe><a href="{url}">x</a>'
    assert _requests("https://nepalpassport.gov.np/", page) == []


def test_spider_ignores_pdf_iframe_on_non_asset_subdomain():
    # Being a document is not enough: the host must be allow-listed too.
    page = '<iframe src="https://online.nepalpassport.gov.np/uploads/x.pdf"></iframe>'
    assert _requests("https://nepalpassport.gov.np/", page) == []


# ------------------------------------------------- stale http:// links on our own hosts

OURS = frozenset({"ssf.gov.np", "www.ssf.gov.np", "cdn.gov.np"})


def test_http_is_upgraded_for_our_own_host():
    # Measured 2026-10-16: ssf.gov.np lost 13 requests to TCPTimedOutError on its own http links,
    # including /list/Information?page=2..6. The pages exist; only the scheme in the link is stale.
    assert (upgrade_scheme("http://ssf.gov.np/list/Information?page=2", OURS)
            == "https://ssf.gov.np/list/Information?page=2")


def test_the_www_variant_is_upgraded_too():
    assert upgrade_scheme("http://www.ssf.gov.np/x", OURS) == "https://www.ssf.gov.np/x"


def test_an_asset_host_is_upgraded():
    assert upgrade_scheme("http://cdn.gov.np/a.pdf", OURS) == "https://cdn.gov.np/a.pdf"


def test_a_third_party_http_url_is_left_alone():
    # We have never proved https works there; upgrading would be a guess that can break a link.
    assert upgrade_scheme("http://example.com/x", OURS) == "http://example.com/x"


def test_an_https_url_is_returned_unchanged():
    assert upgrade_scheme("https://ssf.gov.np/x", OURS) == "https://ssf.gov.np/x"


@pytest.mark.parametrize("url", ["mailto:a@b.gov.np", "javascript:void(0)",
                                 "ftp://ssf.gov.np/x", ""])
def test_a_non_http_scheme_is_untouched(url):
    assert upgrade_scheme(url, OURS) == url


def test_the_path_and_query_survive_exactly():
    url = "http://ssf.gov.np/a/b?x=1&y=%E0%A4%A8"
    assert upgrade_scheme(url, OURS) == "https://ssf.gov.np/a/b?x=1&y=%E0%A4%A8"


def test_a_port_survives_the_upgrade():
    assert upgrade_scheme("http://ssf.gov.np:8080/x", frozenset({"ssf.gov.np"})) == (
        "https://ssf.gov.np:8080/x")


# ------------------------------------------------- a dead CDN mirror with a working twin

MIRRORS = {"dead.gov.np": "alive.gov.np"}


def test_a_dead_mirror_host_is_pointed_at_its_twin():
    # MEASURED 2026-10-16: giwmscdntwo.gov.np answers every document request with
    # RemoteDisconnected while giwmscdnone.gov.np serves the identical path, 10 of 10 checked.
    assert (rewrite_dead_mirror("https://dead.gov.np/media/files/form1.pdf", MIRRORS)
            == "https://alive.gov.np/media/files/form1.pdf")


def test_only_the_host_changes():
    url = "https://dead.gov.np/a/b%20c.pdf?x=1&y=2"
    assert rewrite_dead_mirror(url, MIRRORS) == "https://alive.gov.np/a/b%20c.pdf?x=1&y=2"


def test_any_other_host_is_untouched():
    for url in ("https://alive.gov.np/x.pdf", "https://other.gov.np/x.pdf", "mailto:a@b.np", ""):
        assert rewrite_dead_mirror(url, MIRRORS) == url


def test_the_real_mapping_points_cdntwo_at_cdnone():
    from crawler.discovery import DEAD_MIRRORS

    assert DEAD_MIRRORS == {"giwmscdntwo.gov.np": "giwmscdnone.gov.np"}
    assert (rewrite_dead_mirror("https://giwmscdntwo.gov.np/media/files/form1_tgqtkeg.pdf")
            == "https://giwmscdnone.gov.np/media/files/form1_tgqtkeg.pdf")


def test_a_mirror_never_points_at_itself():
    # A self-mapping would be a no-op that hides a real outage behind an apparent fix.
    from crawler.discovery import DEAD_MIRRORS

    for dead, alive in DEAD_MIRRORS.items():
        assert dead != alive


# ------------------------------------------------- one server must be one hostname


def test_the_www_form_is_rewritten_to_the_bare_host():
    # MEASURED: allowing both names made Scrapy treat one server as two, halving the delay and
    # fetching 2,787 of 2,906 nepalpolice paths twice.
    assert (canonical_host("https://www.nepalpolice.gov.np/notices/1444/", "nepalpolice.gov.np")
            == "https://nepalpolice.gov.np/notices/1444/")


def test_the_bare_host_is_left_alone():
    url = "https://nepalpolice.gov.np/x"
    assert canonical_host(url, "nepalpolice.gov.np") == url


def test_the_path_query_and_port_survive():
    assert (canonical_host("https://www.a.gov.np:8443/p/q?x=1&y=%E0%A4%A8", "a.gov.np")
            == "https://a.gov.np:8443/p/q?x=1&y=%E0%A4%A8")


def test_another_subdomain_is_never_rewritten():
    # A portal subdomain is a separate system; collapsing it into the main host would be wrong.
    for host in ("apply.a.gov.np", "cid.a.gov.np", "wwwx.a.gov.np"):
        url = f"https://{host}/p"
        assert canonical_host(url, "a.gov.np") == url


def test_a_www_configured_host_is_left_alone():
    url = "https://www.a.gov.np/p"
    assert canonical_host(url, "www.a.gov.np") == url


def test_a_different_site_s_www_host_is_not_rewritten():
    url = "https://www.other.gov.np/p"
    assert canonical_host(url, "a.gov.np") == url


def test_a_non_http_url_survives():
    for url in ("mailto:a@b.gov.np", "", "javascript:void(0)"):
        assert canonical_host(url, "a.gov.np") == url


# ------------------------------------------------- credentials in the authority


def test_a_user_prefix_is_stripped():
    # OBSERVED: nepalpolice.gov.np produced https://yukti@nepalpolice.gov.np/, which then failed
    # with "robots.txt unavailable for yukti@nepalpolice.gov.np".
    assert (strip_userinfo("https://yukti@nepalpolice.gov.np/")
            == "https://nepalpolice.gov.np/")


def test_a_user_and_password_are_both_stripped():
    # These must never reach a request or a log.
    assert strip_userinfo("https://u:p@a.gov.np/x?y=1") == "https://a.gov.np/x?y=1"
    assert "u:p" not in strip_userinfo("https://u:p@a.gov.np/x?y=1")


def test_a_port_survives_stripping():
    assert strip_userinfo("https://u@a.gov.np:8443/x") == "https://a.gov.np:8443/x"


def test_a_url_with_no_userinfo_is_untouched():
    for url in ("https://a.gov.np/x", "https://a.gov.np/x?m=a@b.com", "", "mailto:a@b.gov.np"):
        assert strip_userinfo(url) == url


def test_an_at_sign_in_the_path_or_query_is_not_treated_as_userinfo():
    url = "https://a.gov.np/profile/a@b.com?cc=x@y.np"
    assert strip_userinfo(url) == url
