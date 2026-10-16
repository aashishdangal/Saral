"""Find links, and the human name of each link, in a fetched page.

Pure functions: no network, no Scrapy engine. They exist because nepalpassport.gov.np hides
two things from plain link-following (measured on the 2026-10-10 crawl):

1. 15 high-value pages (citizen charter, the Passport Act/Regulations/Procedure/Directives)
   are only reachable through Radix dropdown triggers and a `<div role="button">` with no
   `href`, so `a::attr(href)` never sees them.
2. Pages never say what they are: every <title> is "Department of Passports", there are no
   <h1>-<h6> tags, and 45 of 86 /process/ slugs are bare numbers. The only place a page's
   name exists is the menu (or the text of the link that points at it).

The Next.js "flight payload" (`self.__next_f.push([1,"..."])` script chunks) embeds the whole
menu as JSON objects carrying both the URL and its name, so one parser fixes both problems.
"""

from __future__ import annotations

import json
import re
import unicodedata
from typing import Literal, NamedTuple
from urllib.parse import urlparse

_SKIP_SCHEMES = ("mailto:", "tel:", "javascript:")
# Files a citizen would download or that carry the authoritative text. Shared with the spider,
# which uses it to decide what may be fetched from the asset host.
DOCUMENT_EXTENSIONS = (".pdf", ".doc", ".docx", ".xls", ".xlsx")
_MAX_TITLE = 300  # a title is a label; anything longer is page text caught by mistake

# One flight chunk = `self.__next_f.push([1,"<JS string literal>"])`. Group 1 keeps the quotes
# so the literal can be decoded by a real JSON parser instead of .replace() chains.
_PUSH_RE = re.compile(r'self\.__next_f\.push\(\[\d+,("(?:[^"\\]|\\.)*")\]\)', re.DOTALL)

# After the literal is decoded once, menu entries read `"name":"...","link":"..."` with the
# two keys adjacent (checked on both the /ne and /en homepages).
_MENU_ITEM_RE = re.compile(r'"name":"((?:[^"\\]|\\.)*)","link":"((?:[^"\\]|\\.)*)"')


class DiscoveredLink(NamedTuple):
    url: str  # exactly as found; the caller joins it against the page URL
    title: str  # normalized human name; may be "" for an anchor with no text
    source: Literal["payload", "anchor", "iframe", "document"]


def normalize_title(text: str) -> str:
    # NFC because CLAUDE.md requires it: the same Devanagari word can arrive as different code
    # point sequences, and a title used as a key or in a citation must compare equal.
    text = unicodedata.normalize("NFC", text or "")
    # split() with no argument also treats newlines, tabs and NBSP as whitespace.
    return " ".join(text.split())[:_MAX_TITLE]


def _skip(href: str) -> bool:
    # "#" is the dropdown trigger, "#frag" is the same page, the schemes are not pages.
    return not href or href.startswith("#") or href.lower().startswith(_SKIP_SCHEMES)


def json_string(raw: str) -> str:
    """Decode the inside of a JSON string literal (public: also used by processing/)."""
    # Resolves \uXXXX and \" the way JSON does. If a value is malformed, keep it as found
    # rather than losing the link.
    try:
        return json.loads(f'"{raw}"', strict=False)
    except ValueError:
        return raw


def payload_chunks(html: str) -> list[str]:
    """Every flight chunk of the page, decoded once. Shared by link discovery (this module)
    and by processing/filtering.py, which measures how much text the payload carries, so there
    is only one decoder to keep correct."""
    chunks: list[str] = []
    for match in _PUSH_RE.finditer(html):
        try:
            # The chunk is a JS string literal; JSON string syntax is close enough to decode it.
            # strict=False tolerates raw control characters.
            chunks.append(json.loads(match.group(1), strict=False))
        except ValueError:
            continue
    return chunks


