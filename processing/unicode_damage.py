"""Detect (and only detect) Devanagari text that is valid-looking but WRONG.

Pure functions: text in, a plain dict of evidence and a severity out. The CLI
(unicode_damage_run.py) decides which records to read and where to write.

Why this step exists: some born-digital PDFs extract as real Devanagari characters that are the
wrong characters, so every script check passes ("ननयमावली" is a perfectly valid string). The
dominant failure replaces the vowel sign ि (U+093F) by a copy of the preceding consonant:
नियमावली -> ननयमावली, नागरिक -> नागररक, अधिकारी -> अधधकारी. The information needed to undo that
is NOT in the text, so any text-level repair would be a guess. This module therefore NEVER returns
text of any kind, repaired or not; step 009 repairs by rendering the PDF to an image and OCR'ing it.

THE FLOOR (same spirit as extract_docs.suspect_encoding_reasons): `clean` means "no evidence
found", NOT "verified clean". The ratio signal below misses partial damage: citizen charter
2083_5_17 scores a healthy-looking 1.07 and still reads "नागररक" and "अधधकारी". Only the lexicon
catches it, and the lexicon only knows forms we have already seen.

WHAT THE SEVERITIES MEAN FOR A CONSUMER (step 009, the chunker):
* `severe` means "needs OCR verification", NOT "discard". A false positive costs one OCR pass, not
  lost content; a false negative costs a citizen a wrong answer, so the thresholds lean towards
  flagging.
* The verdict describes the EXTRACTED TEXT LAYER of a body_sha256, not the document itself. Today
  both `severe` and `partial` mean "do not chunk this text layer". Once step 009 produces OCR text
  for the same body_sha256, the chunker MUST prefer that repaired record over the original one, or
  a fixed document stays quarantined forever.
* `insufficient_text` and `clean` carry no such ban, but remember the floor above.

CALIBRATION LIMIT: every threshold here was measured on NEPALI documents only. Hindi, Maithili and
Bhojpuri have a different ि/े balance, and Phase 2 brings Madhesh province. Unmeasured: re-measure
before trusting the ratio on those languages.
"""

from __future__ import annotations

import re

from processing.extract_docs import nfc, script_counts

I_MATRA = "ि"  # ि  (short i)
E_MATRA = "े"  # े  (e)

# Below this many Devanagari characters (digits excluded) the i/e ratio is noise: a short notice
# may have no ि at all by chance. Report `insufficient_text` instead of a verdict.
MIN_DEVANAGARI_CHARS = 500

# In healthy Nepali ि is about as common as े. Measured on our own corpus (2026-10-12), ratio =
# count(ि) / count(े):
#   damaged: 0.08 (नियमावली २०८१), 0.12 (Passport Brochure), 0.16 (Proactive Disclosure),
#            0.41 (नियमावली २०७७-१), 0.42 (नियमावली २०७७)
#   healthy: 1.0 to 2.28 (ePassport info, official/diplomatic passport page, organisation chart)
# 0.6 sits in the empty gap between 0.42 and 1.0, with margin on both sides.
I_TO_E_RATIO_THRESHOLD = 0.6

# `severe` (quarantine) needs at least this many े, so a document just over the 500-character
# floor cannot be quarantined on counting noise (3 ि against 8 े proves nothing). Below it the
# low ratio is still reported as evidence, but the severity falls back to `partial`. The smallest
# damaged document in our corpus has 107 े, so 15 costs us nothing there.
MIN_E_MATRA_FOR_SEVERE = 15

