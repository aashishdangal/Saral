"""Decide what is duplicated, and which single copy is canonical (decide only, never edit text).

Pure functions over strings and small dicts; no file access. Never returns repaired text: like
routing.py (008c), the output is a PLAN that step 012 (chunking) reads.

Four situations, in order of how sure we are:
1. Exact duplicates: the same body_sha256 under several URLs. Provably identical, collapsed.
2. The shared body: blocks that 007a found on many pages (here: the whole site FAQ, embedded in
   every /process/ page). Identified by the sha256 of each block's text, so "identical" is a
   proof, not a similarity score. Kept once, on one canonical record; the other carriers strip it.
3. Which text is authoritative for a document: OCR, a safe Preeti conversion, or the text layer.
4. Near-duplicates: REPORTED, never collapsed. Several citizen-charter PDFs look like
   differently-dated versions of one document. Merging them silently could publish a superseded
   fee, so a person decides.
"""

from __future__ import annotations

import hashlib
import string
from collections import Counter

# `authoritative_text` values, and the `reason` codes that explain the verdict.
TEXT, OCR, PREETI = "text", "ocr", "preeti"
REASON_QUARANTINED = "quarantined"
REASON_OCR_INCOMPLETE = "ocr_incomplete"
REASON_OCR_MISSING = "ocr_missing"
REASON_PREETI_MISSING = "preeti_missing"
REASON_ROUTE_UNKNOWN = "route_unknown"
REASON_OCR = "ocr_supersedes_text_layer"
REASON_PREETI = "preeti_converted"
REASON_CANONICAL_SHARED = "canonical_shared_body"
REASON_STRIPPED = "shared_body_stripped"
REASON_EXACT_DUPLICATE = "exact_duplicate_collapsed"
REASON_UNIQUE = "unique_text"

# 008c route values (quality/routes.json). 008c does not route HTML pages today; dedup_run's
# load_routes gives an unrouted HTML page ROUTE_USABLE and refuses any other HTML route, so
# build_plan sees one route per record and has no special case for HTML.
ROUTE_OCR, ROUTE_PREETI, ROUTE_USABLE = "ocr", "preeti_convert", "usable"

# Punctuation to trim from the ends of a token before shingling. "।" is the Devanagari danda
# (the full stop); without it "सेवा" and "सेवा।" would be different words.
_TOKEN_PUNCTUATION = string.punctuation + "।॥"


class DedupError(ValueError):
    """The inputs break a precondition this step relies on; nothing should be trusted."""


# ------------------------------------------------------------------ 1. exact duplicates --------


def group_exact_duplicates(rows: list[dict]) -> dict[str, list[str]]:
    """body_sha256 -> every URL that served it, sorted. The first URL is the canonical one.

    That refusal IS now resolved (2026-10-19). 007a and 007b write one record per body and carry
    the other URLs on it as `duplicate_urls`, which is what this reads. 11 of 17 Phase 1 sites
    serve one body from more than one kept URL -- immigration.gov.np 173 times -- so a group with
    several URLs is the normal case now, not a future one. "Lowest URL first" is a CHOSEN rule
    (any fixed order would do); what matters is that it is deterministic and no URL is dropped.
    """
    urls: dict[str, set[str]] = {}
    for row in rows:
        found = urls.setdefault(row["body_sha256"], set())
        found.add(row["url"])
        found.update(row.get("duplicate_urls") or [])
    return {sha: sorted(found) for sha, found in sorted(urls.items())}


# ------------------------------------------------------- 3. which text is authoritative --------