def payload_links(html: str) -> list[DiscoveredLink]:
    found: dict[str, DiscoveredLink] = {}
    for chunk in payload_chunks(html):
        for name, link in _MENU_ITEM_RE.findall(chunk):
            url = json_string(link).strip()
            if _skip(url) or url in found:
                continue  # first title wins for a repeated URL
            found[url] = DiscoveredLink(url, normalize_title(json_string(name)), "payload")
    return list(found.values())


def anchor_links(selector) -> list[DiscoveredLink]:
    """`selector` is anything with .css(): a Scrapy Response or Selector."""
    found: dict[str, DiscoveredLink] = {}
    for a in selector.css("a"):
        href = (a.attrib.get("href") or "").strip()
        if _skip(href):
            continue
        # string(.) joins the text of every descendant, so <a><span>Name</span></a> works.
        title = normalize_title(a.xpath("string(.)").get() or "")
        previous = found.get(href)
        # Keep the first occurrence, unless it was an icon-only link with no text.
        if previous is None or (not previous.title and title):
            found[href] = DiscoveredLink(href, title, "anchor")
    return list(found.values())


def looks_like_document(url: str) -> bool:
    # Judge the path only: "/x.pdf?download=1" is still a PDF, "/pdf-guide" is not.
    return urlparse(url).path.lower().endswith(DOCUMENT_EXTENSIONS)


def document_links(selector) -> list[DiscoveredLink]:
    """Iframes and links to document files. `selector` is a Response or Selector.

    Measured on 2026-10-12: the Act and charter pages are shells around a PDF in an <iframe>,
    so the legal text is only reachable through `iframe[src]`, which anchor_links never sees.
    """
    found: dict[str, DiscoveredLink] = {}
    for frame in selector.css("iframe"):
        src = (frame.attrib.get("src") or "").strip()
        if _skip(src) or src in found:
            continue
        # An iframe has no name of its own. The page that embeds it knows what it is (the
        # charter page is titled "नागरिक बडापत्र"), so the title is left empty here and the
        # spider fills it in from response.meta.
        found[src] = DiscoveredLink(src, "", "iframe")
    for a in selector.css("a"):
        href = (a.attrib.get("href") or "").strip()
        if _skip(href) or not looks_like_document(href):
            continue
        title = normalize_title(a.xpath("string(.)").get() or "")
        previous = found.get(href)
        if previous is None or (not previous.title and title):
            found[href] = DiscoveredLink(href, title, "document")
    return list(found.values())


def upgrade_scheme(url: str, our_hosts: frozenset[str] | set[str]) -> str:
    """Rewrite http:// to https:// for a URL on one of OUR hosts.

    WHY: ssf.gov.np links to itself over plain http in its own pagination, and nothing answers on
    port 80, so every one of those requests died with TCPTimedOutError -- 13 of them on the
    2026-10-16 crawl, including /list/Information?page=2..6. The pages exist; only the scheme in
    the link is stale.

    Scoped to hosts we already crawl on purpose. Upgrading a third party's URL would be guessing
    about a server we know nothing about, and could turn a working link into a broken one; for our
    own hosts we have already proved https works, because that is how the seed was fetched.
    """
    if not url.startswith("http://"):
        return url
    parsed = urlparse(url)
    if (parsed.hostname or "") not in our_hosts:
        return url
    # Only the scheme changes. netloc is kept verbatim so a port or userinfo survives untouched.
    return "https://" + url[len("http://"):]


