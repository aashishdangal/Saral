"""Request priority: fetch text before photographs. ORDERING ONLY, never skipping.

Why this exists (developer decision, 2026-10-13, from the moha.gov.np pilot): with a budget of
1500, 389 of the 1,442 pages fetched (27%) were images, while the crawl stopped at the budget
with most of the site unseen. A budget is a number of requests, so spending a quarter of it on
photographs left less for the pages and PDFs a citizen actually needs.

THE RULE THIS FILE MUST NEVER BREAK
-----------------------------------
Priority changes the ORDER requests leave the queue. It never removes one. An image is still
fetched whenever budget remains after the text and documents. The reason is deliberate and must
survive any later "cleanup": Nepali government sites often publish a scanned circular, notice or
fee schedule as a JPEG, so an image CAN be real service content, and dropping images outright
could lose the notice that defines a fee. For the same family of reasons (the recorded
ird.gov.np finding: the PAN/VAT material lives in PDFs and dated notices) the crawler does not
judge URLs as "not content" at crawl time. Deciding what is service content is step 006's job,
made on stored pages. Nothing here excludes a URL.

How a priority is chosen: Scrapy dequeues the HIGHEST number first. The classes are far apart
(100) and the path boost is small (10), so a boost can reorder URLs inside a class but can never
lift an image above a page. Tests pin that invariant.

Classification looks at the URL only, because the priority must be decided before the request is
sent and the Content-Type is not known yet. It is therefore a guess about ordering, not a fact
about the file: moha serves 146 PDFs from extensionless /assets/... paths, and those count as
"text" here (the same priority as a document, so they are still early). The crawl report counts
by the same classes so the effect of this scheme can be checked against reality afterwards.

Pure functions, no Scrapy and no network, so tests and tools can import this freely.
"""

from __future__ import annotations

import re
import unicodedata
from urllib.parse import unquote, urlparse

from crawler.discovery import DOCUMENT_EXTENSIONS

# Highest first. "text" and "document" share a level on purpose: a page is how new links are
# discovered, a PDF is often the substance, and neither should wait for the other.
DISCOVERY_PRIORITY = 1000  # seeds and sitemaps: they are how the rest of the queue gets filled
TEXT_PRIORITY = 0  # HTML pages and anything we cannot tell apart from one
DOCUMENT_PRIORITY = 0  # .pdf .doc .docx .xls .xlsx
OTHER_PRIORITY = -50  # archives, audio, video, slide decks: bulky and rarely a service answer
IMAGE_PRIORITY = -100  # last, but still fetched if budget remains (see the module docstring)
SERVICE_BOOST = 10  # modest: smaller than any gap between classes

PRIORITY_CLASSES = ("text", "document", "image", "other")
_CLASS_PRIORITY = {
    "text": TEXT_PRIORITY,
    "document": DOCUMENT_PRIORITY,
    "image": IMAGE_PRIORITY,
    "other": OTHER_PRIORITY,
}

IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tif", ".tiff", ".svg")
# Known bulky non-text files. Anything not listed anywhere defaults to "text": for an unknown
# extension, treating it as a page (early) is the safe mistake; treating a page as bulk is not.
OTHER_EXTENSIONS = (
    ".zip", ".rar", ".7z", ".gz", ".tar",
    ".mp3", ".wav", ".mp4", ".avi", ".mov", ".wmv", ".mkv", ".flv",
    ".ppt", ".pptx", ".pps", ".ppsx",
)  # fmt: skip

# moha.gov.np serves uploaded files as /assets/2/<name>.jpg/file : the real extension is on the
# segment BEFORE a generic download suffix (3 of its 389 images looked like extensionless pages).
_DOWNLOAD_SUFFIXES = {"file", "download"}

# Words that mark a path as service content: citizen charter, services, downloads, forms, fees,
# notices. Latin words are matched as whole tokens, because "form" as a substring would boost
# "information" and "platform". Devanagari words are matched as substrings (a token split on
# \w would cut Nepali words at their vowel signs), and they rarely collide.
_LATIN_WORDS = frozenset(
    ("charter", "service", "services", "download", "downloads", "form", "forms",
     "fee", "fees", "notice", "notices")
)  # fmt: skip
_NEPALI_WORDS = ("बडापत्र", "सेवा", "फाराम", "फारम", "शुल्क", "सूचना", "डाउनलोड")
_LATIN_SPLIT = re.compile(r"[^a-z0-9]+")


def _extension(path: str) -> str:
    segments = [s for s in path.lower().split("/") if s]
    if not segments:
        return ""
    last = segments[-1]
    if "." not in last and last in _DOWNLOAD_SUFFIXES and len(segments) > 1:
        last = segments[-2]
    dot = last.rfind(".")
    return last[dot:] if dot != -1 else ""


def priority_class(url: str) -> str:
    """ "text", "document", "image" or "other", judged from the URL alone."""
    extension = _extension(unquote(urlparse(url).path))
    if extension in DOCUMENT_EXTENSIONS:
        return "document"
    if extension in IMAGE_EXTENSIONS:
        return "image"
    if extension in OTHER_EXTENSIONS:
        return "other"
    return "text"


def looks_like_service_path(url: str) -> bool:
    """True if the path contains a service-content word. Used for a boost, never for exclusion."""
    path = unicodedata.normalize("NFC", unquote(urlparse(url).path)).lower()
    if any(word in path for word in _NEPALI_WORDS):
        return True
    return any(token in _LATIN_WORDS for token in _LATIN_SPLIT.split(path))


def request_priority(url: str) -> int:
    """The Scrapy priority for a discovered link: class first, service-path boost second."""
    base = _CLASS_PRIORITY[priority_class(url)]
    return base + (SERVICE_BOOST if looks_like_service_path(url) else 0)