def choose_authoritative(route: str | None, ocr: dict | None, preeti: dict | None) -> dict:
    """Which of a document's three possible texts step 012 should chunk.

    `route` is what 008c decided for this document (None = 008c never routed it). `ocr` /
    `preeti` are the sidecar entries for this document, or None when 009 / 008d produced none.
    OCR beats a damaged text layer by design (009 flagged its record `supersedes_text_layer`).

    The rule is: "008c said this document needs repair, and the repair is not proven good -> it
    does not get chunked." So this FAILS CLOSED in every direction:
    - routed `ocr` but no OCR record (009 skipped or lost it)     -> excluded, `ocr_missing`
    - routed `preeti_convert` but no Preeti record                 -> excluded, `preeti_missing`
    - never routed, or a route this code does not know             -> excluded, `route_unknown`
    - an OCR run that missed pages                                  -> excluded, `ocr_incomplete`
    - a Preeti conversion not marked `safe_to_chunk: True`          -> excluded, `quarantined`
    Without the route, a document whose sidecar record was lost would fall through to its
    gibberish text layer and be chunked silently, which is the worst failure this project has.

    An excluded-because-missing verdict names the text layer as its source: that is the only text
    that exists, and it is the one we refuse to chunk.
    """
    if route not in (ROUTE_OCR, ROUTE_PREETI, ROUTE_USABLE):
        return _verdict(TEXT, False, REASON_ROUTE_UNKNOWN)
    if route == ROUTE_OCR and ocr is None:
        return _verdict(TEXT, False, REASON_OCR_MISSING)
    if route == ROUTE_PREETI and preeti is None:
        return _verdict(TEXT, False, REASON_PREETI_MISSING)
    if ocr is not None:
        if ocr.get("complete") is not True:
            return _verdict(OCR, False, REASON_OCR_INCOMPLETE)
        return _verdict(OCR, True, REASON_OCR)
    if preeti is not None:
        if preeti.get("safe_to_chunk") is not True:
            return _verdict(PREETI, False, REASON_QUARANTINED)
        return _verdict(PREETI, True, REASON_PREETI)
    return _verdict(TEXT, True, REASON_UNIQUE)


def _verdict(source: str, include: bool, reason: str) -> dict:
    return {"authoritative_text": source, "include_in_chunking": include, "reason": reason}


# ------------------------------------------------------------- 2. the shared body --------------


def check_blocks(blocks: list[dict]) -> None:
    """Every block's sha256 must be the sha256 of its text, and its text must be one line.

    This is what lets us collapse automatically: a matching hash proves the text is identical.
    The one-line rule is what lets us find a block inside a page by comparing whole lines
    (007a joins a page's blocks with "\\n"; a block holding "\\n" itself could not be told apart).
    """
    seen: set[str] = set()
    for block in blocks:
        if "\n" in block["text"]:
            raise DedupError(f"shared block {block['sha256']} contains a newline")
        if hashlib.sha256(block["text"].encode("utf-8")).hexdigest() != block["sha256"]:
            raise DedupError(f"shared block {block['sha256']}: sha256 does not match its text")
        if block["sha256"] in seen:
            raise DedupError(f"shared block {block['sha256']} is listed twice")
        seen.add(block["sha256"])


def carried_block_shas(text: str, sha_by_text: dict[str, str]) -> list[str]:
    """The shared blocks that appear in `text` as a whole line, sorted."""
    return sorted({sha_by_text[line] for line in text.split("\n") if line in sha_by_text})


def remove_lines(text: str, drop: set[str]) -> str:
    """`text` without any whole line that is in `drop`."""
    return "\n".join(line for line in text.split("\n") if line not in drop)


def plan_shared_collapse(carriers: dict[str, str], blocks: list[dict]) -> dict:
    """Keep the shared body once. `carriers` is body_sha256 -> page text (HTML pages only).

    CHOSEN RULE, not a measured one (developer decision, 2026-10-12): the whole shared body stays
    on ONE canonical record; every other carrier strips it, and its URL is recorded in
    the canonical record's `shared_body_carrier_urls`. The canonical record is the carrier with the most UNIQUE (non-shared)
    text, ties broken by the lowest body_sha256, so the same input always gives the same pick.

    Why not attribute each FAQ answer to its own /process/ page? That was tried: matching answers
    to page titles got only 12 of 20 right, so a citation built on it would point users to the
    wrong page. One honest canonical copy plus the list of carrier URLs is the reliable option.

    A block is stripped from a carrier only if the canonical record carries it too. Otherwise
    stripping it would delete the only copy. On today's data every carrier has all the blocks,
    so this never fires; it is here so a changed site cannot lose text silently.

    Returns {"canonical_sha256", "strip": {carrier sha: [block sha]}, "alias_shas": [carrier sha]}.
    `strip` has an entry only for carriers that actually lose something.
    """
    check_blocks(blocks)
    sha_by_text = {block["text"]: block["sha256"] for block in blocks}
    all_shared = set(sha_by_text)
    carried = {sha: carried_block_shas(text, sha_by_text) for sha, text in carriers.items()}
    carried = {sha: shas for sha, shas in carried.items() if shas}
    if not carried:
        return {"canonical_sha256": None, "strip": {}, "alias_shas": []}

    def unique_chars(sha: str) -> int:
        return len(remove_lines(carriers[sha], all_shared))

    canonical = min(carried, key=lambda sha: (-unique_chars(sha), sha))
    kept_here = set(carried[canonical])
    strip = {}
    for sha, shas in carried.items():
        if sha == canonical:
            continue
        removable = sorted(set(shas) & kept_here)
        if removable:
            strip[sha] = removable
    return {"canonical_sha256": canonical, "strip": strip, "alias_shas": sorted(strip)}