# A host that only ever closes the connection, whose files are served by a working twin at the
# SAME path. MEASURED 2026-10-16: giwmscdntwo.gov.np resolves (103.69.124.82) and completes a valid
# TLS handshake, then answers every document request with RemoteDisconnected, while
# giwmscdnone.gov.np (103.69.124.99) returns the identical path as a real document. Checked on 10 of
# 10 failed URLs taken from four different sites' own failure samples: PDFs from 68 KB to 635 KB,
# plus .xlsx and .docx, every one a 200 with a document content-type and none an HTML error page.
# The CMS links documents to the dead twin, so without this rewrite those files are simply lost -
# and they are the high-value kind (नागरिक बडापत्र citizen charters, application forms, fee tables).
#
# This is a mirror alias, NOT a guess at a URL: both sides are the same path on the same CDN pair,
# and the rewrite is only ever applied to a host measured to be dead. Adding a host here without
# that evidence would be inventing a source.
DEAD_MIRRORS: dict[str, str] = {
    "giwmscdntwo.gov.np": "giwmscdnone.gov.np",
}


def rewrite_dead_mirror(url: str, mirrors: dict[str, str] | None = None) -> str:
    """Point a URL on a measured-dead mirror host at its working twin, same path.

    Returns the url unchanged for every other host. The manifest then records the URL we really
    fetched, which is the honest thing to store: a dead URL proves nothing and cannot be re-checked.
    """
    mirrors = DEAD_MIRRORS if mirrors is None else mirrors
    parsed = urlparse(url)
    replacement = mirrors.get(parsed.hostname or "")
    if replacement is None:
        return url
    return parsed._replace(netloc=replacement).geturl()


def canonical_host(url: str, host: str) -> str:
    """Rewrite `www.<host>` to `<host>`, so one server is only ever one hostname to us.

    WHY this is not the same as letting both through. Allowing `www.<host>` in crawlable_hosts
    (site_config.crawlable_hosts) stops the policy discarding a site's links to itself, which was
    the point -- but Scrapy's DOWNLOAD_DELAY and its dupefilter are both keyed on the hostname, so
    allowing both made one server look like two. MEASURED on the 2026-10-16T103356Z run before this
    existed: nepalpolice.gov.np was fetched 2,984 times and www.nepalpolice.gov.np 2,990 times, with
    2,787 of 2,906 paths fetched under BOTH names -- 96% duplication, about 1.8 GB of it, and a
    request rate of one per 1.2s against a configured floor of one per 2s. Doubling the load on a
    government server is the one thing CLAUDE.md is most explicit about.

    Canonicalising instead keeps the recovered links and restores both guarantees: a single throttle
    bucket, and a dupefilter that can actually see the repeat.

    Only the site's own `www.` form is touched. A config whose host IS a www name is left alone, and
    no other subdomain is ever rewritten -- those are separate systems.
    """
    if host.startswith("www."):
        return url
    parsed = urlparse(url)
    if (parsed.hostname or "") != f"www.{host}":
        return url
    port = f":{parsed.port}" if parsed.port else ""
    return parsed._replace(netloc=f"{host}{port}").geturl()


def strip_userinfo(url: str) -> str:
    """Remove any `user:pass@` or `user@` before the host.

    OBSERVED 2026-10-16: nepalpolice.gov.np produced requests for
    `https://yukti@nepalpolice.gov.np/` and `https://ptcpradesh2_sanchar@nepalpolice.gov.np/`, which
    failed with "robots.txt unavailable for yukti@nepalpolice.gov.np". A malformed link on the site
    (an email address reaching the href with a scheme or as a protocol-relative URL) is enough to
    produce this; the exact element was not found in the pages sampled, so the cause is stated as
    observed rather than proven.

    Two reasons to strip rather than skip. The host is real and the page behind it is wanted, so
    `https://yukti@nepalpolice.gov.np/` is just the homepage with noise attached, and the dupefilter
    collapses it. And a URL carrying credentials must never be requested or logged: CLAUDE.md
    forbids secrets in logs, error messages and reports, and coverage.json records failed URLs
    verbatim.
    """
    parsed = urlparse(url)
    if "@" not in (parsed.netloc or ""):
        return url
    host = parsed.hostname or ""
    if not host:
        return url
    port = f":{parsed.port}" if parsed.port else ""
    return parsed._replace(netloc=f"{host}{port}").geturl()
