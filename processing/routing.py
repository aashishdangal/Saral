"""Route an extracted document to what it needs next: OCR, Preeti conversion, or nothing.

Pure functions over a 007b record's text and page records; no file access. Never returns text.

Three things to keep in mind (step 008c):
* This routes the extracted TEXT LAYER of one body_sha256, not the document. A scan with a junk
  text layer and a clean OCR of the same file are two different texts; step 009 will supply the
  second, and consumers must then prefer it.
* `ocr` means "needs OCR verification", never "discard". `usable` means "no evidence of a problem
  found", NOT "verified clean" (the same floor as unicode_damage.py).
* The thresholds were measured on ONE Nepali government site's 17 documents (one of them an
  English list). They are a floor, not a tuned model; re-measure when a second site arrives.

Why this exists: 008b left 5 documents as `insufficient_text`, and they are four different
situations (junk-Latin scans, a pure scan, genuine Preeti, real English prose). Sending them all
to OCR would be wrong for two of them.
"""

from __future__ import annotations

# One list of standard fonts, owned by extract_docs (imported, not copied, so there is one list).
from processing.extract_docs import STANDARD_FONT_PREFIXES, script_counts, strip_subset_prefix
from processing.legacy_text import detect_preeti

# Asymmetry (as in 008b): a false positive costs one extra OCR pass; a false negative lets a
# citizen read a wrong answer. So every bar below is set to catch, and none of them is a hard
# requirement on the *font*.
#
# Images on at least half the pages. Measured 1.0 for both scans; 0.0 for the English list and the
# Preeti document, and at most 0.1143 on every other document (those are caught by damage
# severity, not by this signal). The gap is 0.1143 to 1.0, so the middle is the bar.
MIN_IMAGE_PAGE_SHARE = 0.5
# English-looking tokens below this share. Measured 0.15 / 0.21 for the scans vs 0.80 for the
# English list. Same value as legacy_text._MAX_ENGLISH_LIKE_SHARE, declared on its own because
# that one is private and the two bars may need to move independently.
MAX_ENGLISH_LIKE_SHARE = 0.5
# Devanagari as a share of Latin+Devanagari letters. Measured exactly 0 in all three scans. A
# small share, not zero, so one stray Devanagari glyph does not rescue a junk layer.
MAX_DEVANAGARI_SHARE = 0.02
# A floor of Latin letters, so a one-line caption on an image decides nothing. The smallest
# junk layer measured has 708 (the pure scan has 0 and is caught as no_text_layer instead).
MIN_LATIN_CHARS = 200


def scan_evidence(text: str, pages: list[dict]) -> dict:
    """Counts that distinguish a scan from a born-digital PDF. `pages` is [] for a .docx.

    The character counts come from `text` (the whole document) so they are honest for every
    kind. The page-based fields are `None`, not 0, when there are no page records: a .docx has no
    pages, no page images and no per-page fonts, so "0% of pages have images" would be a
    measurement we never made. `None` means "not applicable", and a reader (or step 009) can tell
    that apart from a real zero. `looks_like_junk_text_layer` treats None as "no scan signal".
    """
    counts = script_counts(text)
    evidence = {
        "pages_total": len(pages),
        "pages_with_images": None,
        "pages_without_text": None,
        "image_page_share": None,
        "latin_chars": counts["latin"],
        "devanagari_chars": counts["devanagari"],
        "standard_latin_fonts_only": None,
    }
    if not pages:
        return evidence
    fonts = {strip_subset_prefix(name) for page in pages for name in page["fonts"]}
    with_images = sum(1 for page in pages if page["images"] > 0)
    evidence.update(
        pages_with_images=with_images,
        pages_without_text=sum(1 for page in pages if not page["text"].strip()),
        image_page_share=round(with_images / len(pages), 4),
        # EVIDENCE ONLY, never a condition: both measured scans are Helvetica-only, but a scan
        # whose junk layer used another font must still be caught.
        standard_latin_fonts_only=bool(fonts)
        and all(name.startswith(STANDARD_FONT_PREFIXES) for name in fonts),
    )
    return evidence


def looks_like_junk_text_layer(evidence: dict, english_like_share: float) -> bool:
    """A scan with an invisible OCR layer of Latin gibberish (every condition must hold)."""
    letters = evidence["latin_chars"] + evidence["devanagari_chars"]
    return (
        evidence["image_page_share"] is not None  # no pages (.docx) = no scan signal
        and evidence["image_page_share"] >= MIN_IMAGE_PAGE_SHARE
        and english_like_share < MAX_ENGLISH_LIKE_SHARE
        and letters > 0
        and evidence["devanagari_chars"] / letters <= MAX_DEVANAGARI_SHARE
        and evidence["latin_chars"] >= MIN_LATIN_CHARS
    )


def route_document(text: str, pages: list[dict], damage_severity: str) -> dict:
    """Decide ONE route: {"route": ocr|preeti_convert|usable, "reasons": [...], "evidence": {...}}.

    `damage_severity` is 008b's verdict for this text. `pages` is [] for a .docx.
    """
    font_names = [name for page in pages for name in page["fonts"]]
    preeti = detect_preeti(text, font_names)  # once: both is_preeti and english_like_share
    scan = scan_evidence(text, pages)
    evidence = {"preeti": preeti, "unicode_damage_severity": damage_severity, "scan": scan}

    # ORDER MATTERS. Preeti first: 008a's converter is deterministic and beats OCR on this text,
    # and a Preeti document would otherwise look like "Latin letters, low English share" below.
    if preeti["is_preeti"]:
        return {"route": "preeti_convert", "reasons": list(preeti["reasons"]), "evidence": evidence}
    # 008b already looked at the Devanagari itself; routing must not second-guess its verdict.
    if damage_severity in ("severe", "partial"):
        return {
            "route": "ocr",
            "reasons": [f"unicode_damage_{damage_severity}"],
            "evidence": evidence,
        }
    # Cheaper and more certain than the junk-layer heuristic, so it runs before it.
    if not text.strip():
        return {"route": "ocr", "reasons": ["no_text_layer"], "evidence": evidence}
    if looks_like_junk_text_layer(scan, preeti["english_like_share"]):
        return {"route": "ocr", "reasons": ["junk_text_layer"], "evidence": evidence}
    return {"route": "usable", "reasons": ["no_evidence_of_a_problem"], "evidence": evidence}