# Corruptions OBSERVED in our own corpus (nepalpassport.gov.np crawl, 2026-10-12). Observed, not
# invented: each is the wrong text a PDF really extracted. The comment names what it should have
# read, for the developer only.
# Deliberately a TUPLE of bad forms, not a {bad: intended} dict: a mapping would be a ready-made
# repair table that a later step could `str.replace` with, which is exactly the guessing this step
# refuses to do (ननयमावली could be नियमावली, but the text alone cannot prove it). A structure that
# cannot be misused beats a convention that says "do not misuse it".
KNOWN_BAD_FORMS: tuple[str, ...] = (
    "नागररक",  # = नागरिक; citizen charter 2083_5_17, राहदानी कार्यविधि २०७८, Passport Brochure
    "ननयमावली",  # = नियमावली; राहदानी नियमावली २०८१, २०७७ and २०७७-१
    "अधधकारी",  # = अधिकारी; citizen charter 2083_5_17, राहदानी कार्यविधि २०७८
    "पहहलो",  # = पहिलो; राहदानी नियमावली २०७७ and २०७७-१
    "सेिाहरू",  # = सेवाहरू; citizen charter 2083_5_17 (व -> ि, the opposite swap)
    "नपे ाल",  # = नेपाल; citizen charter 2083_5_17, नियमावली २०७७ (ORDERING: े moved after प)
    "कायवयिधध",  # = कार्यविधि; राहदानी कार्यविधि २०७८ (र् lost as well as ि)
    "ननयमहरू",  # = नियमहरू; राहदानी नियमावली २०८१, २०७७ and २०७७-१
)

# --- A DIFFERENT SIGNATURE: text that is not even valid-looking -------------------------------
# Everything above detects valid-LOOKING Devanagari that is the wrong characters. This detects the
# opposite, cruder failure: Preeti (legacy 8-bit) bytes reinterpreted as Unicode, which produces
# words that OPEN on a combining mark. No Devanagari word can begin with a matra, a virama, an
# anusvara or a visarga, so each occurrence is a certain artifact, not a probable one. That makes
# this signal independent of the i/e ratio above and usable on short text, where the ratio is noise.
#
# Measured over the index on 2026-10-21: 4,456 of 36,644 kept chunks (12.2%) contain at least one
# such word, reproducing 014b's recorded 4,426 (12.1%). 4,116 of those came from PDF TEXT LAYERS
# (is_ocr=False), not from OCR, so this is an extraction failure and not an OCR one.
#
# A SHARE, not a boolean, because the boolean over-selects: a chunk with one broken word in 300 is
# not the same object as one where every fifth word is broken. Callers choose the threshold.
#
# IT UNDERCOUNTS, and a caller must assume so. Only word-INITIAL corruption is visible here;
# damage in the middle of a word is invisible to this test, so a document measuring 10% is more
# damaged than 10%.
WORD_INITIAL_MARKS = "ऀ-ःऺ-्॑-ॗॢॣ"
_MARK_INITIAL_RE = re.compile(f"^[{WORD_INITIAL_MARKS}]")
_ANY_DEVANAGARI_RE = re.compile("[ऀ-ॿ]")


def mark_initial_counts(text: str | None) -> tuple[int, int]:
    """(Devanagari-bearing words, how many of those open on a mark that cannot start a word).

    A "word" is a whitespace-separated token, which is the definition 014b's 4,426 figure used.
    Splitting on punctuation instead would treat "(ि..." as a word beginning with a matra and
    inflate the count by roughly 10% (measured: 6,048 chunks against 5,509 on 2026-10-21).
    """
    words = [w for w in (text or "").split() if _ANY_DEVANAGARI_RE.search(w)]
    return len(words), sum(1 for w in words if _MARK_INITIAL_RE.match(w))


# The same consonant (U+0915..U+0939) twice in a row with no halant between: "नन" in "ननयमावली".
_DOUBLED_CONSONANT_RE = re.compile("([क-ह])\\1")


def i_matra_evidence(text: str, devanagari_total: int) -> dict:
    """Signal 1: how rare is ि compared with े? Counts are kept so the ratio can be re-checked.

    `ratio` is None when the text is too short for it to mean anything, or has no े at all
    (division by zero is "unknown", not "zero").
    `no_e_matra` is True for the second case: 500+ Devanagari characters of genuine Nepali prose
    without a single े is implausible, so it is evidence in itself, not a reason to say "clean".
    `fired` compares the UNROUNDED ratio, strictly: exactly 0.6 does not fire.
    """
    i_count, e_count = text.count(I_MATRA), text.count(E_MATRA)
    long_enough = devanagari_total >= MIN_DEVANAGARI_CHARS
    raw = i_count / e_count if long_enough and e_count > 0 else None
    return {
        "i_count": i_count,
        "e_count": e_count,
        "devanagari_chars": devanagari_total,
        "ratio": None if raw is None else round(raw, 3),
        "fired": raw is not None and raw < I_TO_E_RATIO_THRESHOLD,
        "no_e_matra": long_enough and e_count == 0,
    }


