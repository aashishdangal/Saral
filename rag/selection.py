"""Which chunks get embedded and uploaded. No model, no database.

One data file is read: `damaged_reviewed.toml`, the developer's verdicts on damaged documents
(017a-2). Everything else here is pure logic over chunk dicts. `select()` takes a `verdicts`
argument so a test never needs the file, and loading it is cached.

Six independent rules, applied in this order (the order matters for the counts, because each
rule is counted on what survives the one before it):

  1. `dedup_cross_site`  -- one canonical copy of a document that several sites publish.
  2. `classify_skip`     -- drop chunks whose title or URL slug names a skip-list class.
  3. `document_damage`   -- drop documents whose text layer is Preeti damage (step 017a).
  4. `document_raw_preeti` -- drop non-OCR documents that are unconverted Preeti (step 017c-2).
  5. `document_personal_data` -- drop documents that are rosters or sanctions lists (step 017f).
  6. `superseded`        -- drop documents a human ruled outdated (step 017h).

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

from processing.legacy_text import detect_preeti
from processing.unicode_damage import mark_initial_counts

RULE_CROSS_SITE = "cross_site"
RULE_CLASS = "class"
RULE_DAMAGE = "damage"
RULE_RAW_PREETI = "raw_preeti"
RULE_PERSONAL_DATA = "personal_data"
RULE_SUPERSEDED = "superseded"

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
    # RULE_CROSS_SITE, RULE_CLASS, RULE_DAMAGE, RULE_RAW_PREETI, RULE_PERSONAL_DATA or RULE_SUPERSEDED
    rule: str | None = None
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


# --- Rule 4: documents that are raw, unconverted Preeti (017c-2) ----------------------------
# CLAUDE.md: "Never send unconverted Preeti text to embeddings." Step 017c-1 found ~11 documents
# (~313 chunks) where it happens anyway: 008c's whole-document detect_preeti gate is diluted by
# the Unicode part of a mixed document (or vetoed by accidental English "stopwords"), so the
# raw text layer was routed `usable`. This rule is a SAFETY FLOOR, not a repair: it only stops the
# gibberish reaching the index. Recovery (re-OCR) is step 017d.
#
# Four constraints, each from a measurement in 017c-1 / 017c-2:
#  1. NON-OCR ONLY. 15 OCR documents (60 chunks) are detect_preeti false positives - English
#     passport/name tables and Tesseract noise, which fire on `; [ ] |`. Dropping them loses
#     real content, so OCR chunks never count and are never dropped by this rule.
#  2. THE TRIGGER IS DOCUMENT-LEVEL, on a LINE-level count (like the damage rule). It
#     deliberately does NOT reuse the whole-document detect_preeti gate; that is the gate that
#     failed, because a Preeti run in a mostly-Unicode document dilutes it.
#  3. A MINIMUM COUNT of Preeti lines, because lone false-positive lines exist (a price table,
#     a docx quotation, a `{{ member.name }}` template).
#  4. NO review escape hatch: raw Preeti is unusable as it stands.
#
# THE REMOVAL UNIT DEPENDS ON DENSITY (017c-2 revision). Whole-document removal over-reached: of
# 826 chunks it first dropped, 499 contained no Preeti line at all (Report_hprat6w is an OPMCM
# progress report with a Preeti TITLE PAGE and 181 clean Unicode chunks).
#   dense  (share >= RAW_PREETI_DENSE_SHARE): the document IS Preeti; drop every chunk of it.
#   sparse (share <  RAW_PREETI_DENSE_SHARE): a delimited run (title page, annex); drop only the
#          chunks that contain a Preeti line. Clean neighbours stay, and no Preeti is embedded.
#
# MEASURED (31,307 kept chunks, non-OCR documents with at least MIN_PREETI_LINES Preeti lines,
# Preeti-line share sorted):
#   sparse: Report_hprat6w .004 | Standing-List .014 | Standing-List-Revised .015
#           | Sanction_List(2) .046 | Drug_Users_Survey .058 | Sanction_List760506 .096
#           | school-notice .145 | 1712154002_82 .146 | moha directory pair .149/.156
#           <-- nothing measured between .156 and .244 -->
#   dense:  ssf quarterly-2077 .244 | employer-reg .261 | jawan .322 | opmcm `2` .408
#           | opmcm `11` .447 | HIV poster .520 | mowcsc .805
# THE GAP, NOT THE VALUE, IS THE EVIDENCE: any cut in .156-.244 gives the same result today.
# Sanction_List(2) is NOT Preeti (an English UN list whose columns interleaved); the rule's name
# over-claims for it, but its flagged text is unusable either way, so it is not special-cased.
RAW_PREETI_DENSE_SHARE = 0.20
# 10, not 12: a sparse false positive now costs a few chunks, not a document, so the count can
# be sensitive. Measured 12 -> 11 -> 10: 11 adds only junk (Sanction_List760506, school-notice);
# 10 adds the ssf quarterly report (3 chunks, one holding real Preeti) and ONE chunk each of the
# two moha directory pages - the chunk of unrendered `{{ member.name }}` template debris, a
# designation list and the site footer. Judged junk, and not Preeti either way; the other 13
# chunks of each directory page stay.
MIN_PREETI_LINES = 10
# Guard for a future huge document with a few stray hits among thousands of lines. The smallest
# genuine share is Report_hprat6w at 0.0035, so 0.002 decides nothing measured today.
MIN_PREETI_LINE_SHARE = 0.002
# A line shorter than this is too short to judge: detect_preeti needs a few characters of text.
MIN_LINE_CHARS = 20


def preeti_lines(text: str | None) -> tuple[int, int]:
    """(preeti_lines, judged_lines) in one chunk's text. Public: processing/ocr_gate.py uses it."""
    hits = judged = 0
    for line in (text or "").splitlines():
        if len("".join(line.split())) < MIN_LINE_CHARS:
            continue
        judged += 1
        # detect_preeti returns a dict, which is always truthy: read the flag.
        if detect_preeti(line)["is_preeti"]:
            hits += 1
    return hits, judged