# --------------------------------------------------------------- 4. near-duplicates ------------


def shingles(text: str, size: int) -> set[tuple[str, ...]]:
    """Overlapping runs of `size` words. Two texts that share many runs share wording and order.

    Plain whitespace tokens (not a regex \\w): \\w treats Devanagari vowel signs as non-letters
    and would cut Nepali words in half. A text shorter than `size` words becomes one shingle.
    """
    tokens = [t for t in (raw.strip(_TOKEN_PUNCTUATION) for raw in text.split()) if t]
    if not tokens:
        return set()
    if len(tokens) <= size:
        return {tuple(tokens)}
    return {tuple(tokens[i : i + size]) for i in range(len(tokens) - size + 1)}


def jaccard(a: set, b: set) -> float:
    """|A and B| / |A or B|: 1.0 = same shingles, 0.0 = nothing in common."""
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def near_duplicate_pairs(
    texts: dict[str, str], size: int, threshold: float, min_shingles: int
) -> list[dict]:
    """Every pair of records whose Jaccard similarity is >= threshold, highest first.

    A text with fewer than `min_shingles` shingles is not compared at all. On the first real run
    ~60 pages were only a title or a date line ("No contents found.", "Updated: <date>"), so many
    of them scored a perfect 1.0 with each other: identical, and meaningless. Similarity needs
    enough text to be evidence.

    Compares every pair: 119 records are 7,021 pairs, which is instant. MinHash / SimHash are the
    APPROXIMATE answer for millions of documents, where all-pairs is impossible; they trade
    exactness for speed, and deliberately are not used here (an approximation could hide the very
    pair we need to see).
    """
    sets = {sha: shingles(text, size) for sha, text in sorted(texts.items())}
    shas = [sha for sha, found in sets.items() if len(found) >= min_shingles]
    pairs = []
    for i, first in enumerate(shas):
        for second in shas[i + 1 :]:
            small, large = sorted((len(sets[first]), len(sets[second])))
            # Jaccard can never exceed small/large, so most pairs are rejected without a set union.
            if small == 0 or small / large < threshold:
                continue
            score = jaccard(sets[first], sets[second])
            if score >= threshold:
                pairs.append({"a_sha256": first, "b_sha256": second, "jaccard": round(score, 4)})
    pairs.sort(key=lambda p: (-p["jaccard"], p["a_sha256"], p["b_sha256"]))
    return pairs


# ------------------------------------------------------------------------ the plan ------------