def known_bad_forms_found(text: str) -> dict[str, int]:
    """Signal 2: which observed corruption forms occur, and how often. Needs no minimum length:
    "नागररक" is wrong in a one-line notice just as much as in a 30-page act."""
    return {form: text.count(form) for form in KNOWN_BAD_FORMS if form in text}


def doubled_consonant_rate(text: str, devanagari_total: int) -> float:
    """Signal 3: doubled consonants (no halant) per 1000 Devanagari characters. EVIDENCE ONLY.

    Measured at 12 to 30 in BOTH healthy and damaged documents (legitimate spellings such as
    "ननद" and the extractor's own copies look the same), so this does NOT separate them and must
    never be used as a verdict. It is reported so a later reader can see it did not help.
    """
    if devanagari_total == 0:
        return 0.0
    return round(1000 * len(_DOUBLED_CONSONANT_RE.findall(text)) / devanagari_total, 1)


def detect_unicode_damage(text: str | None) -> dict:
    """Evidence, reasons and a severity for one document's text. Never returns text.

    severity:
      `severe`            EITHER the text contains at least one NUL character (proof that a glyph
                          was lost, whatever else the text looks like), OR the ि/े ratio is below
                          the threshold AND there are at least MIN_E_MATRA_FOR_SEVERE े (ि is being
                          destroyed in bulk). Needs OCR.
      `partial`           some evidence but not enough for `severe`: a known bad form with a
                          healthy ratio (charter 2083_5_17), a low ratio on too few े to trust, or
                          500+ Devanagari characters with no े at all.
      `insufficient_text` fewer than MIN_DEVANAGARI_CHARS and no known bad form: no verdict possible.
      `clean`             no signal fired. This means "no evidence found", NOT "verified clean".
    reasons: the signals that fired, named like extract_docs.suspect_encoding_reasons():
      `nul_characters_in_text`, `i_matra_ratio_below_threshold`, `no_e_matra_to_compare`,
      `known_bad_forms_found`.

    Scope: this takes the text of ONE document. For PDFs the caller passes the joined page texts;
    that already contains the table cells (007b: tables_included_in_text), so tables need no
    separate scan. Scanning `tables` as well would only count the same cells twice.
    """
    body = nfc(text)
    total = script_counts(body)["devanagari"]
    ratio = i_matra_evidence(body, total)
    forms = known_bad_forms_found(body)
    reasons = []
    # Unlike every other signal, a NUL is PROOF, not a heuristic. pypdfium2 (007b) emits U+0000 where
    # the PDF font has no mapping for a glyph, so the character is already gone. The other signals
    # are evidence about text that is present; this one shows text is absent, and only OCR can
    # recover it. Hence no threshold, and it outranks every other verdict. chr(0), not a literal,
    # so this source file can never contain a real NUL byte. Measured cost of being strict: 6
    # records corpus-wide, only 2 not already routed to OCR, i.e. 6 extra pages of OCR.
    nul_count = body.count(chr(0))
    if nul_count:
        reasons.append("nul_characters_in_text")
    if ratio["fired"]:
        reasons.append("i_matra_ratio_below_threshold")
    if ratio["no_e_matra"]:
        reasons.append("no_e_matra_to_compare")
    if forms:
        reasons.append("known_bad_forms_found")

    if nul_count or (ratio["fired"] and ratio["e_count"] >= MIN_E_MATRA_FOR_SEVERE):
        severity = "severe"
    elif reasons:
        severity = "partial"
    elif total < MIN_DEVANAGARI_CHARS:
        severity = "insufficient_text"
    else:
        severity = "clean"
    return {
        "severity": severity,
        "reasons": reasons,
        "evidence": {
            "i_matra": {
                **ratio,
                "threshold": I_TO_E_RATIO_THRESHOLD,
                "min_e_for_severe": MIN_E_MATRA_FOR_SEVERE,
            },
            "nul_characters": nul_count,
            "known_bad_forms": forms,
            "doubled_consonants_per_1000": doubled_consonant_rate(body, total),
        },
    }