_preeti_lines = preeti_lines  # old private name, kept so existing callers do not change


def document_raw_preeti(chunks: list[dict]) -> dict[str, tuple[int, int]]:
    """source_url -> (preeti_lines, judged_lines) for documents that count as raw Preeti.

    Only non-OCR chunks are read (constraint 1). A document below the line count or share is
    left OUT of the mapping, as document_damage() leaves out a document too short to judge.
    """
    totals: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for chunk in chunks:
        if chunk.get("is_ocr"):
            continue
        hits, judged = _preeti_lines(chunk.get("text"))
        total = totals[chunk["source_url"]]
        total[0] += hits
        total[1] += judged
    return {
        url: (hits, lines)
        for url, (hits, lines) in totals.items()
        if hits >= MIN_PREETI_LINES and hits / lines >= MIN_PREETI_LINE_SHARE
    }


def is_dense_preeti(hits: int, lines: int) -> bool:
    """Is the whole document Preeti (drop all of it) rather than a Preeti run inside it?"""
    return hits / lines >= RAW_PREETI_DENSE_SHARE


# --- Rule 5: documents that publish third-party personal data (017f) ------------------------
# The index is public and answers are shown to strangers, so a document that is a list of named
# people (with passport numbers or dates of birth) must not be searchable at all. Two shapes were
# measured in the corpus (2026-10-22): rosters carrying passport numbers, and sanctions lists.
#
# THE UNIT IS THE DOCUMENT, applied by source_url. Every chunk of a matching document goes, not
# only the chunks that match the pattern: a different slice of the same roster carries names and
# parents' names with no visible passport number, and is the same hazard. Judging chunk by chunk
# would keep exactly those slices.
#
# Like rule 4 there is NO review escape hatch: a hold or a "keep" damage verdict is a ruling about
# damage, not about privacy, so this rule overrides both.
PASSPORT_TOKEN = re.compile(r"PA\d{7}")

