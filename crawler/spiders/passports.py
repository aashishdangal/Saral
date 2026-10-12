"""Spider for the Department of Passports (nepalpassport.gov.np).

Why this site first: confirmed live and server-rendered (plain HTML, no JavaScript needed),
and it has neither robots.txt nor sitemap, so link-following has to work for any later site.
It has English (/en) and Nepali paths; we start from both.

Subdomains (online., emrtds., ...) are separate applications with their own robots.txt and
belong to their own future spiders, so we only follow the exact host.
"""

import hashlib
from datetime import UTC, datetime
from typing import ClassVar
from urllib.parse import urldefrag, urlparse

import scrapy
from scrapy.http import HtmlResponse

from crawler.discovery import anchor_links, payload_links
from crawler.items import RawResponse
from crawler.settings import delay_for

_SKIP_SCHEMES = ("mailto:", "tel:", "javascript:")
_HOST = "nepalpassport.gov.np"


# The same content exists in both languages and we want both: a Nepali-first product must not
# end up with only the English half. Each locale is seeded deliberately.
_NEPALI_SEEDS = [f"https://{_HOST}/"]
_ENGLISH_SEEDS = [f"https://{_HOST}/en"]


def language_for(url: str) -> str:
    # The path is the site's own language marker (English lives under /en, Nepali at bare
    # paths). Guessing from the body would misfire on pages that mix scripts, e.g. an English
    # form name inside a Nepali page. Match the whole segment so "/english-form" stays Nepali.
    path = urlparse(url).path
    return "en" if path == "/en" or path.startswith("/en/") else "ne"


def _menu_locale(page_url: str, link_url: str) -> str:
    # The locale of the menu that advertised a link: the page it was found on, unless the
    # link's own path says /ne or /en. Not a claim about the target's body language.
    path = urlparse(link_url).path
    if path == "/ne" or path.startswith("/ne/"):
        return "ne"
    if path == "/en" or path.startswith("/en/"):
        return "en"
    return language_for(page_url)


def _header(message, name: str) -> str | None:
    value = message.headers.get(name)
    return value.decode("latin-1") if value else None


class PassportsSpider(scrapy.Spider):
    name = "passports"
    domain = _HOST  # the pipeline uses this to pick the raw directory
    allowed_domains: ClassVar[list[str]] = [_HOST]
    start_urls: ClassVar[list[str]] = [*_NEPALI_SEEDS, *_ENGLISH_SEEDS]
    custom_settings: ClassVar[dict] = {
        "DOWNLOAD_DELAY": delay_for(_HOST),
        # The last uncapped run finished naturally at max depth 5 (197 s), so 5 is the site's
        # real depth, not a guess. A cap of 3 would cut off pages the menu reaches deeper.
        "DEPTH_LIMIT": 5,
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._skipped_hosts: set[str] = set()

    async def start(self):
        # Overridden only to attach the errback to the start requests too.
        for url in self.start_urls:
            yield scrapy.Request(url, callback=self.parse, errback=self.on_error)

    def on_error(self, failure):
        # Timeouts, DNS failures and robots-blocked hosts produce no response at all, so
        # without this they would vanish silently. Counted, not written to the manifest.
        self.crawler.stats.inc_value("saral/request_failures")
        self.logger.error("Request failed: %s (%s)", failure.request.url, failure.value)

    def parse(self, response):
        header_type = _header(response, "Content-Type")
        is_html = isinstance(response, HtmlResponse)
        # Scrapy already sniffed the body. If the server sent no Content-Type but the body is
        # HTML, record text/html so it is stored as .html rather than .bin.
        content_type = header_type or ("text/html" if is_html else "")
        redirect_urls = response.meta.get("redirect_urls", [])
        yield RawResponse(
            # The URL the citizen actually clicked, not the post-redirect request.
            url=redirect_urls[0] if redirect_urls else response.request.url,
            final_url=response.url,
            redirect_urls=redirect_urls,
            status=response.status,
            content_type=content_type,
            # Captured by RecordContentEncoding; the header itself is deleted after decompression.
            content_encoding=response.meta.get("content_encoding"),
            # Final URL: the page we actually received, after any redirect.
            language=language_for(response.url),
            body=response.body,
            body_sha256=hashlib.sha256(response.body).hexdigest(),
            fetched_at=datetime.now(UTC).isoformat(),
            depth=response.meta.get("depth", 0),
            referer=_header(response.request, "Referer"),
            etag=_header(response, "ETag"),
            last_modified=_header(response, "Last-Modified"),
            # Seeds carry no meta, hence the defaults.
            title_hint=response.meta.get("title_hint"),
            discovered_via=response.meta.get("discovered_via", "seed"),
            discovered_language=response.meta.get("discovered_language"),
        )

        # Links only from a successful HTML page: never from a PDF or an error page.
        if not (is_html and response.status == 200):
            return
        # Menu (payload) links first: Scrapy's dupefilter drops the second request for a URL, so
        # the curated menu name wins over anchor text such as "यहाँ क्लिक गर्नुहोस" ("click here").
        for link in [*payload_links(response.text), *anchor_links(response)]:
            url, _fragment = urldefrag(response.urljoin(link.url))
            host = urlparse(url).hostname or ""
            if host != _HOST:
                # allowed_domains would let subdomains through; skip them, noting each once.
                if host.endswith("." + _HOST) and host not in self._skipped_hosts:
                    self._skipped_hosts.add(host)
                    self.logger.info("Skipping separate subdomain system: %s", host)
                continue
            yield response.follow(
                url,
                callback=self.parse,
                errback=self.on_error,
                meta={
                    "title_hint": link.title or None,
                    "discovered_via": link.source,
                    "discovered_language": _menu_locale(response.url, url),
                },
            )
