"""Apply 008a's Preeti converter to one extracted document, page by page (step 008d).

Pure functions, no file access: preeti_run.py does the reading and writing.

The record has the same shape as the OCR record (processing/ocr.py:build_record) so a chunker can
read both uniformly: `text_source`, `supersedes_text_layer`, `tables_recovered`, `complete`,
`page_count`, `failed_pages`, `empty_pages`, `char_count`, and `pages` with `status`/`error`.

KNOWN DEFECT (recorded in every record): the converter is correct ("g]kfn" -> नेपाल), but the PDF's
text extraction emits some `]` glyphs one position too far right, so "gk] fn" converts to the
misspelling "नपे ाल". Step 008e repairs those transpositions in the Preeti source, but ONLY where
the converted result is provably illegal Devanagari (a vowel sign straight after another one) and
a one-glyph move removes it; ambiguous, doubled-glyph and merely-legal cases are left as they were.
So damage remains in a way `unmapped` cannot flag (valid-looking Devanagari), and the record says
`verified: false` and, while 008b or the misplaced-matra check finds damage, `safe_to_chunk: false`.
(An earlier note blamed 008a's matra placement; that diagnosis was wrong and has been withdrawn.)
"""

from __future__ import annotations

import re

from processing.legacy_text import preeti_to_unicode
from processing.unicode_damage import detect_unicode_damage

RECORD_VERSION = 1
TEXT_SOURCE = "preeti_conversion"
PAGE_REFUSED = "the converter's gates refused this page; text withheld, see the 007b record"

KNOWN_DEFECTS = (
    "The PDF text layer has some glyphs in the wrong order (e.g. 'gk] fn' for 'g]kfn'); step 008e "
    "repairs only the cases that are provably illegal and unambiguous, so scrambled words that "
    "happen to be legal Devanagari, doubled signs and other damage may remain, and valid-looking "
    "Devanagari cannot be flagged by `unmapped`. Converted, NOT verified; do not chunk or embed "
    "until 008b rates the text clean, no misplaced matras remain, and a human has checked the "
    "text against the PDF."
)
# The hand measurement that found the defect, kept as data (not prose) with its date. It was taken
# on this document by running 008b's detector on the converter's output BEFORE step 008e's
# repair; `after_008e` is the same measurement on the repaired output (a number to compare
# against, not a promise: "clean" means 008b found no evidence, not that the text is correct).
REFERENCE_MEASUREMENT = {
    "label": "pre-008e",
    "measured_on": "2026-10-12",
    "body_sha256": "2582817bd6e27762df8d192873586ab70d34817d5de5c23900ba7af6976b9c2d",
    "detector_severity": "partial",
    "detector_reasons": ["known_bad_forms_found"],
    "known_bad_forms": {"नपे ाल": 2},
    "misplaced_matra_words_floor": 11,
    "after_008e": {
        "detector_severity": "clean",
        "misplaced_matra_words_floor": 11,
        "illegal_signs_remaining": 15,
        "repairs_applied": 8,
    },
}

# Dependent vowel signs (matras): ा .. ौ and the vocalic-l signs. A word can never START with one,
# and one can never follow another.
_MATRAS = "ा-ौॢॣ"
_MATRA_START = re.compile(f"^[{_MATRAS}]")
_DOUBLE_MATRA = re.compile(f"[{_MATRAS}][{_MATRAS}]")
_MAX_EXAMPLES = 20


def is_empty_page(text: str) -> bool:
    """A page is empty only if it has no letters at all: whitespace, page numbers, punctuation.

    This rule is CHOSEN, not measured. The one data point: page 4 of the passport directive holds
    a single Calibri page number "4". Not a character-count threshold: 008a's own minimum is 8, so
    a genuine 8-9 character Preeti heading would fail to convert and a count rule would silently
    file it as "empty", dropping text from a law. Under this rule it is "failed" instead, loudly.
    """
    return not any(c.isalpha() for c in text)


def misplaced_matras(text: str) -> dict:
    """Count tokens with a matra that cannot be where it is; return the count and some examples.

    Evidence of damage in the source text (see KNOWN DEFECT), in words ("नपे ाल" splits into "नपे" + "ाल"). It cannot see
    every misplacement, so the count is a floor.
    """
    tokens = text.split()
    examples = []
    for i, token in enumerate(tokens):
        if _MATRA_START.match(token) and i:
            examples.append(f"{tokens[i - 1]} {token}")  # show the word it was torn from
        elif _DOUBLE_MATRA.search(token):
            examples.append(token)
    return {"count": len(examples), "examples": examples[:_MAX_EXAMPLES]}


def reviewable_skipped_lines(page: dict) -> list[dict]:
    """Skipped lines worth a human look. One-character lines (the Calibri page-number footers
    "1", "2", "3") are not findings; a line such as ";lsg ] 5 ." (= 'सकिने छ ।') is."""
    return [line for line in page["skipped_lines"] if len(line["text"].strip()) > 1]


