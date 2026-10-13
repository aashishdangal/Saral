"""Items yielded by spiders."""

import scrapy


class RawResponse(scrapy.Item):
    """One HTTP response, carried unmodified.

    All cleaning and extraction happens later in processing/, never in the crawler.
    """

    url = scrapy.Field()
    final_url = scrapy.Field()
    redirect_urls = scrapy.Field()  # chain of URLs before final_url; [] if none
    status = scrapy.Field()
    content_type = scrapy.Field()
    content_encoding = scrapy.Field()  # wire encoding already undone by Scrapy
    body = scrapy.Field()  # bytes, exactly as received
    body_sha256 = scrapy.Field()
    # "ne" or "en", decided by the URL path, not by sniffing the bytes. Same values the database
    # CHECK allows (db/migrations/001_initial_schema.sql: language IN ('ne','en','mixed')), so
    # the crawler and the schema agree.
    language = scrapy.Field()
    fetched_at = scrapy.Field()
    depth = scrapy.Field()
    referer = scrapy.Field()
    etag = scrapy.Field()
    last_modified = scrapy.Field()
    # The human name of the page, from the menu entry or link text that led us here; None for
    # seeds. Pages on this site state nothing about themselves (identical <title>, no headings,
    # numeric slugs), so this is the only record of what a page means. Filtering (006),
    # chunking (012) and citations (016) all depend on it.
    title_hint = scrapy.Field()
    # "seed", "payload" (menu in the Next.js flight data), "anchor" (a plain <a href>), "iframe" /
    # "document" (an embedded or linked file) or "sitemap" (listed in the site's sitemap.xml).
    discovered_via = scrapy.Field()
    # "ne"/"en"/None: the locale of the MENU that advertised the link. NOT a claim about the
    # body's language: with COOKIES_ENABLED = False an English menu's bare-path link (e.g.
    # /downloads) still serves Nepali, and pages mix scripts because nav chrome and content can
    # differ. The body's real language is decided later, in processing/.
    discovered_language = scrapy.Field()
