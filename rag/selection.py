"""Which chunks get embedded and uploaded. No model, no database.

One data file is read: `damaged_reviewed.toml`, the developer's verdicts on damaged documents
(017a-2). Everything else here is pure logic over chunk dicts. `select()` takes a `verdicts`
argument so a test never needs the file, and loading it is cached.

Three independent rules, applied in this order (the order matters for the counts, because each
rule is counted on what survives the one before it):

  1. `dedup_cross_site`  -- one canonical copy of a document that several sites publish.
  2. `classify_skip`     -- drop chunks whose title or URL slug names a skip-list class.
  3. `document_damage`   -- drop documents whose text layer is Preeti damage (step 017a).

NOTHING IS DELETED. A dropped chunk stays in chunks.jsonl and can be embedded later by
changing a rule here; this module only decides what goes into the (size-limited) hosted DB.
Re-enabling something is one line here plus a re-run -- but be clear what the re-run is:
`db.load_chunks --yes` TRUNCATES and reloads, and the vectors come back from the content-addressed
cache rather than the model. Cheap and reversible, not free and not in place.

Chunks are plain dicts as written by processing/chunk.py. The loader adds one key, `site`: the
domain folder the chunk file came from. That is NOT the host in `source_url`: donidcr and
mowcsc both serve their PDFs from giwmscdnone.gov.np, so the URL host cannot tell the two
publishers apart.
"""

from __future__ import annotations

import re
import tomllib
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote, urlparse

from processing.unicode_damage import mark_initial_counts

RULE_CROSS_SITE = "cross_site"
RULE_CLASS = "class"
RULE_DAMAGE = "damage"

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
    # Widened in 017a. The original missed 1,935 chunks (5.3% of the index): English "progress
    # report" phrasings, filenames like Annual_2078_79.pdf, and Nepali phrasings beyond the two
    # below. `annual[_\-\s]?20\d\d` requires a YEAR, so it catches those filenames without
    # eating a hypothetical annual_fee_schedule.pdf. Measured 2026-10-21: +1,787 chunks, none
    # with a service signal in its title.
    # The long-vowel spelling matters: one 560-chunk document titled nothing, whose slug reads
    # वार्षिक प्रगती प्रतिवेदन (long ी, not ि), survived the first widening and was still
    # holding two of smoke question q01's five slots. Hence प्रगत[िी].
    "annual_report": r"वार्षिक प्रतिवेदन|वार्षिक प्रगत[िी]|annual.{0,3}report|प्रगत[िी] प्रतिवेदन"
    r"|progress.{0,3}report|annual.{0,3}progress|annual.{0,3}statement|annual.{0,3}review"
    r"|annual[_\-\s]?20\d\d"
    r"|वार्षिक पुस्तिका|वार्षिक समीक्षा|त्रैमासिक प्रतिवेदन|प्रगत[िी] विवरण",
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
    rule: str | None = None  # RULE_CROSS_SITE, RULE_CLASS or RULE_DAMAGE when dropped
    skip_class: str | None = None  # set only for RULE_CLASS
    # Kept, but only because a human has to look: the document is above DAMAGE_THRESHOLD and its
    # title or slug names service content, and no verdict for it exists yet. Never set on a
    # dropped chunk, and never set once a verdict is recorded.
    held_for_review: bool = False
    # The recorded verdict that decided this chunk, when one applied: "drop", "reocr" or "keep".
    # Set on kept and dropped chunks alike, so a reader can tell a reviewed drop from a plain one.
    verdict: str | None = None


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


# --- Rule 3: documents whose text layer is Preeti damage (017a) ---------------------------
# 014b measured 4,426 chunks, 12.1% of the index, carrying words that open on a combining mark -
# impossible in valid Devanagari, and the signature of Preeti bytes read as Unicode. That text
# cannot answer anything: the worst single document (283 chunks, an OPMCM report) filled all five
# slots of smoke question q08 at the lowest scores in the whole set, 0.46.
#
# THE UNIT IS THE DOCUMENT, not the chunk, for two reasons. Preeti damage is a property of one
# PDF's text layer, so it is near-uniform across that document's chunks. And because the measure
# only sees word-INITIAL corruption it undercounts (see processing/unicode_damage.py), so a
# document measuring 10% is worse than 10% and its apparently clean chunks are not trustworthy
# either. Judging each chunk alone would keep exactly those untrustworthy chunks.
#
# Developer decisions, 2026-10-21: cut at 10%, and hold service content for human review.
# Measured at that cut: 102 documents / 2,900 chunks dropped, 13 documents / 90 chunks held.
DAMAGE_THRESHOLD = 0.10

# Below this many Devanagari words a share is noise: one bad word in eight reads as 12.5%.
MIN_DAMAGE_WORDS = 50

