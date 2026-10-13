"""The original `passports` spider, kept as an alias of the generic spider.

Everything about nepalpassport.gov.np (host, the /en seed, the document host, depth 5) now lives
in crawler/sites.toml. `scrapy crawl passports` and `scrapy crawl gov_site -a domain=nepalpassport.gov.np`
are the same crawl; this class exists only so the old command and the old imports keep working.
"""

from crawler.spiders.gov_site import GovSiteSpider, language_for

__all__ = ["PassportsSpider", "language_for"]


class PassportsSpider(GovSiteSpider):
    name = "passports"
    default_domain = "nepalpassport.gov.np"
