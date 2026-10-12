"""Turn a stored PDF or .docx into text, tables and ENCODING EVIDENCE.

Pure functions: they take a path and return plain dicts. The CLI (extract_docs_run.py) decides
which files to read and where to write.

This module only GATHERS EVIDENCE. It does not repair anything:

* No Preeti/legacy-font conversion (step 008) and no OCR (step 009): a page without a text layer
  is flagged `no_text_layer`, text that looks wrong is flagged `suspect_encoding`.
* No prose filter. 007a learned the hard way that `str.isalpha()` is False for Devanagari digits
  and vowel signs, so a "keep only letters" filter deletes every fee. PDF text has no CSS noise,
  so the text is exactly what pdfplumber returns, NFC-normalised, and nothing else (line breaks
  and spacing are kept as the PDF has them).

What the first real run (2026-10-12) taught us about the PDFs, which is why the evidence below
looks the way it does:
* Some PDFs extract as Preeti gibberish in Latin letters ("/fxbfgL lgb]{lzsf" = राहदानी निर्देशिका).
* Some extract as Devanagari-LOOKING Unicode that is still wrong, because the font has no
  /ToUnicode map and the extractor guesses from glyph codes ("नागररक" for नागरिक). Only the font
  list and the /ToUnicode count reveal this, hence both are recorded.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from pathlib import Path

NO_TEXT_LAYER = "no_text_layer"
SUSPECT_ENCODING = "suspect_encoding"

# Fonts every PDF viewer has built in (the "standard 14", plus Arial). They are never given a
# /ToUnicode map because none is needed, so they must not count as "a font that lost its map".
_STANDARD_FONT_PREFIXES = ("Helvetica", "Times", "Courier", "Symbol", "ZapfDingbats", "Arial")
STANDARD_FONT_PREFIXES = _STANDARD_FONT_PREFIXES  # public alias for step 008c (same object)
_SUBSET_PREFIX_RE = re.compile(r"^[A-Z]{6}\+")  # "ABCDEE+Kalimati" -> "Kalimati"


def nfc(text: str | None) -> str:
    """NFC only (CLAUDE.md). Deliberately NOT normalize_text() from extract_html: that one
    collapses whitespace, which would flatten the line structure of a fee table or a list."""
    return unicodedata.normalize("NFC", text or "")


# ------------------------------------------------------------------------------ evidence -------


def script_counts(text: str) -> dict[str, int]:
    """How many characters of each script/kind the text has. Evidence for step 008; no judgement.

    Devanagari = U+0900..U+097F minus the digits (U+0966..U+096F), which are counted on their own
    because "२०८१" in a fee and "2081" are the same fact written two ways.
    Latin = A-Z a-z plus the Latin-1/Extended letters (U+00C0..U+024F), so "é" counts.
    """
    counts = {"devanagari": 0, "latin": 0, "digits_ascii": 0, "digits_devanagari": 0}
    for ch in text:
        code = ord(ch)
        if 0x0966 <= code <= 0x096F:
            counts["digits_devanagari"] += 1
        elif 0x0900 <= code <= 0x097F:
            counts["devanagari"] += 1
        elif "0" <= ch <= "9":
            counts["digits_ascii"] += 1
        elif "A" <= ch <= "Z" or "a" <= ch <= "z" or 0x00C0 <= code <= 0x024F:
            counts["latin"] += 1
    return counts


def has_devanagari(text: str | None) -> bool:
    return any(0x0900 <= ord(ch) <= 0x097F for ch in text or "")


def suspect_encoding_reasons(
    title_hint: str | None,
    counts: dict[str, int],
    font_resources: dict[str, int] | None,
    *,
    latin_share: float,
    min_letters: int,
    no_to_unicode_char_share: float,
) -> list[str]:
    """Cheap, documented reasons to doubt that the extracted text is real Unicode Nepali.

    Two independent signals (either raises the flag; the reasons say which):

    `title_is_devanagari_but_text_is_latin` - the page that links the document gave it a
        Devanagari title, yet at least `latin_share` of its Devanagari+Latin letters are Latin. A
        Nepali document whose text came out in Latin letters is the signature of Preeti/Kantipur
        ("/fxbfgL" for राहदानी). Needs `min_letters` letters, so a stray "Page 1" decides nothing.
    `many_chars_without_to_unicode` - at least `no_to_unicode_char_share` of the Devanagari
        characters sit in non-standard fonts with no /ToUnicode map. Without one the extractor guesses
        the characters from glyph codes, which gives gibberish or subtly wrong Devanagari (the
        citizen charter: "नागररक" for नागरिक). (PDF only: a .docx has no font maps, so
        `font_resources` is None there.)

    THE FLOOR: an ABSENT flag means "no evidence found", NOT "verified clean". Damage below roughly
    8% of the Devanagari characters is invisible to signal 2 (measured: the Passport Brochure, 7.8%,
    reads "ऄन्तरावविय" and is not flagged), and a WRONG /ToUnicode map is invisible to both signals
    (the 6-page citizen charter and the 2077 नियमावली read "नागररक" / "ननयमावली" and are NOT
    flagged; of the two charters only 2083_5_17 is caught).

    ATTRIBUTION LIMIT: signal 2 attributes characters to font NAMES, not font objects. A name can
    cover both mapped and unmapped objects (listed in `font_resources["mixed_map_font_names"]`),
    and WRONG text can come from a font that DOES have a map (charter 2083_5_17, page 1: a Kalimati
    object with a map still extracts "नपे ाल"). Step 008 must not assume the cause is a missing
    map; it must inspect the actual mapping. Per-object attribution was judged too invasive here.

    ALSO MISSED: a scan with a junk OCR layer whose title is Latin ("Sample of Application for
    Enlistment": 1,041 chars of Latin gibberish, Helvetica only, 1 image, no Devanagari). The
    Devanagari-title signal needs a Devanagari title. PROPOSED second signal, NOT implemented
    (step 009 decides what to OCR): a PDF whose only fonts are standard Latin fonts, with images
    on most pages and a low share of dictionary-like words in its text.
    Also for step 008: राहदानी नियमावली २०८१ mixes ASCII and Devanagari digits in one string
    ("208१"); digit normalisation must handle that.

    This is a HEURISTIC. It will miss a Latin-titled Preeti document that has a /ToUnicode map
    and it can fire on a harmless document; step 008 makes the real decision per document.
    """
    reasons: list[str] = []
    letters = counts["devanagari"] + counts["latin"]
    if has_devanagari(title_hint) and letters >= min_letters and counts["latin"] / letters >= latin_share:
        reasons.append("title_is_devanagari_but_text_is_latin")
    if font_resources and letters >= min_letters:
        total = font_resources["devanagari_chars"]
        lost = font_resources["devanagari_chars_without_to_unicode"]
        if total and lost / total >= no_to_unicode_char_share:
            reasons.append("many_chars_without_to_unicode")
    return reasons


# ------------------------------------------------------------------------------------ PDF ------


def strip_subset_prefix(name: str) -> str:
    """Drop a subset prefix: "EYMCQG+Preeti" -> "Preeti". Public so 008a need not import a regex."""
    return _SUBSET_PREFIX_RE.sub("", name)


def _is_standard_font(base_font: str) -> bool:
    return strip_subset_prefix(base_font).startswith(_STANDARD_FONT_PREFIXES)


def _font_resources(pdf, devanagari_chars: Counter) -> dict:
    """Evidence about /ToUnicode maps, per distinct font OBJECT and per CHARACTER.

    Per object, not per page reference: the same font is referenced from every page it is used
    on (the citizen charter has 84 references to 11 fonts).

    Per character matters more. First attempt: share of font objects with a map. It missed the
    citizen charter, because its one big Devanagari font (Kalimati) is outvoted by small
    Latin/symbol fonts that do have maps. What decides whether the text is trustworthy is how
    many DEVANAGARI characters were set in a font that has no map (`devanagari_chars` = font name
    -> count, from the extracted characters). Latin text from a simple font needs no map: an
    English table in Calibri without one is fine, and counting it flagged the harmless ISO list.
    """
    from pdfminer.pdftypes import resolve1  # pdfplumber's own parser; resolves indirect objects

    seen: dict[object, bool] = {}  # non-standard font object id -> has /ToUnicode
    lacking_names: set[str] = set()  # BaseFont names of fonts without a map
    having_names: set[str] = set()  # BaseFont names of fonts with a map
    for number, page in enumerate(pdf.pages, start=1):
        fonts = resolve1((page.page_obj.resources or {}).get("Font")) or {}
        for name, ref in fonts.items():
            font = resolve1(ref) or {}
            # BaseFont is a PSLiteral; str() of it is "/'Helvetica'", its .name is "Helvetica".
            base_font = resolve1(font.get("BaseFont"))
            base = str(getattr(base_font, "name", base_font) or "")
            if _is_standard_font(base):
                continue  # built-in fonts need no map
            # Inline (non-indirect) fonts have no object id: key them by page + resource name.
            key = getattr(ref, "objid", None) or (number, name)
            seen[key] = "ToUnicode" in font
            (having_names if "ToUnicode" in font else lacking_names).add(base)
    # pdfplumber's char["fontname"] is that same BaseFont string, so names join the two views.
    # LIMIT: characters are attributed to a font NAME, not to the font OBJECT they were set in
    # (pdfplumber's character dicts carry no object reference; per-object attribution would need
    # a custom pdfminer device, which is out of scope here). A name can cover both mapped and
    # unmapped objects; such a name counts as "lost" (over-attribution), and the names are listed
    # in `mixed_map_font_names` so the ambiguity is visible. Wrong text can ALSO come from a font
    # that does have a map (the 2083_5_17 charter's page 1 Kalimati object has one and still
    # extracts "नपे ाल"): a missing map is not the only cause of damage.
    return {
        "needing_to_unicode": len(seen),
        "mixed_map_font_names": sorted(having_names & lacking_names),
        "with_to_unicode": sum(seen.values()),
        "devanagari_chars": sum(devanagari_chars.values()),
        "devanagari_chars_without_to_unicode": sum(
            c for n, c in devanagari_chars.items() if n in lacking_names
        ),
    }


def table_record(page: int | None, bbox: list[float] | None, rows: list[list[str | None]]) -> dict:
    """A table as rows of cells plus cheap quality signals, so step 012 need not re-derive them.

    `non_empty_share` = share of cells with text. A real fee table is mostly full; the ruled boxes
    of a form (MRP Offline Application Form) are mostly empty. `bbox` = (x0, top, x1, bottom) on
    the page, None for .docx. These are SIGNALS, not a verdict: step 012 decides what to index.
    """
    cells = [cell for row in rows for cell in row]
    filled = sum(1 for cell in cells if cell and cell.strip())
    return {
        "page": page,
        "bbox": bbox,
        "n_rows": len(rows),
        "n_cols": max((len(row) for row in rows), default=0),
        "non_empty_share": round(filled / len(cells), 4) if cells else 0.0,
        "rows": rows,
    }


def extract_pdf(path: Path) -> dict:
    """Pages (text + font names), tables and font-map evidence of one PDF.

    `images` per page = how many embedded images it has.
    `fonts` per page = {font name as written in the PDF: number of characters set in it}. Names
    keep their subset prefix ("ABCDEE+Kalimati"): it is the raw evidence and step 008 can strip it.
    `tables` = pdfplumber's tables as rows of cells, uninterpreted (None = empty cell), each with
    cheap quality signals (see table_record). The page text already contains the table cells.
    """
    import pdfplumber  # imported here so the HTML steps do not need it

    pages: list[dict] = []
    tables: list[dict] = []
    devanagari_chars: Counter = Counter()  # font name -> Devanagari characters set in it
    with pdfplumber.open(path) as pdf:
        for number, page in enumerate(pdf.pages, start=1):
            text = nfc(page.extract_text())
            fonts = Counter(char["fontname"] for char in page.chars)
            devanagari_chars.update(c["fontname"] for c in page.chars if has_devanagari(c["text"]))
            pages.append(
                {
                    "page": number,
                    "text": text,
                    "char_count": len(text),
                    "fonts": dict(sorted(fonts.items())),
                    # A full-page image under an invisible text layer is a SCAN with an OCR layer
                    # attached (junk in Latin letters, see राहदानी ऐन): step 009 evidence.
                    "images": len(page.images),
                    # A page of scans or vector shapes has no characters at all: a step 009 candidate.
                    "flags": [] if text.strip() else [NO_TEXT_LAYER],
                }
            )
            for found in page.find_tables():
                rows = [[None if c is None else nfc(c) for c in row] for row in found.extract()]
                tables.append(table_record(number, [round(v, 1) for v in found.bbox], rows))
            page.flush_cache()  # keep memory flat on the 36-page legal documents
        resources = _font_resources(pdf, devanagari_chars)
    return {"pages": pages, "tables": tables, "font_resources": resources}


# ----------------------------------------------------------------------------------- DOCX ------


def extract_docx(path: Path) -> dict:
    """Text and tables of one .docx, in document order.

    `text` holds paragraphs AND table rows (cells joined with a tab) in the order they appear, so
    the words of a table are searchable. `tables` keeps the same tables as rows of cells so the
    structure survives for step 012. The table text therefore exists twice; that duplication is
    small and deliberate.

    NOT captured: headers, footers, text boxes, footnotes and images (the walk sees only the main
    document body). Do not assume the record is the whole document.
    """
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    document = docx.Document(str(path))
    lines: list[str] = []
    tables: list[dict] = []
    # Walk the body's children instead of document.paragraphs + document.tables, which would lose
    # where each table sat between the paragraphs.
    for child in document.element.body.iterchildren():
        if child.tag.endswith("}p"):
            lines.append(Paragraph(child, document).text)
        elif child.tag.endswith("}tbl"):
            rows = []
            for row in Table(child, document).rows:
                cells, seen = [], set()
                for cell in row.cells:  # a merged cell is returned once per column it spans
                    if id(cell._tc) not in seen:
                        seen.add(id(cell._tc))
                        cells.append(nfc(cell.text))
                rows.append(cells)
            tables.append(table_record(None, None, rows))  # .docx has no fixed pages or bbox
            lines.extend("\t".join(cells) for cells in rows)
    return {"text": nfc("\n".join(lines)), "tables": tables}
