"""Which chunks get embedded and uploaded. Pure logic: no files, no model, no database.

Two independent rules, applied in this order (the order matters for the counts, because the
class rule is counted on what survives the cross-site rule):

  1. `dedup_cross_site`  -- one canonical copy of a document that several sites publish.
  2. `classify_skip`     -- drop chunks whose title or URL slug names a skip-list class.

NOTHING IS DELETED. A dropped chunk stays in chunks.jsonl and can be embedded later by
changing a rule here; this module only decides what goes into the (size-limited) hosted DB.

Chunks are plain dicts as written by processing/chunk.py. The loader adds one key, `site`: the
domain folder the chunk file came from. That is NOT the host in `source_url`: donidcr and
mowcsc both serve their PDFs from giwmscdnone.gov.np, so the URL host cannot tell the two
publishers apart.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from urllib.parse import unquote, urlparse

RULE_CROSS_SITE = "cross_site"
RULE_CLASS = "class"

# --- Rule 2: skip-list classes ------------------------------------------------------------
# CLAUDE.md's skip list names news, galleries, tenders, events and staff transfer notices;
# these classes are the developer's reading of it, decided from measurements: together they
# match 12,504 chunks (25.3% of 49,392), 5,631,983 tokens, 27.8 MB.
#
# CAVEAT: this is a keep/skip judgement on a quarter of the corpus made from TITLES AND URL
# SLUGS, not from reading the documents. Some dropped chunks will be wanted (a "plan" word in
# a procedure's name, say). They are only not embedded, never deleted, so re-enabling a class
# is a one-line change here plus a re-run (the content-addressed cache makes that cheap).
#
# Matching is case-insensitive. Order matters only for the label: a chunk that matches two
# classes is reported under the first one listed.
SKIP_CLASS_PATTERNS: dict[str, str] = {
    "statistics": r"तथ्यांक|तथ्याङ्क|statistic|वैदेशिक व्यापार|foreign trade",
    "annual_report": r"वार्षिक प्रतिवेदन|वार्षिक प्रगति|annual.{0,3}report|प्रगति प्रतिवेदन",
    "audit_report": r"लेखापरीक्षण|audit",
    "journal_publication": r"जर्नल|journal|स्मारिका|बुलेटिन|bulletin|प्रकाशन|publication|पत्रिका",
    "tender": r"बोलपत्र|टेण्डर|tender|दरभाउ|लिलाम|auction|खरिद|procurement|bids?",
    "staff_notice": r"सरुवा|बढुवा|पदपूर्ति|transfer|promotion|vacancy|दरबन्दी मिलान|कर्मचारी",
    "exam_result": r"नतिजा|परीक्षा|result|exam|शिलबन्दी",
    "plan_policy_doc": r"योजना|plan|रणनीति|strategy",
}
_COMPILED = {name: re.compile(p, re.IGNORECASE) for name, p in SKIP_CLASS_PATTERNS.items()}


@dataclass(frozen=True)
class Decision:
    """What happened to one chunk. `chunk` is the kept copy (with merged citation_urls) when
    kept, and the untouched original when dropped."""

    chunk: dict
    kept: bool
    rule: str | None = None  # RULE_CROSS_SITE or RULE_CLASS when dropped
    skip_class: str | None = None  # set only for RULE_CLASS


def decoded_slug(source_url: str) -> str:
    """The URL path with percent-encoding undone.

    Slugs are percent-encoded Devanagari ("%E0%A4%A4..."); matching the raw string would miss
    them. Measured: 17.5% of the skip signal is invisible without decoding. Only the path is
    used, so a host name or query string cannot trigger a class.
    """
    return unquote(urlparse(source_url).path)


def classify_skip(chunk: dict) -> str | None:
    """Name of the first skip class matching the title or decoded URL slug, else None."""
    haystack = f"{chunk.get('title') or ''}\n{decoded_slug(chunk.get('source_url') or '')}"
    for name, pattern in _COMPILED.items():
        if pattern.search(haystack):
            return name
    return None


# --- Rule 1: cross-site dedup -------------------------------------------------------------
def dedup_cross_site(chunks: list[dict]) -> tuple[list[dict], list[dict]]:
    """Keep one copy of a chunk that more than one site publishes. Returns (kept, dropped).

    010a dedups per site, so a document published on two sites survives twice. Measured: 12
    content_hash values appear on 2-3 sites (244 chunks, 1.0 MB), mostly donidcr.gov.np and
    mowcsc.gov.np sharing joint कार्यविधि documents. CLAUDE.md: keep one canonical copy and
    record the other URLs.

    content_hash identifies a whole DOCUMENT, so every chunk of a document carries the same
    one; the group key is therefore (content_hash, chunk_index), or the chunks of one long
    document would be collapsed into a single chunk.

    The canonical copy is the one with the lowest source_url. That is a chosen tie-break
    (deterministic, and matching 010a's "ties go to the lowest"), not a measured one: nothing
    says one office is a better home for a joint document than the other.

    The dropped copies' URLs are merged (sorted, deduplicated) into the kept copy's
    citation_urls, so those pages do not vanish from citations. Known cost: a dropped copy had
    a different office_name, so the kept row names one office while the other URL is cited
    without one.

    Chunks repeated within ONE site are left alone; that is 010a's job (none exist today).
    """
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for chunk in chunks:
        groups[(chunk["content_hash"], chunk["chunk_index"])].append(chunk)

    replacement: dict[int, dict] = {}  # id(original kept chunk) -> merged copy
    drop_ids: set[int] = set()
    for group in groups.values():
        if len({c.get("site") for c in group}) < 2:
            continue
        group.sort(key=lambda c: c["source_url"])
        canonical, others = group[0], group[1:]
        # Only copies from OTHER sites go: a same-site repeat is not this rule's business.
        others = [c for c in others if c.get("site") != canonical.get("site")]
        urls = set(canonical.get("citation_urls") or [canonical["source_url"]])
        for other in others:
            urls.add(other["source_url"])
            urls.update(other.get("citation_urls") or [])
            drop_ids.add(id(other))
        replacement[id(canonical)] = {**canonical, "citation_urls": sorted(urls)}

    kept, dropped = [], []
    for chunk in chunks:
        if id(chunk) in drop_ids:
            dropped.append(chunk)
        else:
            kept.append(replacement.get(id(chunk), chunk))
    return kept, dropped


def select(chunks: list[dict]) -> list[Decision]:
    """Apply both rules. One Decision per input chunk, cross-site drops first, then the rest in
    input order, so counts can be audited by rule and class."""
    survivors, cross_dropped = dedup_cross_site(chunks)
    decisions = [Decision(c, False, RULE_CROSS_SITE) for c in cross_dropped]
    for chunk in survivors:
        cls = classify_skip(chunk)
        if cls is None:
            decisions.append(Decision(chunk, True))
        else:
            decisions.append(Decision(chunk, False, RULE_CLASS, cls))
    return decisions


def kept_chunks(decisions: list[Decision]) -> list[dict]:
    return [d.chunk for d in decisions if d.kept]
