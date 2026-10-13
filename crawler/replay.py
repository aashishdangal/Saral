"""Replay a stored crawl through a spider offline, and compare its decisions with what happened.

    python -m crawler.replay nepalpassport.gov.np data\\raw\\nepalpassport.gov.np\\<run>

Why this exists: when the spider code or its config changes, "it still crawls the same" must be
checkable without hammering a government server again. A raw run keeps every body and a manifest
saying which page led to which URL, so we can feed each stored page back into the spider's
parse() and ask: would it have requested exactly the URLs the manifest contains, with the same
depth, referer, title and discovery source, and nothing else?

No network, nothing written. It reads the run directory and prints a report; the exit code is 1
if any difference is found. Differences are listed one by one, never summarised away.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from scrapy import Request
from scrapy.http import Headers
from scrapy.responsetypes import responsetypes
from scrapy.utils.request import fingerprint

from crawler.items import RawResponse
from crawler.spiders.gov_site import GovSiteSpider

# Fields the spider decides for a link it discovers. Compared one by one so a report can say
# exactly which decision moved.
_DECIDED_FIELDS = ("depth", "referer", "title_hint", "discovered_via", "discovered_language")


@dataclass
class Prediction:
    """A request the spider would make, with everything needed to make it again."""

    url: str
    callback: str
    fields: dict
    # Scrapy's queue order. Kept so a frontier rebuilt from a replay (crawler/frontier.py) is
    # queued in the same order the live spider would have used.
    priority: int = 0


@dataclass
class ReplayReport:
    rows: int = 0
    enqueued: list[str] = field(default_factory=list)  # distinct URLs asked for, in order
    not_predicted: list[str] = field(default_factory=list)  # in the manifest, spider never asked
    never_fetched: list[str] = field(default_factory=list)  # spider asked, manifest lacks it
    # The same set as never_fetched, with its metadata: this is what a hard-killed crawl had in
    # flight or queued, and what crawler/frontier.py turns back into requests.
    unfetched: list[Prediction] = field(default_factory=list)
    field_differences: list[str] = field(default_factory=list)
    dropped_by_depth: int = 0
    dropped_offsite: int = 0
    dropped_as_seen: int = 0

    @property
    def identical(self) -> bool:
        return not (self.not_predicted or self.never_fetched or self.field_differences)


def url_key(url: str) -> str:
    # The scheduler's duplicate filter uses this same fingerprint, so "already seen" means
    # exactly what it meant during the crawl (fragment dropped, query order ignored).
    return fingerprint(Request(url)).hex()


def load_manifest(run_dir: Path) -> list[dict]:
    lines = (run_dir / "manifest.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def response_from_row(row: dict, run_dir: Path):
    """Rebuild the response Scrapy handed to the spider, from the stored body and manifest row."""
    body = (run_dir / row["stored_file"]).read_bytes()
    headers = Headers({"Content-Type": row["content_type"]} if row["content_type"] else {})
    request_headers = {"Referer": row["referer"]} if row["referer"] else {}
    # After a redirect Scrapy hands the spider the FINAL request, which carries the chain.
    request = Request(
        row["final_url"],
        headers=request_headers,
        meta={
            "depth": row["depth"],
            "redirect_urls": row["redirect_urls"],
            "content_encoding": row["content_encoding"],
            "title_hint": row["title_hint"],
            "discovered_via": row["discovered_via"],
            "discovered_language": row["discovered_language"],
        },
    )
    cls = responsetypes.from_args(headers=headers, url=row["final_url"], body=body)
    return cls(
        url=row["final_url"], status=row["status"], headers=headers, body=body, request=request
    )


def _offsite(url: str, allowed_domains: list[str]) -> bool:
    # Same rule as Scrapy's OffsiteMiddleware: the host is an allowed domain or a subdomain of one.
    host = urlparse(url).hostname or ""
    return not any(host == d or host.endswith("." + d) for d in allowed_domains)


def replay(spider: GovSiteSpider, run_dir: Path, rows: list[dict] | None = None) -> ReplayReport:
    """Replay `run_dir`. `rows` lets a caller that has already read the manifest (tolerating a
    half-written last line, as crawler/frontier.py must) hand over the rows it trusts."""
    report = ReplayReport()
    if rows is None:
        rows = load_manifest(run_dir)
    report.rows = len(rows)
    limit = spider.config.depth_limit

    seen: set[str] = set()
    predicted: dict[str, Prediction] = {}
    for request in spider.seed_requests():
        seen.add(url_key(request.url))
        predicted[url_key(request.url)] = Prediction(
            request.url,
            request.callback.__name__,
            {
                "depth": 0,
                "referer": None,
                "title_hint": None,
                "discovered_via": "seed",
                "discovered_language": None,
            },
            request.priority,
        )

    fetched: set[str] = set()
    # File order is fetch order, so a page's producer always comes before the page itself.
    for row in rows:
        key = url_key(row["url"])
        fetched.add(key)
        guess = predicted.get(key)
        if guess is None:
            report.not_predicted.append(row["url"])
            callback = "parse"
        else:
            callback = guess.callback
            expected = dict(guess.fields)
            if row["redirect_urls"]:
                # Scrapy re-sends a redirected request with Referer = the URL that redirected,
                # not the page that linked to it. So for these rows the parent is checked by
                # depth and the other fields, but not by Referer.
                expected["referer"] = row["redirect_urls"][-1]
            for name in _DECIDED_FIELDS:
                if expected[name] != row[name]:
                    report.field_differences.append(
                        f"{row['url']}: {name} predicted {expected[name]!r}, "
                        f"manifest has {row[name]!r}"
                    )
        # A redirect target enters the duplicate filter when the redirect is issued.
        seen.add(url_key(row["final_url"]))

        response = response_from_row(row, run_dir)
        for out in getattr(spider, callback)(response):
            if isinstance(out, RawResponse):
                continue
            depth = row["depth"] + 1
            if depth > limit:
                report.dropped_by_depth += 1
            elif _offsite(out.url, spider.allowed_domains):
                report.dropped_offsite += 1
            elif url_key(out.url) in seen:
                report.dropped_as_seen += 1
            else:
                seen.add(url_key(out.url))
                predicted[url_key(out.url)] = Prediction(
                    out.url,
                    out.callback.__name__,
                    {
                        "depth": depth,
                        "referer": response.url,
                        "title_hint": out.meta["title_hint"],
                        "discovered_via": out.meta["discovered_via"],
                        "discovered_language": out.meta["discovered_language"],
                    },
                    out.priority,
                )

    report.enqueued = [p.url for p in predicted.values()]
    report.unfetched = [p for k, p in predicted.items() if k not in fetched]
    report.never_fetched = [p.url for p in report.unfetched]
    return report


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: python -m crawler.replay <domain> <run_dir>", file=sys.stderr)
        return 2
    # Titles are Nepali; a Windows console defaults to a code page that cannot print them.
    sys.stdout.reconfigure(encoding="utf-8")
    spider = GovSiteSpider(domain=argv[0])
    report = replay(spider, Path(argv[1]))
    print(
        f"manifest rows: {report.rows}   distinct URLs the spider requests: {len(report.enqueued)}"
    )
    print(
        f"dropped after parse: depth {report.dropped_by_depth}, offsite {report.dropped_offsite}, "
        f"already seen {report.dropped_as_seen}"
    )
    for title, items in (
        ("in the manifest but NOT requested by the spider", report.not_predicted),
        ("requested by the spider but NOT in the manifest", report.never_fetched),
        ("decision fields that differ", report.field_differences),
    ):
        print(f"{title}: {len(items)}")
        for item in items:
            print(f"  {item}")
    print("IDENTICAL" if report.identical else "DIFFERENCES FOUND")
    return 0 if report.identical else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