# Service content in CLAUDE.md's keep-list terms. A damaged document whose title or slug carries
# one of these is NOT dropped automatically - it is kept and flagged, because silently deleting a
# fee schedule or an application procedure costs a citizen a wasted trip to an office. The flag is
# the point: the developer rules on a short list instead of a rule guessing on their behalf.
SERVICE_SIGNALS = re.compile(
    r"नागरिक बडापत्र|बडापत्र|सेवा|शुल्क|दस्तुर|प्रक्रिया|कार्यविधि|आवश्यक कागजात|निवेदन|फारम|"
    # The English alternatives need word boundaries. Without them, IGNORECASE `form` matches
    # "Information", "platform" and "performance", and `fee` matches "feedback", so English-titled
    # damaged documents would be held back on a false signal and pad the list a human has to read.
    # The Devanagari alternatives need no boundary: Devanagari is not word-delimited this way, and
    # these words do not sit inside unrelated longer words in our corpus.
    r"\b(?:citizen charter|service|fee|procedure|form|application|required document)s?\b",
    re.IGNORECASE,
)


def document_damage(chunks: list[dict]) -> dict[str, float]:
    """source_url -> share of its Devanagari words that open on an illegal combining mark.

    A document with fewer than MIN_DAMAGE_WORDS Devanagari words is left OUT of the mapping
    rather than given a 0.0, so "not judged" and "judged clean" stay different things.
    """
    totals: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for chunk in chunks:
        words, bad = mark_initial_counts(chunk.get("text"))
        total = totals[chunk["source_url"]]
        total[0] += words
        total[1] += bad
    return {
        url: bad / words for url, (words, bad) in totals.items() if words >= MIN_DAMAGE_WORDS
    }


def has_service_signal(chunk: dict) -> bool:
    """Does this chunk's title or decoded URL slug name service content?"""
    haystack = f"{chunk.get('title') or ''}\n{decoded_slug(chunk.get('source_url') or '')}"
    return bool(SERVICE_SIGNALS.search(haystack))


# --- The human verdicts on damaged documents (017a-2) -------------------------------------
# The damage rule holds service content back for a human instead of dropping it. This is where
# that verdict lives, as dated data with a reason, rather than in somebody's memory.
#
# A verdict applies to ANY document the damage rule would drop, not only a held one, so it is
# also the way to rescue a damaged document the rule gets wrong.
DAMAGE_VERDICTS_PATH = Path(__file__).resolve().parent / "damaged_reviewed.toml"

VERDICT_DROP = "drop"      # not worth repairing: never embed it
VERDICT_REOCR = "reocr"    # real service content, too damaged to trust: drop AND queue for OCR
VERDICT_KEEP = "keep"      # readable enough to index as it stands
_ALLOWED_VERDICTS = frozenset({VERDICT_DROP, VERDICT_REOCR, VERDICT_KEEP})

# Exact key sets, not a deny-list. 015c-1 shipped a test that passed on a typo'd TOML section
# because it only checked that loading worked; an exact key set makes a typo an error instead.
_REQUIRED_KEYS = frozenset({"url", "verdict", "reviewed", "reason"})
_OPTIONAL_KEYS = frozenset({"title", "chunks", "damage_share"})


@dataclass(frozen=True)
class DamageVerdict:
    """One reviewed document. `reason` is required: a verdict without one cannot be re-judged."""

    url: str
    verdict: str
    reviewed: str
    reason: str


def _parse_damage_verdicts(raw: dict) -> dict[str, DamageVerdict]:
    """Validate loudly. A silently ignored entry means a document nobody realises is unreviewed."""
    unexpected = set(raw) - {"document"}
    if unexpected:
        raise ValueError(f"unexpected top-level keys in verdict file: {sorted(unexpected)}")
    out: dict[str, DamageVerdict] = {}
    for entry in raw.get("document", []):
        keys = set(entry)
        missing = _REQUIRED_KEYS - keys
        if missing:
            raise ValueError(f"verdict entry missing {sorted(missing)}: {entry.get('url')!r}")
        extra = keys - _REQUIRED_KEYS - _OPTIONAL_KEYS
        if extra:
            raise ValueError(f"unexpected keys {sorted(extra)} in verdict for {entry['url']!r}")
        if entry["verdict"] not in _ALLOWED_VERDICTS:
            raise ValueError(
                f"verdict {entry['verdict']!r} for {entry['url']!r} is not one of "
                f"{sorted(_ALLOWED_VERDICTS)}"
            )
        if not str(entry["reason"]).strip():
            raise ValueError(f"empty reason in verdict for {entry['url']!r}")
        if entry["url"] in out:
            raise ValueError(f"duplicate verdict for {entry['url']!r}")
        out[entry["url"]] = DamageVerdict(
            url=entry["url"],
            verdict=entry["verdict"],
            reviewed=str(entry["reviewed"]),
            reason=entry["reason"],
        )
    return out