# 3 DISTINCT tokens in one chunk. Distinct, not a count: one passport number repeated three times
# is a person mentioned thrice, not a list. DEVELOPER DECISION, 2026-10-22: the 8 documents that
# carry only 1-2 tokens and have no roster chunk are deliberately NOT dropped; this threshold is
# what spares them. Measured today: 64 documents are rosters.
MIN_ROSTER_TOKENS = 3

# Sanctions lists ("Date of birth / Place of birth" entries). The SHIPPED rule is `DOB:` AND
# `POB:`, case-sensitive, both required. `a.k.a.` is NOT a marker this rule uses.
# Measured 2026-10-22 on the 30,894-chunk index: this rule matched 36 chunks in 5 documents,
# which reproduces the figure docs/PROGRESS.md already recorded.
# A looser variant that ALSO accepted `a.k.a.` and matched case-insensitively hit 190 chunks in
# 14 documents, over-matching ordinary prose that happens to contain "a.k.a." - that is why the
# rule is case-sensitive and does not use it. Do not add re.IGNORECASE.
SANCTIONS_MARKERS = ("DOB:", "POB:")


def document_roster(chunks: list[dict]) -> set[str]:
    """source_urls where ANY single chunk holds MIN_ROSTER_TOKENS or more distinct passport numbers."""
    return {
        c["source_url"]
        for c in chunks
        if len(set(PASSPORT_TOKEN.findall(c.get("text") or ""))) >= MIN_ROSTER_TOKENS
    }


def document_sanctions(chunks: list[dict]) -> set[str]:
    """source_urls where ANY single chunk contains both `DOB:` and `POB:` (case-sensitive)."""
    return {
        c["source_url"]
        for c in chunks
        if all(marker in (c.get("text") or "") for marker in SANCTIONS_MARKERS)
    }


def document_personal_data(chunks: list[dict]) -> set[str]:
    """source_urls of every document that rule 5 removes whole (rosters and sanctions lists)."""
    # sanctions_labelled is wired in by 017g-2: the domestic designated-persons PDF has `DOB:`
    # but no `POB:`, so the DOB+POB test alone never fires on it.
    return document_roster(chunks) | document_sanctions(chunks) | document_sanctions_labelled(chunks)


# --- 017g-1: CANDIDATE detectors for personal data that rule 5 misses (audit only) -----------
# Only `document_sanctions_labelled` is enforced (017g-2, via document_personal_data); the other
# signals only PROPOSE documents for a human, whose rulings live in personal_data_reviewed.toml.
# Measured by the planner on the local index:
#   - moha's domestic "Amendment_to_the_list_of_Designated_Persons" PDF uses `Name:`, `DOB:`,
#     `Place of Birth:`, `PP. No:`, `NIC:`, `Citizenship:` - 354 `DOB:`, ZERO `POB:`, so rule 5's
#     DOB-and-POB test never fires on it.
#   - OCR'd candidate shortlists (e.g. shortlistfinal_compressed) are unlabelled table rows:
#     `serial | roll no | NAME | parents | district, municipality`.
#   - interview schedules carry `बाबुको नाम` / `बाजेको नाम` / `रोल नं` column headers.
#   - FALSE POSITIVES to keep visible: the passport and citizenship regulations and procedure
#     documents hold `जन्म मिति` / `बाबुको नाम` as FORM FIELDS. They are core service documents,
#     which is why a lone label is never enough: the signals are counted, and the report applies
#     thresholds.
SANCTIONS_EXTRA_MARKERS = ("PP. No", "NIC:", "Place of Birth:")

