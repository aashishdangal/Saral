"""Decide, for every crawled item, whether it is worth turning into answers: keep or skip.

Three classes, always with a reason code (developer's criteria, 2026-10-12):
  keep_service  answers a citizen's question about getting a service
  keep_context  background on the department; capped (default 10% of kept items per site)
  skip          everything else

Filtering is METADATA. Nothing is deleted and data/raw/ is untouched, so a wrong rule is fixed
by editing site_rules.toml and re-running, not by re-crawling.

Everything here is pure: no file or network access. The CLI (classify_run.py) reads files and
hands strings/dicts in.

Why signals instead of "is the text long enough": on nepalpassport.gov.np a page's content
lives in THREE places - the visible DOM, the Next.js flight payload, and a PDF on the asset
host. Measured 2026-10-12:
  * /concurrent-locations has 917 DOM chars (all chrome) but 66,776 payload chars holding the
    overseas office phone numbers. A DOM-only rule would skip the one page with contacts.
  * the Act/charter pages have ~970 DOM chars and no text at all; the law is in an <iframe>
    PDF. A naive "too little text -> skip" would delete the Acts, i.e. exactly the citation
    URLs citizens should see.
  * every page carries the same ~960 DOM / ~24,300 payload chars of menu and footer ("chrome"),
    so "has content" must mean more than the chrome, not merely "non-empty".
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import asdict, dataclass, replace
from urllib.parse import urlparse

from parsel import Selector

from crawler.discovery import looks_like_document, payload_chunks
from processing.site_rules import Rule, SiteRules

KEEP_SERVICE = "keep_service"
KEEP_CONTEXT = "keep_context"
SKIP = "skip"

_DOCUMENT_MIMES = {
    "application/pdf",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.ms-excel",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}
# The site's "undefined" bug (see has_broken_source_link).
_BROKEN_LINK_RE = re.compile(r"https?://[^\s\"'<>]*undefined/?", re.IGNORECASE)

# Text of the DOM, minus anything a person never reads on screen.
_VISIBLE_TEXT_XPATH = (
    "//body//text()[not(ancestor::script) and not(ancestor::style) and not(ancestor::noscript)]"
)


@dataclass(frozen=True)
class Signals:
    """Measurements about one item. Recorded in classification.jsonl so every decision can be
    audited and a threshold re-tuned without re-reading the pages."""

    kind: str = "other"  # "html" | "document" | "other"
    dom_text_chars: int = 0
    payload_text_chars: int = 0
    has_embedded_document: bool = False
    broken_source_link: bool = False
    file_missing: bool = False  # status 200 but the stored file is gone: do not guess
    body_bytes: int = 0  # size of the stored file; only used to rank documents for the budget


@dataclass(frozen=True)
class Decision:
    url: str
    label: str
    reason: str
    signals: Signals
    # Where a citizen actually lands after redirects; citations (later steps) need this URL.
    final_url: str = ""

    def to_record(self) -> dict:
        return {
            "url": self.url,
            "final_url": self.final_url,
            "label": self.label,
            "reason": self.reason,
            "signals": asdict(self.signals),
        }


# ---------------------------------------------------------------- signal extraction ---------


def content_kind(content_type: str) -> str:
    mime = (content_type or "").split(";")[0].strip().lower()
    if mime in ("text/html", "application/xhtml+xml"):
        return "html"
    if mime in _DOCUMENT_MIMES:
        return "document"
    return "other"


def dom_text_length(html: str) -> int:
    # Collapse whitespace so indentation and line breaks in the markup are not counted as text.
    text = " ".join(" ".join(Selector(text=html).xpath(_VISIBLE_TEXT_XPATH).getall()).split())
    return len(unicodedata.normalize("NFC", text))


def payload_text_length(html: str) -> int:
    # Decoded length of the flight chunks, via the decoder already used for link discovery.
    # It is a size, not clean prose: JSON punctuation and component names are counted too.
    # That is fine because it is only ever compared with the same site's chrome baseline.
    return sum(len(chunk) for chunk in payload_chunks(html))


def has_embedded_document(html: str) -> bool:
    # Only <iframe src=...> pointing at a document FILE counts: that is what the seven legal
    # pages are (the law is rendered inside the page). Plain <a href="x.pdf"> links are
    # deliberately NOT counted: they appear in footers and listing pages, and a site with a PDF
    # link in its chrome would then turn EVERY empty page into shell_with_document, which no
    # threshold could catch. A linked PDF is fetched and kept on its own (official_document),
    # so ignoring the link loses nothing. An iframe for YouTube or a map is not a document.
    # (Limitation: a viewer URL such as docs.google.com/viewer?url=x.pdf is not recognised.)
    for frame in Selector(text=html).css("iframe"):
        src = (frame.attrib.get("src") or "").strip()
        if src and looks_like_document(src):
            return True
    return False


def has_broken_source_link(html: str) -> bool:
    # nepalpassport.gov.np renders `https://verification1.nepalpassport.gov.npundefined/` when a
    # page's attachment field is empty (a JS "undefined" glued onto the host). It also shows up
    # in the og:image of 14 Nepali pages that do have content, so on its own it means nothing;
    # it is only evidence when the page is ALSO empty, which is how classify() uses it.
    return bool(_BROKEN_LINK_RE.search(html))


def html_signals(html: str) -> Signals:
    return Signals(
        kind="html",
        dom_text_chars=dom_text_length(html),
        payload_text_chars=payload_text_length(html),
        has_embedded_document=has_embedded_document(html),
        broken_source_link=has_broken_source_link(html),
    )


# --------------------------------------------------------------------- decisions ------------


def has_content(signals: Signals, site: SiteRules) -> bool:
    """More than the chrome in the DOM OR in the payload."""
    dom_excess = signals.dom_text_chars - site.chrome_dom_chars
    payload_excess = signals.payload_text_chars - site.chrome_payload_chars
    return dom_excess >= site.content_dom_margin or payload_excess >= site.content_payload_margin


def content_size(signals: Signals, site: SiteRules) -> int:
    """How much beyond the chrome an item has; used only to rank items for the budget."""
    if signals.kind == "document":
        return signals.body_bytes
    return max(0, signals.dom_text_chars - site.chrome_dom_chars) + max(
        0, signals.payload_text_chars - site.chrome_payload_chars
    )


def _rule_matches(rule: Rule, path: str, title: str) -> bool:
    if rule.path_regex and not rule.path_regex.search(path):
        return False
    if rule.title_regex and not rule.title_regex.search(title):
        return False
    # The carve-out: e.g. "skip /news, except titles that define a fee" (see site_rules.toml).
    return not (rule.except_title_regex and rule.except_title_regex.search(title))


def classify(item: dict, signals: Signals, site: SiteRules) -> Decision:
    """`item` is one manifest row. Returns the decision BEFORE the context budget is applied."""
    url = item["url"]

    def decide(label: str, reason: str) -> Decision:
        return Decision(url, label, reason, signals, item.get("final_url") or url)

    if item.get("status") != 200:
        return decide(SKIP, "http_error")
    if item.get("soft_200"):
        # 200 but the server answered a file URL with HTML (its homepage): not the file.
        return decide(SKIP, "soft_200")
    if signals.kind == "other":
        return decide(SKIP, "unsupported_content_type")
    if signals.file_missing:
        # Without the file every signal is zero, which would be reported as "empty_shell" - a
        # reason that would lie. Say what actually happened.
        return decide(SKIP, "missing_file")

    # Explicit per-site rules win over measurements: they encode a human decision.
    path = urlparse(url).path
    title = unicodedata.normalize("NFC", item.get("title_hint") or "")
    for rule in site.rules:
        if _rule_matches(rule, path, title):
            return decide(rule.label, rule.reason)

    if signals.kind == "document":
        return decide(KEEP_SERVICE, "official_document")

    # The most important rule of this step: a page that embeds a document is kept even though
    # its own text is only chrome. Checked BEFORE the content test so the Acts can never be
    # lost to a text threshold (Digital-Citizen-Charter has +330 DOM chars and also embeds one).
    if signals.has_embedded_document:
        return decide(KEEP_SERVICE, "shell_with_document")
    if has_content(signals, site):
        return decide(KEEP_SERVICE, "has_content")
    if signals.broken_source_link:
        # Empty AND pointing at the site's "undefined" link: a bug on the government site, not
        # an editorial choice. Separate code so we can re-check these later.
        return decide(SKIP, "broken_source_link")
    return decide(SKIP, "empty_shell")


def apply_context_budget(decisions: list[Decision], site: SiteRules) -> list[Decision]:
    """Enforce: keep_context <= allowance of all kept items (keep_service + keep_context).

    With s service items and c context items, c <= a*(s+c)  <=>  c <= s*a/(1-a). The excess
    context items become `skip / context_budget_exceeded` (still recorded, never deleted).

    Which to demote first (lowest value first):
      1. non-documents before documents - a PDF is the authoritative artefact, a page about
         it is a pointer;
      2. then smaller content before larger (more text = more likely to answer something);
      3. then URL, only so the result is deterministic and the run idempotent.
    """
    allowance = site.context_allowance
    service = sum(d.label == KEEP_SERVICE for d in decisions)
    # The epsilon guards float error, e.g. 90 * 0.1 / 0.9 == 9.999999999999998.
    max_context = math.floor(service * allowance / (1 - allowance) + 1e-9)

    # Index-based, not URL-based: a manifest may list one URL twice (e.g. after a retry).
    context = [(i, d) for i, d in enumerate(decisions) if d.label == KEEP_CONTEXT]
    if len(context) <= max_context:
        return decisions

    def value(entry):
        i, d = entry
        return (d.signals.kind == "document", content_size(d.signals, site), d.url, i)

    demote = {i for i, _ in sorted(context, key=value)[: len(context) - max_context]}
    return [
        replace(d, label=SKIP, reason="context_budget_exceeded") if i in demote else d
        for i, d in enumerate(decisions)
    ]


def classify_all(items: list[tuple[dict, Signals]], site: SiteRules) -> list[Decision]:
    """Classify every (manifest row, signals) pair, then apply the context budget.
    Output order == input order and length == input length."""
    decisions = [classify(row, signals, site) for row, signals in items]
    return apply_context_budget(decisions, site)
