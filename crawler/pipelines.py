"""Pipeline that stores every response under data/raw/ without altering its body.

Honesty note on "byte-for-byte": Scrapy's HttpCompressionMiddleware has already undone any
gzip/br encoding before we see the response, so we store the DECODED body, not the wire
bytes (a live run: 5.3 MB decoded vs 0.8 MB on the wire). The original Content-Encoding is
kept in the `content_encoding` field. Nothing else is decoded, extracted or filtered here.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

logger = logging.getLogger(__name__)

_EXTENSIONS = {
    "text/html": ".html",
    "application/xhtml+xml": ".html",
    "application/pdf": ".pdf",
    "application/xml": ".xml",
    "text/xml": ".xml",
    "text/plain": ".txt",
    "application/json": ".json",
    # Office files: on the 2026-10-12 run, 6 of 22 asset-host documents (4 msword, 2 docx)
    # were stored as .bin, which would make later steps that select by extension skip them.
    "application/msword": ".doc",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.ms-excel": ".xls",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
}
# Office suffixes are included: a .doc URL answered with an HTML error page is the same
# soft-200 situation as a .pdf URL answered with HTML. Matches discovery.DOCUMENT_EXTENSIONS.
_NON_HTML_SUFFIXES = (".pdf", ".xml", ".txt", ".json", ".doc", ".docx", ".xls", ".xlsx")


def raw_root() -> Path:
    # CLAUDE.md wants raw data on the HDD, so the location is configurable. The default is
    # anchored to the repo root, not the working directory, so running scrapy from another
    # folder cannot create a stray data/raw tree.
    configured = os.getenv("SARAL_RAW_DIR")
    if configured:
        return Path(configured)
    return Path(__file__).resolve().parent.parent / "data" / "raw"


def run_dir_name(now: datetime) -> str:
    # No colons: they are illegal in Windows filenames (hence %H%M%S, not %H:%M:%S).
    return now.astimezone(UTC).strftime("%Y-%m-%dT%H%M%SZ")


def _mime(content_type: str) -> str:
    return (content_type or "").split(";")[0].strip().lower()


def extension_for(content_type: str) -> str:
    return _EXTENSIONS.get(_mime(content_type), ".bin")


def is_soft_200(url: str, content_type: str) -> bool:
    # Real case: nepalpassport.gov.np answers HTTP 200 with its homepage HTML for both
    # /robots.txt and /sitemap.xml, so status 200 does not mean we got the file we asked for.
    path = urlparse(url).path.lower()
    asked_for_non_html = path.endswith(_NON_HTML_SUFFIXES) or path.endswith(
        ("/robots.txt", "/sitemap.xml")
    )
    return asked_for_non_html and _mime(content_type) == "text/html"


def _atomic_write(path: Path, data: bytes) -> None:
    # Write to a temp name, then rename: a crash mid-write leaves a stray .part file, never a
    # short file under the final name (which "exists" would then mistake for a complete copy).
    part = path.with_name(path.name + ".part")
    part.write_bytes(data)
    os.replace(part, path)


class RawStorePipeline:
    def __init__(self, domain: str | None = None, crawler=None, now: datetime | None = None):
        self._domain = domain
        self._crawler = crawler
        self._now = now
        self._manifest = None
        self.run_dir: Path | None = None
        self.responses = 0
        self.write_errors = 0
        self.files: set[str] = set()

    @classmethod
    def from_crawler(cls, crawler):
        return cls(crawler=crawler)

    def open_spider(self) -> None:
        # Scrapy 2.19 deprecates passing the spider to pipeline methods, so we reach it
        # through the crawler. Tests pass the domain directly instead.
        domain = self._domain or self._crawler.spider.domain
        now = self._now or datetime.now(UTC)
        # The spider decides the run's name before the crawl starts, because its JOBDIR (crawler/
        # jobdir.py) is named after it and a resumed crawl must keep writing into the SAME raw run.
        # A pipeline built by hand (tests) has no such spider and names the run from the clock.
        spider = self._crawler.spider if self._crawler else None
        run_name = getattr(spider, "run_name", None) or run_dir_name(now)
        self.run_dir = raw_root() / domain / run_name
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self._manifest = (self.run_dir / "manifest.jsonl").open("a", encoding="utf-8")
        # The spider writes coverage.json when it closes; it needs to know where this run lives.
        coverage = getattr(self._crawler.spider, "coverage", None) if self._crawler else None
        if coverage is not None:
            coverage.run_dir = self.run_dir

    def process_item(self, item):
        try:
            return self._store(item)
        except OSError:
            self.write_errors += 1
            logger.exception("Failed to store %s", item.get("url"))
            raise

    def _store(self, item):
        # The full sha256 is the filename and the URL path is never used: a hostile or odd URL
        # cannot escape the raw directory if it never reaches the filesystem, identical bodies
        # collapse naturally, and "file exists" means "identical bytes" with no collision
        # argument needed.
        name = f"{item['body_sha256']}{extension_for(item['content_type'])}"
        target = self.run_dir / name
        duplicate = target.exists()
        # Re-writing raw bytes we already have is how raw data silently changes.
        if not duplicate:
            _atomic_write(target, item["body"])
            # The sidecar describes only the FIRST URL that produced this body. To list every
            # URL, later steps must read manifest.jsonl, not the sidecars.
            sidecar = {k: v for k, v in dict(item).items() if k != "body"}
            sidecar["stored_file"] = name
            text = json.dumps(sidecar, ensure_ascii=False, indent=2)
            # Sidecar before manifest: a manifest line never points at a missing sidecar.
            _atomic_write(self.run_dir / f"{name}.json", text.encode("utf-8"))
        self.files.add(name)
        self.responses += 1

        line = {
            "url": item["url"],
            "final_url": item["final_url"],
            "redirect_urls": item["redirect_urls"],
            "status": item["status"],
            "content_type": item["content_type"],
            "language": item["language"],
            "content_encoding": item["content_encoding"],
            "body_sha256": item["body_sha256"],
            "stored_file": name,
            "fetched_at": item["fetched_at"],
            "depth": item["depth"],
            "referer": item["referer"],
            "etag": item["etag"],
            "last_modified": item["last_modified"],
            "title_hint": item.get("title_hint"),
            "discovered_via": item.get("discovered_via"),
            "discovered_language": item.get("discovered_language"),
            "soft_200": is_soft_200(item["final_url"], item["content_type"]),
            "duplicate": duplicate,
        }
        self._manifest.write(json.dumps(line, ensure_ascii=False) + "\n")
        self._manifest.flush()
        return item

    def close_spider(self) -> None:
        if self._manifest:
            self._manifest.close()
        logger.info(
            "Raw run directory %s: %d responses, %d distinct files, %d write errors",
            self.run_dir,
            self.responses,
            len(self.files),
            self.write_errors,
        )