# Line = serial (Latin or Devanagari digits) | 3-7 digit roll number | ... A form field or a
# prose sentence does not look like this; a person table row does.
TABULAR_PERSON_ROW = re.compile(r"^\s*[0-9०-९]+\s*\|\s*[0-9०-९]{3,7}\s*\|", re.MULTILINE)
LOCAL_LEVEL_WORDS = ("नगरपालिका", "गाउँपालिका")
RELATIVE_ROLL_LABELS = ("बाबुको नाम", "बुबाको नाम", "बाजेको नाम", "रोल नं", "Roll No")
BIRTH_DATE_LABELS = ("जन्म मिति", "Date of Birth")

# Title / decoded-URL words that name list-like documents. Case-insensitive (Latin words only
# have case); this flag is the weakest signal and exists to surface unlabelled lists.
PERSONAL_DATA_TITLE_KEYWORDS = re.compile(
    "shortlist|short list|संक्षिप्त सू|नतिजा|result|उम्मेदवार|candidate|merit|designated|"
    "sanction|selected|छनौट|सिफारिस|योग्यताक्रम|सरूवा|काज|नामावली",
    re.IGNORECASE,
)


def document_sanctions_labelled(chunks: list[dict]) -> set[str]:
    """source_urls where ANY chunk has `DOB:` AND one of `PP. No`, `NIC:`, `Place of Birth:`.

    Catches the domestic designated-persons layout that has no `POB:`. Case-sensitive, like rule 5.
    """
    return {
        c["source_url"]
        for c in chunks
        if "DOB:" in (c.get("text") or "")
        and any(m in (c.get("text") or "") for m in SANCTIONS_EXTRA_MARKERS)
    }


def title_keyword_hit(chunk: dict) -> bool:
    """Does the chunk's title or decoded URL slug contain a list-like keyword?"""
    haystack = f"{chunk.get('title') or ''}\n{decoded_slug(chunk.get('source_url') or '')}"
    return bool(PERSONAL_DATA_TITLE_KEYWORDS.search(haystack))


def personal_data_signals(chunks: list[dict]) -> dict[str, dict[str, int]]:
    """source_url -> signal counts. Counts only; the text is never returned.

    Keys: tabular_rows, local_level_words, relative_labels_max (most DISTINCT relative/roll
    labels inside ONE chunk), birth_date_labels, sanctions_labelled_chunks, roster_chunks,
    title_keyword (0/1).
    """
    out: dict[str, dict[str, int]] = {}
    for c in chunks:
        text = c.get("text") or ""
        s = out.setdefault(
            c["source_url"],
            dict.fromkeys(
                (
                    "tabular_rows", "local_level_words", "relative_labels_max",
                    "birth_date_labels", "sanctions_labelled_chunks", "roster_chunks",
                    "title_keyword",
                ),
                0,
            ),
        )
        s["tabular_rows"] += len(TABULAR_PERSON_ROW.findall(text))
        s["local_level_words"] += sum(text.count(w) for w in LOCAL_LEVEL_WORDS)
        s["relative_labels_max"] = max(
            s["relative_labels_max"], sum(1 for w in RELATIVE_ROLL_LABELS if w in text)
        )
        s["birth_date_labels"] += sum(text.count(w) for w in BIRTH_DATE_LABELS)
        if document_sanctions_labelled([c]):
            s["sanctions_labelled_chunks"] += 1
        if len(set(PASSPORT_TOKEN.findall(text))) >= MIN_ROSTER_TOKENS:
            s["roster_chunks"] += 1
        if title_keyword_hit(c):
            s["title_keyword"] = 1
    return out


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


# --- The human verdicts on personal data (017g-2) -------------------------------------------
# Same shape as the damage file, different meaning: only "drop" acts. See the file's header.
PERSONAL_DATA_VERDICTS_PATH = Path(__file__).resolve().parent / "personal_data_reviewed.toml"
_PD_ALLOWED_VERDICTS = frozenset({VERDICT_DROP, VERDICT_KEEP})
_PD_REQUIRED_KEYS = frozenset({"url", "verdict", "reviewed", "reason"})
_PD_OPTIONAL_KEYS = frozenset({"title", "chunks"})