@lru_cache(maxsize=1)
def load_damage_verdicts(path: str | None = None) -> dict[str, DamageVerdict]:
    """Read the verdict file. Cached, and a missing file is an empty mapping, not an error:
    a fresh checkout with no reviews yet must still select."""
    target = Path(path) if path else DAMAGE_VERDICTS_PATH
    if not target.exists():
        return {}
    return _parse_damage_verdicts(tomllib.loads(target.read_text(encoding="utf-8")))


def select(
    chunks: list[dict], *, verdicts: dict[str, DamageVerdict] | None = None
) -> list[Decision]:
    """Apply all three rules. One Decision per input chunk, cross-site drops first, then the rest
    in input order, so counts can be audited by rule and class.

    The damage share is computed over the chunks that survive rule 2, not over every chunk.
    Be precise about what that buys, because the obvious claim is wrong: the share is keyed on
    `source_url`, so one document can never affect another's arithmetic whatever the order.
    And today every chunk of a document gets the SAME class verdict, because `classify_skip`
    reads only the title and the URL slug, which are document-level (measured 2026-10-21: 0 of
    10,179 documents carry more than one title or get more than one verdict). So on today's data
    the order changes nothing at all.

    It is written this way for the case that is coming, not the one we have: if a later chunker
    ever titles chunks individually (012 cannot today), one PDF could have a tender-titled chunk
    dropped while its siblings survive, and counting the dropped chunk's damage would then move
    the surviving chunks' share. `test_damage_is_measured_only_on_chunks_that_survive_the_class_rule`
    builds exactly that document, so the guard exists before the chunker does.
    """
    survivors, cross_dropped = dedup_cross_site(chunks)
    decisions = [Decision(c, False, RULE_CROSS_SITE) for c in cross_dropped]

    classes = {id(c): classify_skip(c) for c in survivors}
    damage = document_damage([c for c in survivors if classes[id(c)] is None])
    reviews = load_damage_verdicts() if verdicts is None else verdicts

    for chunk in survivors:
        cls = classes[id(chunk)]
        if cls is not None:
            decisions.append(Decision(chunk, False, RULE_CLASS, cls))
            continue
        # .get, not [...]: a document too short to judge is absent from the mapping and kept.
        share = damage.get(chunk["source_url"], 0.0)
        if share < DAMAGE_THRESHOLD:
            decisions.append(Decision(chunk, True))
            continue
        # Above the cut. A recorded verdict wins over both the service signal and the rule,
        # because a human looked at this exact document.
        reviewed = reviews.get(chunk["source_url"])
        if reviewed is None:
            if has_service_signal(chunk):
                decisions.append(Decision(chunk, True, held_for_review=True))
            else:
                decisions.append(Decision(chunk, False, RULE_DAMAGE))
        elif reviewed.verdict == VERDICT_KEEP:
            decisions.append(Decision(chunk, True, verdict=VERDICT_KEEP))
        else:
            # drop and reocr both leave the index; reocr additionally lands on the OCR worklist.
            decisions.append(Decision(chunk, False, RULE_DAMAGE, verdict=reviewed.verdict))
    return decisions


def reocr_queue(decisions: list[Decision]) -> list[dict]:
    """Documents a verdict marked `reocr`: real service content, dropped until step 009 repairs it.

    These are NOT lost content, they are queued content, and that distinction only survives if
    something prints it. One entry per document.
    """
    seen: dict[str, dict] = {}
    for d in decisions:
        if d.verdict != VERDICT_REOCR:
            continue
        url = d.chunk["source_url"]
        entry = seen.setdefault(
            url, {"source_url": url, "title": d.chunk.get("title") or "", "chunks": 0}
        )
        entry["chunks"] += 1
    return sorted(seen.values(), key=lambda e: -e["chunks"])


def held_for_review(decisions: list[Decision]) -> list[dict]:
    """The damaged service documents a human has NOT yet ruled on. One entry per document.

    A document with a recorded verdict never appears here, so this list shrinks to empty as
    reviews land, and a new crawl refills it.
    """
    seen: dict[str, dict] = {}
    for d in decisions:
        if not d.held_for_review:
            continue
        url = d.chunk["source_url"]
        entry = seen.setdefault(
            url, {"source_url": url, "title": d.chunk.get("title") or "", "chunks": 0}
        )
        entry["chunks"] += 1
    return sorted(seen.values(), key=lambda e: -e["chunks"])


def kept_chunks(decisions: list[Decision]) -> list[dict]:
    return [d.chunk for d in decisions if d.kept]
