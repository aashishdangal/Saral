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