@dataclass(frozen=True)
class PersonalDataVerdict:
    url: str
    verdict: str
    reviewed: str
    reason: str


def _parse_personal_data_verdicts(raw: dict) -> dict[str, PersonalDataVerdict]:
    """Validate loudly, exact key sets: a typo'd key must be an error, not a skipped drop."""
    unexpected = set(raw) - {"document"}
    if unexpected:
        raise ValueError(f"unexpected top-level keys in verdict file: {sorted(unexpected)}")
    out: dict[str, PersonalDataVerdict] = {}
    for entry in raw.get("document", []):
        keys = set(entry)
        missing = _PD_REQUIRED_KEYS - keys
        if missing:
            raise ValueError(f"verdict entry missing {sorted(missing)}: {entry.get('url')!r}")
        extra = keys - _PD_REQUIRED_KEYS - _PD_OPTIONAL_KEYS
        if extra:
            raise ValueError(f"unexpected keys {sorted(extra)} in verdict for {entry['url']!r}")
        if entry["verdict"] not in _PD_ALLOWED_VERDICTS:
            raise ValueError(
                f"verdict {entry['verdict']!r} for {entry['url']!r} is not one of "
                f"{sorted(_PD_ALLOWED_VERDICTS)}"
            )
        if not str(entry["reason"]).strip():
            raise ValueError(f"empty reason in verdict for {entry['url']!r}")
        if entry["url"] in out:
            raise ValueError(f"duplicate verdict for {entry['url']!r}")
        out[entry["url"]] = PersonalDataVerdict(
            url=entry["url"],
            verdict=entry["verdict"],
            reviewed=str(entry["reviewed"]),
            reason=entry["reason"],
        )
    return out


@lru_cache(maxsize=1)
def load_personal_data_verdicts(path: str | None = None) -> dict[str, PersonalDataVerdict]:
    """Read the personal-data verdict file. Missing file = empty mapping."""
    target = Path(path) if path else PERSONAL_DATA_VERDICTS_PATH
    if not target.exists():
        return {}
    return _parse_personal_data_verdicts(tomllib.loads(target.read_text(encoding="utf-8")))


# --- The human verdicts on superseded documents (017h) --------------------------------------
# Same file shape as the personal-data one, different meaning: see superseded_reviewed.toml.
# Mirrored rather than shared so the personal-data parser's behaviour cannot change by accident.
SUPERSEDED_VERDICTS_PATH = Path(__file__).resolve().parent / "superseded_reviewed.toml"


@dataclass(frozen=True)
class SupersededVerdict:
    url: str
    verdict: str
    reviewed: str
    reason: str


def _parse_superseded_verdicts(raw: dict) -> dict[str, SupersededVerdict]:
    """Validate loudly, exact key sets: a typo'd key must be an error, not a skipped drop."""
    unexpected = set(raw) - {"document"}
    if unexpected:
        raise ValueError(f"unexpected top-level keys in verdict file: {sorted(unexpected)}")
    out: dict[str, SupersededVerdict] = {}
    for entry in raw.get("document", []):
        keys = set(entry)
        missing = _PD_REQUIRED_KEYS - keys
        if missing:
            raise ValueError(f"verdict entry missing {sorted(missing)}: {entry.get('url')!r}")
        extra = keys - _PD_REQUIRED_KEYS - _PD_OPTIONAL_KEYS
        if extra:
            raise ValueError(f"unexpected keys {sorted(extra)} in verdict for {entry['url']!r}")
        if entry["verdict"] not in _PD_ALLOWED_VERDICTS:
            raise ValueError(
                f"verdict {entry['verdict']!r} for {entry['url']!r} is not one of "
                f"{sorted(_PD_ALLOWED_VERDICTS)}"
            )
        if not str(entry["reason"]).strip():
            raise ValueError(f"empty reason in verdict for {entry['url']!r}")
        if entry["url"] in out:
            raise ValueError(f"duplicate verdict for {entry['url']!r}")
        out[entry["url"]] = SupersededVerdict(
            url=entry["url"],
            verdict=entry["verdict"],
            reviewed=str(entry["reviewed"]),
            reason=entry["reason"],
        )
    return out