def convert_page(page: dict) -> dict:
    """Convert ONE page of a 007b record; keep the converter's own honesty signals.

    Default (gated) mode only. `assume_preeti=True` is never used: it skips the document and line
    gates and is not idempotent, so one accidental second pass would corrupt a Nepali law. Because
    of the gates, a page the converter does not believe is Preeti comes back unchanged.

    `status` is "ok" for a converted page and for an empty one (matching 009's OCR pages), and
    "failed" for a page with letters that the gates refused. The text of every page that is not
    converted is blanked, so raw Preeti can never reach an embedding through this record.
    """
    original = page["text"]
    # 007b stores {font name: characters}; the converter wants the names as extra evidence.
    # repair_transpositions: step 008e's conservative source repair, run after the gates. It is a
    # separate keyword on purpose; `assume_preeti` stays unused.
    result = preeti_to_unicode(
        original, font_names=sorted(page.get("fonts") or {}), repair_transpositions=True
    )
    converted = result["converted"]
    empty = not converted and is_empty_page(original)
    text = result["text"] if converted else ""
    return {
        "page": page["page"],
        "status": "failed" if not converted and not empty else "ok",
        "error": None if converted or empty else PAGE_REFUSED,
        "text_source": TEXT_SOURCE,
        "text": text,
        "char_count": len(text),
        "source_char_count": len(original),
        "converted": converted,
        # Taken from the converter's answer, so provenance reports what really ran.
        "forced": result["forced"],
        # What the converter was unsure about. They exist so a human can check them; keep them.
        # (Skipped lines are kept even on a blanked page: they show what was withheld.)
        "skipped_lines": result["skipped_lines"],
        "skipped_tokens": result["skipped_tokens"],
        "unmapped": dict(sorted(result["unmapped"].items())),
        "ambiguous_digit_tokens": result["ambiguous_digit_tokens"],
        "digit_bearing_tokens": result["digit_bearing_tokens"],
        # 008e: what the repair changed (each with the source before/after), what it declined
        # because two readings were possible, and how many provably illegal signs are still there.
        "repairs_applied": len(result["repairs"]),
        "repairs": result["repairs"],
        "ambiguous_repairs": result["ambiguous_repairs"],
        "illegal_signs_remaining": result["illegal_signs_remaining"],
    }


def quarantine(pages: list[dict], complete: bool) -> dict:
    """Measure the converted text with 008b's detector and decide whether it may be chunked.

    Every record is `verified: false`: no human has compared it with the PDF. `safe_to_chunk` is
    stricter than 008b alone: the text must be complete, rated `clean` (which only means "no
    evidence found"), and free of misplaced matras.
    """
    text = "\n".join(p["text"] for p in pages if p["text"])
    damage = detect_unicode_damage(text)
    matras = misplaced_matras(text)
    safe = complete and damage["severity"] == "clean" and matras["count"] == 0
    return {
        "verified": False,
        "safe_to_chunk": safe,
        "known_defects": KNOWN_DEFECTS,
        "damage_check": {
            "detector": "processing.unicode_damage.detect_unicode_damage (step 008b)",
            "severity": damage["severity"],
            "reasons": damage["reasons"],
            "known_bad_forms_found": damage["evidence"]["known_bad_forms"],
            "misplaced_matra_words": matras["count"],
            "misplaced_matra_examples": matras["examples"],
            "misplaced_matra_count_is": "a floor, not the total",
        },
        "reference_measurement": REFERENCE_MEASUREMENT,
    }


def build_record(
    *, body_sha256: str, url: str, title_hint, kind: str, reasons: list[str], source_pages: list[dict]
) -> dict:  # fmt: skip
    """The repaired-text record for one document. `source_pages` is the 007b record's pages, never
    our own output: converting converted text again is exactly what the converter warns about."""
    pages = [convert_page(p) for p in source_pages]
    failed = [p["page"] for p in pages if p["status"] == "failed"]
    empty = [p["page"] for p in pages if not p["converted"] and p["status"] == "ok"]
    complete = bool(pages) and not failed
    forced = any(p["forced"] for p in pages)
    return {
        "record_version": RECORD_VERSION,
        "body_sha256": body_sha256,
        "url": url,
        "title_hint": title_hint,
        "kind": kind,
        "text_source": TEXT_SOURCE,
        # Prefer this record over the 007b text layer, which is unreadable Preeti ASCII.
        "supersedes_text_layer": True,
        "tables_recovered": False,
        # 007b did extract this PDF's tables, but their cells are still raw Preeti: not usable.
        "tables_recovered_reason": "table_text_is_unconverted_preeti",
        "routed_because": reasons,
        "provenance": {
            "converter": "processing.legacy_text.preeti_to_unicode (step 008a)",
            "source_repair": "processing.legacy_text.repair_transposed_signs (step 008e)",
            # Derived from what the converter reported, not a constant.
            "mode": "forced" if forced else "default_gated",
            "assume_preeti": forced,
            "granularity": "per_page",
            "input": "007b text layer (text/<body_sha256>.json), not converter output",
        },
        **quarantine(pages, complete),
        "complete": complete,
        "page_count": len(pages),
        "failed_pages": failed,
        "empty_pages": empty,
        "char_count": sum(p["char_count"] for p in pages),
        "repairs_applied": sum(p["repairs_applied"] for p in pages),
        "illegal_signs_remaining": sum(p["illegal_signs_remaining"] for p in pages),
        "skipped_line_count": sum(len(reviewable_skipped_lines(p)) for p in pages),
        "pages": pages,
    }
