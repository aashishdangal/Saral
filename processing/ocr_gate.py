"""Per-page readability gate for OCR text. Step 017d-1.

Why a gate: Tesseract always returns *something*. On a stamp, a photo or a table of numbers it
returns confident-looking junk, and junk that reaches the index is worse than a gap. So every
OCR'd page is judged here and carries `gate: pass | fail | empty` with the reason and the measured
values. Nothing is dropped: a failed page keeps its text in the record, so a human can look at it,
and a consumer decides what to do with the verdict.

No new heuristics were invented. Three existing measures are reused (a fourth, Tesseract's own
page confidence, was added in 017d-2; see MIN_MEAN_CONFIDENCE):

1. 008b's wrong-Unicode damage measure (`mark_initial_counts`): the share of Devanagari words that
   open on a combining mark. The same cut the selection rule uses (`DAMAGE_THRESHOLD`, 10%).
2. The raw-Preeti LINE detector from rag/selection.py (`preeti_lines`,`is_dense_preeti`): a page
   where >= 20% of the judged lines look like unconverted Preeti/ASCII junk.
3. Letter share (the one new number, see MIN_LETTER_SHARE): the proportion of non-space characters
   that are Devanagari or Latin letters, as opposed to digits, punctuation and symbols.

The thresholds are in the constants below, each with the measurement it came from.
"""

from __future__ import annotations

import unicodedata

from processing.unicode_damage import mark_initial_counts

# rag.selection owns the raw-Preeti line detector, and the gate must agree with it exactly, so it
# is imported rather than copied, so the two can never drift apart.
from rag.selection import DAMAGE_THRESHOLD, is_dense_preeti, preeti_lines

PASS, FAIL, EMPTY = "pass", "fail", "empty"

# Fewer non-space characters than this and the page is blank/an image, not a failure. 20 is the
# same "too short to judge" floor the Preeti line detector uses for a line (MIN_LINE_CHARS).
EMPTY_BELOW_CHARS = 20

# Below this many Devanagari words a damage share is noise (one bad word in eight reads 12.5%).
# rag.selection uses 50 per DOCUMENT; a page is smaller, so 20. Under it the share is recorded
# but cannot fail the page.
MIN_DAMAGE_WORDS_PAGE = 20

# Likewise a handful of lines cannot show that a page "is mostly Preeti": need this many judged
# lines before the dense-Preeti rule may fail a page.
MIN_PREETI_JUDGED_LINES = 5

# Letter share cut. DERIVED FROM DATA: scripts/ocr_gate_baseline.py measures the 157 pages of step
# 009's OCR output (nepalpassport.gov.np): p1 = 0.5575, p5 = 0.824, median = 0.937, min = 0.309.
# The cut 0.50 is a round number below p1 (0.5575). One known-good page (a statistics table,
# letter share 0.309) still fails: an accepted false alarm, since `fail` flags a page for a human
# and does not delete it.
MIN_LETTER_SHARE = 0.50

# Tesseract's own mean word confidence for the page (0-100), the fourth measure (017d-2). It closes
# the gap letter share cannot: garbage made of Latin LETTERS ("FI We adel BT") is ~100% letters and
# not Preeti-shaped, but Tesseract is unsure of it. DERIVED FROM DATA the same way as the letter
# share: scripts/ocr_gate_baseline.py on the same 157 known-good pages (nepalpassport.gov.np):
# min = 69.37, p1 = 71.26, p2 = 74.65, p5 = 78.57, median = 92.23. The cut 70 is a round number just
# below p1. One known-good page (69.37, a dense table) still fails: an accepted false alarm, since
# `fail` flags a page and deletes nothing. A page whose confidence is unknown (None) is not failed
# on this measure: absence of evidence is not evidence of garbage.
MIN_MEAN_CONFIDENCE = 70.0

_DEVANAGARI_START, _DEVANAGARI_END = 0x0900, 0x097F


def _is_letter(ch: str) -> bool:
    """Devanagari letter or vowel sign (marks are part of a word), or an ASCII/Latin letter.

    Devanagari digits (Nd), the danda (Po) and other punctuation are NOT letters: a page of
    numbers and rules is the "number soup" this measure exists to catch.
    """
    category = unicodedata.category(ch)
    if _DEVANAGARI_START <= ord(ch) <= _DEVANAGARI_END:
        return category[0] in ("L", "M")
    return category[0] == "L" and ord(ch) < 0x0250  # Basic Latin .. Latin Extended-B


def letter_share(text: str) -> float | None:
    """Letters / non-space characters, or None for a page with no characters at all."""
    chars = [c for c in text if not c.isspace()]
    if not chars:
        return None
    return sum(1 for c in chars if _is_letter(c)) / len(chars)


def judge_page(text: str, *, status: str = "ok", mean_confidence: float | None = None) -> dict:
    """The gate result for one page: {"gate", "reasons", "measures"}.

    `status` is the page's OCR status; a page whose OCR itself failed cannot be judged readable.
    `mean_confidence` is the page's stored Tesseract confidence; None = not known (not judged).
    """
    nonspace = len("".join((text or "").split()))
    words, bad = mark_initial_counts(text)
    damage = bad / words if words else None
    preeti_hits, judged = preeti_lines(text)
    share = letter_share(text or "")
    measures = {
        "chars": nonspace,
        "letter_share": round(share, 4) if share is not None else None,
        "devanagari_words": words,
        "damage_share": round(damage, 4) if damage is not None else None,
        "preeti_lines": preeti_hits,
        "judged_lines": judged,
        "mean_confidence": mean_confidence,
    }
    if status != "ok":
        return {"gate": FAIL, "reasons": ["ocr_failed"], "measures": measures}
    if nonspace < EMPTY_BELOW_CHARS:
        return {"gate": EMPTY, "reasons": ["almost_no_text"], "measures": measures}

    reasons = []
    if damage is not None and words >= MIN_DAMAGE_WORDS_PAGE and damage >= DAMAGE_THRESHOLD:
        reasons.append("wrong_unicode_damage")
    if judged >= MIN_PREETI_JUDGED_LINES and is_dense_preeti(preeti_hits, judged):
        reasons.append("raw_preeti_lines")
    if share is not None and share < MIN_LETTER_SHARE:
        reasons.append("low_letter_share")
    if mean_confidence is not None and mean_confidence < MIN_MEAN_CONFIDENCE:
        reasons.append("low_confidence")
    return {"gate": FAIL if reasons else PASS, "reasons": reasons, "measures": measures}


def summarise(pages: list[dict]) -> dict:
    """Counts and page numbers for the document record (pages must already carry `gate`)."""
    out: dict = {PASS: 0, FAIL: 0, EMPTY: 0, "failed_pages": [], "empty_pages": []}
    for page in pages:
        verdict = page["gate"]["gate"]
        out[verdict] += 1
        if verdict == FAIL:
            out["failed_pages"].append(page["page"])
        elif verdict == EMPTY:
            out["empty_pages"].append(page["page"])
    return out