@lru_cache(maxsize=1)
def load_superseded_verdicts(path: str | None = None) -> dict[str, SupersededVerdict]:
    """Read the superseded verdict file. Missing file = empty mapping."""
    target = Path(path) if path else SUPERSEDED_VERDICTS_PATH
    if not target.exists():
        return {}
    return _parse_superseded_verdicts(tomllib.loads(target.read_text(encoding="utf-8")))


def select(
    chunks: list[dict],
    *,
    verdicts: dict[str, DamageVerdict] | None = None,
    personal_verdicts: dict[str, PersonalDataVerdict] | None = None,
    superseded_verdicts: dict[str, SupersededVerdict] | None = None,
) -> list[Decision]:
    """Apply all six rules. One Decision per input chunk, cross-site drops first, then the rest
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
            # 017d-2: the `reocr` verdict is lifted ONLY on evidence. The verdict is consulted below
            # solely for a document above the cut, so a document whose chunks now come from a
            # reviewed OCR record with at least one gate-passed page, and whose OCR text measures
            # under the cut, simply stays. It is marked, so reocr_queue and the report can tell
            # "recovered" from "never queued". Damaged OCR (share above the cut) falls through to
            # the branch below and drops again, still queued: it is not recovered.
            recovered = ocr_recovered(chunk) and _is_reocr(reviews, chunk)
            decisions.append(Decision(chunk, True, verdict=VERDICT_REOCR if recovered else None))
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

    # Rule 4 is a final pass over what rules 1-3 kept, and it overrides a hold or a "keep"
    # verdict: those are rulings about DAMAGE, and raw Preeti has no escape hatch. Chunks the
    # earlier rules already dropped keep their original reason so the per-rule counts add up.
    # Measured on the chunks that survive rule 3, matching how rule 3 is measured on rule 2's.
    kept_so_far = [d.chunk for d in decisions if d.kept]
    preeti_docs = document_raw_preeti(kept_so_far)
    out = []
    for d in decisions:
        stats = preeti_docs.get(d.chunk["source_url"])
        # Dense: every chunk goes. Sparse: only a chunk holding a Preeti line goes.
        if (
            d.kept
            and stats is not None
            and not d.chunk.get("is_ocr")
            and (is_dense_preeti(*stats) or _preeti_lines(d.chunk.get("text"))[0] > 0)
        ):
            d = Decision(d.chunk, False, RULE_RAW_PREETI)
        out.append(d)

    # Rule 5 is the last pass, by source_url, over what rules 1-4 kept. The detectors read only
    # surviving chunks (as rule 4 does), and every surviving chunk of a matching document goes,
    # including siblings with no pattern of their own. Overrides a hold or "keep" verdict; chunks
    # already dropped keep their original reason.
    # Rule 5 = roster | sanctions (DOB:+POB:) | sanctions_labelled (DOB: + PP. No/NIC:/Place of
    # Birth:, the domestic layout) | every reviewed "drop" URL. 017g-2 (2026-10-29): the reviewed
    # list is 50 documents / 624 chunks; with the widened detector the local index went
    # 30,451 -> 29,827 kept chunks.
    personal_docs = document_personal_data([d.chunk for d in out if d.kept])
    # Reviewed drops (017g-2) join the pattern detectors. Only "drop" counts: a "keep" is
    # documentation of a false positive and never rescues a document a detector catches.
    reviewed_pd = load_personal_data_verdicts() if personal_verdicts is None else personal_verdicts
    personal_docs |= {u for u, v in reviewed_pd.items() if v.verdict == VERDICT_DROP}
    after_5 = [
        Decision(d.chunk, False, RULE_PERSONAL_DATA)
        if d.kept and d.chunk["source_url"] in personal_docs
        else d
        for d in out
    ]

    # Rule 6 (017h): a reviewed "superseded" document leaves whole. Whether a document is
    # outdated is a HUMAN ruling, not a detector: an old brochure's text looks exactly like a
    # current one's, so only a dated verdict can say it was replaced. Runs last, over chunks still
    # kept; chunks an earlier rule dropped keep their original reason. Only "drop" acts.
    reviewed_old = load_superseded_verdicts() if superseded_verdicts is None else superseded_verdicts
    old_docs = {u for u, v in reviewed_old.items() if v.verdict == VERDICT_DROP}
    return [
        Decision(d.chunk, False, RULE_SUPERSEDED)
        if d.kept and d.chunk["source_url"] in old_docs
        else d
        for d in after_5
    ]


def ocr_recovered(chunk: dict) -> bool:
    """Does this chunk come from a gated OCR record with at least one gate-passed page used?

    `ocr_gate` is written by processing/chunk.py only for records OCR'd under the readability
    gate (017d), so step 009's older OCR chunks never count as evidence.
    """
    gate = chunk.get("ocr_gate")
    return bool(chunk.get("is_ocr")) and isinstance(gate, dict) and gate.get("pages_used", 0) >= 1


def _is_reocr(reviews: dict[str, DamageVerdict], chunk: dict) -> bool:
    reviewed = reviews.get(chunk["source_url"])
    return reviewed is not None and reviewed.verdict == VERDICT_REOCR


def recovered_reocr(decisions: list[Decision]) -> list[dict]:
    """`reocr` documents that now have kept OCR chunks (so they left the queue). One per document."""
    seen: dict[str, dict] = {}
    for d in decisions:
        if d.verdict != VERDICT_REOCR or not d.kept:
            continue
        url = d.chunk["source_url"]
        entry = seen.setdefault(
            url, {"source_url": url, "title": d.chunk.get("title") or "", "chunks": 0}
        )
        entry["chunks"] += 1
    return sorted(seen.values(), key=lambda e: -e["chunks"])


def reocr_queue(decisions: list[Decision]) -> list[dict]:
    """Documents a verdict marked `reocr`: real service content, dropped until step 009 repairs it.

    These are NOT lost content, they are queued content, and that distinction only survives if
    something prints it. One entry per document. A document whose chunks are KEPT (017d-2: now
    recovered from a reviewed OCR record) is no longer queued; see recovered_reocr().
    """
    seen: dict[str, dict] = {}
    for d in decisions:
        if d.verdict != VERDICT_REOCR or d.kept:
            continue
        url = d.chunk["source_url"]
        entry = seen.setdefault(
            url, {"source_url": url, "title": d.chunk.get("title") or "", "chunks": 0}
        )
        entry["chunks"] += 1
    return sorted(seen.values(), key=lambda e: -e["chunks"])


def unaccounted_reocr(
    decisions: list[Decision], verdicts: dict[str, DamageVerdict] | None = None
) -> list[str]:
    """`reocr` URLs that are neither kept (recovered) nor in the worklist: content that vanished.

    A reviewed re-OCR document must always be somewhere a person can see it. If it has no chunk
    in this run at all (say it was never chunked), it is in neither list and nobody would know.
    """
    reviews = load_damage_verdicts() if verdicts is None else verdicts
    accounted = {e["source_url"] for e in recovered_reocr(decisions)}
    accounted |= {e["source_url"] for e in reocr_queue(decisions)}
    return sorted(u for u, v in reviews.items() if v.verdict == VERDICT_REOCR and u not in accounted)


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