def build_plan(
    records: list[dict],
    blocks: list[dict],
    ocr: dict[str, dict],
    preeti: dict[str, dict],
    routes: dict[str, str],
    shingle_words: int,
    near_duplicate_jaccard: float,
    min_shingles: int,
) -> dict:
    """Combine the four decisions into one plan, keyed by body_sha256.

    `records`: one dict per indexed row, with url, title_hint, body_sha256, `kind` ("html" or
    "document") and `text` (the 007a/007b text). `ocr` / `preeti`: body_sha256 -> {"text", plus
    "complete" / "safe_to_chunk"}. `routes`: body_sha256 -> 008c route for EVERY record; a record
    missing from it is excluded as `route_unknown` (fail closed, HTML included).
    Nothing is read from disk and no text is changed.
    """
    groups = group_exact_duplicates(records)
    first_row = {}
    for row in sorted(records, key=lambda r: (r["body_sha256"], r["url"])):
        first_row.setdefault(row["body_sha256"], row)

    # Only HTML pages are scanned for the shared body: it is HTML payload text, and a PDF line
    # that happens to equal an FAQ question must not be stripped.
    carriers = {sha: row["text"] for sha, row in first_row.items() if row["kind"] == "html"}
    collapse = plan_shared_collapse(carriers, blocks)
    canonical_sha = collapse["canonical_sha256"]
    sha_by_text = {block["text"]: block["sha256"] for block in blocks}
    text_by_sha = {sha: text for text, sha in sha_by_text.items()}

    entries: dict[str, dict] = {}
    unique_texts: dict[str, str] = {}
    totals = {"before": 0, "after": 0, "stripped": 0, "excluded": 0}
    for sha, row in first_row.items():
        # One path for every record. A hard-coded "HTML is usable" here would override a verdict
        # 008c might one day give an HTML page (see dedup_run.load_routes, which owns that rule).
        verdict = choose_authoritative(routes.get(sha), ocr.get(sha), preeti.get(sha))
        source = verdict["authoritative_text"]
        text = {TEXT: row, OCR: ocr.get(sha), PREETI: preeti.get(sha)}[source]["text"]
        strip = collapse["strip"].get(sha, [])
        kept_text = remove_lines(text, {text_by_sha[s] for s in strip})
        reason = verdict["reason"]
        if verdict["include_in_chunking"] and source == TEXT:
            if sha == canonical_sha:
                reason = REASON_CANONICAL_SHARED
            elif strip:
                reason = REASON_STRIPPED
            elif len(groups[sha]) > 1:
                reason = REASON_EXACT_DUPLICATE
        # Two different things, kept apart because 012 treats them differently: byte-identical
        # copies (safe to treat as "the same page") vs different pages that merely embed the same
        # shared body (real pages, not to be dropped as "same content").
        duplicates = list(groups[sha][1:])
        carriers_of_body = []
        if sha == canonical_sha:
            carriers_of_body = [first_row[s]["url"] for s in collapse["alias_shas"]]
        entries[sha] = {
            "url": groups[sha][0],
            "title_hint": row["title_hint"],
            "authoritative_text": source,
            # True only for the ONE record that keeps the shared body for everybody.
            "holds_shared_body": sha == canonical_sha,
            "duplicate_urls": sorted(set(duplicates)),
            "shared_body_carrier_urls": sorted(set(carriers_of_body)),
            "strip_block_shas": strip,
            "include_in_chunking": verdict["include_in_chunking"],
            "reason": reason,
        }
        # "unique text" = the record's own text with the WHOLE shared body removed, whether or not
        # this record is the one that keeps it: that is what makes two pages comparable.
        # Excluded records are left OUT of the comparison: their text is damaged or unrepaired
        # (that is why they are excluded), and gibberish must not appear in a reported pair or
        # inflate the "compared" count. A near-duplicate of a record nobody will chunk is moot.
        if verdict["include_in_chunking"]:
            unique_texts[sha] = remove_lines(text, set(sha_by_text))
        totals["before"] += len(text)
        if verdict["include_in_chunking"]:
            totals["after"] += len(kept_text)
            totals["stripped"] += len(text) - len(kept_text)
        else:
            totals["excluded"] += len(text)

    comparable = sum(len(shingles(t, shingle_words)) >= min_shingles for t in unique_texts.values())
    pairs = near_duplicate_pairs(unique_texts, shingle_words, near_duplicate_jaccard, min_shingles)
    for pair in pairs:
        for side in ("a", "b"):
            pair[f"{side}_url"] = entries[pair[f"{side}_sha256"]]["url"]
    counts = {
        "records": len(entries),
        "exact_duplicate_groups": sum(1 for urls in groups.values() if len(urls) > 1),
        "shared_blocks": len(blocks),
        "shared_block_chars": sum(len(block["text"]) for block in blocks),
        "shared_body_carriers": len(collapse["strip"]) + (1 if canonical_sha else 0),
        "authoritative_ocr": sum(e["authoritative_text"] == OCR for e in entries.values()),
        "authoritative_preeti": sum(e["authoritative_text"] == PREETI for e in entries.values()),
        # How many records ended on each reason, so the summary needs no scan of every record.
        "reasons": dict(sorted(Counter(e["reason"] for e in entries.values()).items())),
        "included_in_chunking": sum(e["include_in_chunking"] for e in entries.values()),
        "excluded_from_chunking": sum(not e["include_in_chunking"] for e in entries.values()),
        "near_duplicate_pairs": len(pairs),
        "records_compared_for_near_duplicates": comparable,
        "chars_before": totals["before"],
        "chars_stripped": totals["stripped"],
        "chars_excluded": totals["excluded"],
        # before = after + stripped + excluded, so a reader can check where every character went.
        "chars_after": totals["after"],
    }
    return {
        "record_version": 1,
        "counts": counts,
        "settings": {
            "shingle_words": shingle_words,
            "near_duplicate_jaccard": near_duplicate_jaccard,
            "min_shingles": min_shingles,
        },
        "shared_body": {
            "canonical_sha256": canonical_sha,
            "canonical_url": entries[canonical_sha]["url"] if canonical_sha else None,
        },
        "near_duplicate_pairs": pairs,
        "records": entries,
    }
