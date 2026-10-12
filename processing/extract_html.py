"""Turn a stored HTML page into clean text blocks, with provenance (dom vs payload).

Pure functions: no file or network access. The CLI (extract_run.py) reads files and hands
strings in.

The three facts that shape this module (measured 2026-10-12 on nepalpassport.gov.np):

1. Content lives in the visible DOM AND in the Next.js flight payload. /concurrent-locations has
   917 DOM chars but ~66,000 payload chars; its office phone numbers exist only in the payload.
   So we read both and remember which is which.
2. Every page repeats the same chrome (menu, footer, "useful links", a rotating notice). If we
   kept it, the same menu text would sit in 100+ chunks and retrieval would match the menu
   instead of the answer. Chrome is found by DOCUMENT FREQUENCY (how many pages carry a text
   block), not by CSS selectors, so the same code works on sites whose markup we have not seen.
3. The payload is a stream of React-server-component rows. Most of it is not prose (class
   names, SVG paths, chunk file names, JSON keys). We keep only strings that look like text.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from urllib.parse import urljoin

from parsel import Selector

from crawler.discovery import json_string, looks_like_document, payload_chunks

DOM = "dom"
PAYLOAD = "payload"

# ------------------------------------------------------------------ text normalisation -------


def normalize_text(text: str) -> str:
    """NFC (CLAUDE.md) + collapse every run of whitespace, incl. NBSP and zero-width-free
    newlines, to one space. Same approach as crawler.discovery.normalize_title, without its
    300-character cap (a title is a label, a block is a paragraph)."""
    return " ".join(unicodedata.normalize("NFC", text or "").split())


# ------------------------------------------------------------------------ DOM blocks ---------

# Elements that start a new "block of text". Inline elements (span, a, b, strong ...) are NOT in
# this set, so <p>Fee is <b>Rs 100</b></p> stays one block instead of three fragments.
_BLOCK_TAGS = frozenset(
    "address article aside blockquote body br dd details div dl dt fieldset figcaption figure "  # noqa: SIM905
    "footer form h1 h2 h3 h4 h5 h6 header hr li main nav ol p pre section summary table tbody "
    "td tfoot th thead tr ul".split()
)
# Never visible text. <svg> would otherwise leak <title>/<desc> and path labels.
_SKIP_TAGS = frozenset("script style noscript template svg head iframe".split())  # noqa: SIM905


def dom_blocks(html: str) -> list[str]:
    """Visible text of the page as a list of block-level units, in document order.

    Walks the tree keeping a buffer of inline text; the buffer is flushed whenever a block
    element starts or ends. (Taking text() of each <div> would repeat the text of nested divs.)
    """
    body = Selector(text=html).root.find(".//body")
    if body is None:
        return []
    blocks: list[str] = []
    buffer: list[str] = []

    def flush() -> None:
        text = normalize_text("".join(buffer))
        buffer.clear()
        if text:
            blocks.append(text)

    def walk(element) -> None:
        tag = element.tag
        if not isinstance(tag, str) or tag in _SKIP_TAGS:
            return  # comments/processing instructions have a function as tag
        is_block = tag in _BLOCK_TAGS
        if is_block:
            flush()
        buffer.append(element.text or "")
        for child in element:
            walk(child)
            buffer.append(child.tail or "")  # text after a child belongs to this element
        if is_block:
            flush()

    walk(body)
    return blocks


# ---------------------------------------------------------------------- payload blocks -------

# `<tag ...>` anywhere: the string is an HTML fragment (rich text from the CMS), not plain text.
_HTML_FRAGMENT_RE = re.compile(r"<[a-zA-Z][^>]*>")
# A flight row starts with a hex id and a colon at the beginning of a line: `1c:T1287,<html>`.
_ROW_RE = re.compile(rb"([0-9a-f]+):")
_TEXT_ROW_RE = re.compile(rb"T([0-9a-f]+),")
# Every JSON string literal, plus the character that follows it. A string followed by ':' is an
# object KEY ("className":...), never content.
_STRING_RE = re.compile(r'"((?:[^"\\]|\\.)*)"\s*(:?)')

_EMAIL_RE = re.compile(r"^[\w.+-]+@[\w-]+(\.[\w-]+)+$")
_URL_RE = re.compile(r"^https?://\S+$", re.IGNORECASE)
_ASSET_URL_RE = re.compile(
    r"(undefined|/_next/|\.(png|jpe?g|gif|svg|webp|ico|css|js|woff2?)(\?|$))", re.IGNORECASE
)
# Digits with phone punctuation only, and at least one run of 3 digits ("01-5435129",
# "(01) 5970330", "+968 24696883"). The 3-digit run is what rejects "0 0 24 24" (SVG viewBox).
_PHONE_RE = re.compile(r"^\+?[\d\s\-()]+$")
_DIGIT_RUN_RE = re.compile(r"\d{3,}")
# SVG path data: only path commands, digits and separators, and it must contain a command letter.
_SVG_PATH_RE = re.compile(r"^[MmLlHhVvCcSsQqTtAaZz0-9\s.,\-]+$")
# Bare Tailwind utilities that have no '-' ':' '[' to give them away.
_BARE_CLASSES = frozenset(
    "flex grid block inline hidden relative absolute fixed sticky static underline uppercase "  # noqa: SIM905
    "lowercase capitalize italic truncate container border rounded shadow transition grow "
    "shrink visible invisible overflow-hidden".split()
)
_CLASS_PUNCT = frozenset("-:[]/")


def _looks_like_class_list(tokens: list[str]) -> bool:
    """True if EVERY token looks like a CSS utility class. Requiring all tokens (not some)
    keeps real prose such as "e-passport application" - one hyphenated word, one ordinary one.
    Tailwind classes are lowercase, so "Fee:" (capital F) is not one; bare numbers are not
    classes either ("Rs 100" must not be read as `Rs` + a class)."""

    def classy(token: str) -> bool:
        if token != token.lower() or not token.isascii() or token.isdigit():
            return False
        return token in _BARE_CLASSES or any(c in _CLASS_PUNCT or c.isdigit() for c in token)

    return all(classy(t) for t in tokens)


# Words that turn a number into a fee, a duration or an hour: the content that costs a citizen
# money or a wasted trip when it is lost. Compared case-insensitively after stripping
# punctuation from the token.
_UNIT_TOKENS = frozenset(
    ["rs", "npr", "usd", "am", "pm", "days", "day", "hours", "months", "years",
     "रु", "रू", "रुपैयाँ", "दिन", "मिनेट", "घण्टा", "घन्टा", "महिना", "हप्ता", "वर्ष", "सेकेन्ड"]
)  # fmt: skip
# "Rs.1000", "NPR5000", "रु.५०००": unit glued to the number, so there is no separate token.
_GLUED_UNIT_RE = re.compile(r"^(rs|npr|usd|रु|रू)\.?\s*[\d,.]+", re.IGNORECASE)
# 2081/05/12, २०८१-०५-१२ (Nepali dates are written with / or - and often in Devanagari digits).
_DATE_RE = re.compile(r"^\d{1,4}[/.-]\d{1,2}[/.-]\d{1,4}$")
_TIMESTAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T[\d:.]+Z?$")
_WWW_RE = re.compile(r"^www\.[\w-]+(\.[\w-]+)+(/\S*)?$", re.IGNORECASE)
_CAPITALISED_WORD_RE = re.compile(r"^[A-Z][a-z]{3,}$")  # "Kathmandu", not "children"/"nscW4C5"


def _has_letter(value: str) -> bool:
    # Unicode categories L* (letters) and M* (combining marks). str.isalpha() is False for the
    # Devanagari vowel signs (Mn/Mc), so Nepali words would otherwise look "less than half
    # letters".
    return any(unicodedata.category(c)[0] in "LM" for c in value)


def _has_unit_with_digit(value: str, tokens: list[str]) -> bool:
    if not any(c.isdigit() for c in value):  # isdigit() is True for Devanagari digits (Nd)
        return False
    if _GLUED_UNIT_RE.match(value):
        return True
    return any(t.strip(".,:;()").lower() in _UNIT_TOKENS for t in tokens)


def is_human_text(value: str, min_chars: int) -> bool:
    """Heuristics deciding whether a decoded payload string is something a person would read.

    The decision rests on POSITIVE rejection signals, not on a letter ratio: fees ("Rs. 5,000",
    "रु १०००"), durations ("३५ दिन") and hours ("10:00 AM") are mostly digits and punctuation,
    and Devanagari digits/vowel signs are not str.isalpha(), so any ratio gate silently deletes
    exactly the facts a citizen acts on (found by review, 2026-10-12).

    Rejected: too short; React references ("$undefined"); nested JSON and inline CSS; ISO
    timestamps; SVG path data; Tailwind class lists; single ASCII tokens that are identifiers or
    file paths ("children", "nscW4C5_W8jm...", "/ne", "static/chunks/x.js"); digit-only
    strings that are not phone numbers ("0 0 24 24").
    Kept before those tests: a digit together with a currency/time/duration word; phone numbers,
    emails, URLs and bare www hosts; dates.
    """
    if len(value) < min_chars:
        return False
    if value.startswith(("$", "{", "[")) or "{" in value or "}" in value:
        return False  # React refs, nested JSON, and inline CSS ("body{color:#000}")
    if _TIMESTAMP_RE.match(value):
        return False
    tokens = value.split()
    if _has_unit_with_digit(value, tokens):
        return True
    if len(tokens) == 1:
        if _EMAIL_RE.match(value) or _DATE_RE.match(value):
            return True
        if _URL_RE.match(value) or _WWW_RE.match(value):
            return not _ASSET_URL_RE.search(value)
        if _PHONE_RE.match(value):
            return bool(_DIGIT_RUN_RE.search(value))
        if not value.isascii():
            # A Devanagari word or number ("राहदानी", "१०००") is text.
            return _has_letter(value) or any(c.isdigit() for c in value)
        # A single ASCII word is usually an identifier ("default", "div", "ne", a build id);
        # a Capitalised alphabetic word is a name ("Kathmandu").
        return bool(_CAPITALISED_WORD_RE.match(value))
    if _SVG_PATH_RE.match(value) and any(c.isalpha() for c in value):
        return False
    if _PHONE_RE.match(value):
        return bool(_DIGIT_RUN_RE.search(value))
    if _looks_like_class_list(tokens):
        return False
    # No letters at all and not a phone number: viewBox values, coordinates, "1 2 3".
    return _has_letter(value)


def _text_to_blocks(text: str, min_chars: int) -> list[str]:
    """One decoded string -> blocks. HTML fragments go through the same splitter as the DOM so
    the same sentence yields the same block text in both sources (needed for de-duplication)."""
    if _HTML_FRAGMENT_RE.search(text):
        # Rich text from the CMS is prose by construction, so the identifier heuristics of
        # is_human_text do not apply (they would drop a one-word heading such as "Fees").
        fragment = dom_blocks(f"<html><body>{text}</body></html>")
        return [b for b in fragment if any(c.isalnum() for c in b)]
    else:
        # Descriptions use "\n" between address lines; each line is its own unit.
        candidates = [normalize_text(line) for line in text.split("\n")]
    return [c for c in candidates if is_human_text(c, min_chars)]


def _flight_rows(stream: bytes) -> list[tuple[bytes, bytes]]:
    """Split the flight stream into (kind, body) rows.

    Rows are separated by newlines (newlines inside JSON strings are escaped, so a raw newline
    always ends a row) EXCEPT text rows `id:T<hexlen>,<text>`, which carry <hexlen> raw bytes
    that may contain newlines. Hence a small sequential parser instead of split("\\n").
    """
    rows: list[tuple[bytes, bytes]] = []
    pos = 0
    while pos < len(stream):
        header = _ROW_RE.match(stream, pos)
        if header is None:  # stray bytes: skip to the next line instead of looping forever
            newline = stream.find(b"\n", pos)
            pos = len(stream) if newline < 0 else newline + 1
            continue
        start = header.end()
        text_header = _TEXT_ROW_RE.match(stream, start)
        if text_header is not None:
            length = int(text_header.group(1), 16)
            body = stream[text_header.end() : text_header.end() + length]
            rows.append((b"T", body))
            pos = text_header.end() + length
            continue
        end = stream.find(b"\n", start)
        end = len(stream) if end < 0 else end
        body = stream[start:end]
        # I[...] = client-component imports, HL[...] = stylesheet hints: file names, not text.
        kind = b"I" if body.startswith((b"I[", b"HL[")) else b"J"
        rows.append((kind, body))
        pos = end + 1
    return rows


def payload_strings(html: str) -> list[str]:
    """Every decoded string value of the flight payload, in stream order (keys and import rows
    excluded). Text rows (`id:T..,<html>`) come out as one string each.

    The chunks are concatenated BEFORE parsing: Next.js splits the stream across several
    self.__next_f.push() calls at arbitrary points, sometimes in the middle of a string.
    """
    stream = "".join(payload_chunks(html)).encode("utf-8")
    strings: list[str] = []
    for kind, body in _flight_rows(stream):
        text = body.decode("utf-8", errors="replace")
        if kind == b"I":
            continue
        if kind == b"T":
            strings.append(text)
            continue
        for match in _STRING_RE.finditer(text):
            if match.group(2) != ":":  # a string followed by ':' is a JSON key
                strings.append(json_string(match.group(1)))
    return strings


def payload_blocks(html: str, min_chars: int) -> list[str]:
    """Human-readable text blocks from the flight payload, in stream order."""
    blocks: list[str] = []
    for text in payload_strings(html):
        blocks.extend(_text_to_blocks(text, min_chars))
    return blocks


# ------------------------------------------------------------------------ per page -----------


@dataclass(frozen=True)
class Block:
    source: str  # "dom" | "payload"
    text: str


def page_blocks(html: str, payload_min_chars: int) -> list[Block]:
    """DOM blocks first, then payload blocks, each text once per page.

    A sentence the server rendered into the DOM also sits in the payload (hydration data), so
    payload blocks whose text is already known are dropped: the DOM copy wins, and what remains
    marked "payload" is genuinely payload-only (the phone numbers of /concurrent-locations).
    """
    seen: set[str] = set()
    result: list[Block] = []
    for source, texts in (
        (DOM, dom_blocks(html)),
        (PAYLOAD, payload_blocks(html, payload_min_chars)),
    ):
        for text in texts:
            if text not in seen:
                seen.add(text)
                result.append(Block(source, text))
    return result


def embedded_document_url(html: str, base_url: str) -> str | None:
    """Absolute URL of the first <iframe src> that points at a document file, else None.

    Two places: a real <iframe> in the DOM, or inside rich text in the payload (the legal pages
    carry `<div class="raw-html-embed"><iframe src="https://...pdf">` as a string value).
    The page itself has no text; the law is in the PDF (step 007b reads it).
    """
    for source in [html, *(t for t in payload_strings(html) if "<iframe" in t)]:
        for frame in Selector(text=source).css("iframe"):
            src = (frame.attrib.get("src") or "").strip()
            if src and looks_like_document(src):
                return urljoin(base_url, src)
    return None


# --------------------------------------------------------------------- chrome removal --------


def document_frequency(pages: list[list[Block]]) -> dict[str, float]:
    """Share of the pages (0..1) that carry each distinct block text. A text repeated inside
    one page counts once. `pages` must hold DISTINCT pages (the caller de-duplicates by hash)."""
    counts: dict[str, int] = {}
    for blocks in pages:
        for text in {b.text for b in blocks}:
            counts[text] = counts.get(text, 0) + 1
    return {text: n / len(pages) for text, n in counts.items()}


def chrome_blocks(pages: list[list[Block]], share: float) -> set[str]:
    """Texts that appear on at least `share` of the pages (document frequency). The share is a
    configuration value; see site_rules.toml for why it is what it is."""
    if not pages:
        return set()
    # round(): 0.75 * 4 pages must compare equal to 3/4, not 0.7500000000000001.
    return {t for t, f in document_frequency(pages).items() if round(f - share, 9) >= 0}


def threshold_gap_violations(
    frequencies: dict[str, float], threshold: float, margin: float
) -> list[tuple[str, float]]:
    """Blocks whose document frequency lies within `margin` of the chrome threshold. Such a
    block is one small change in the page mix away from flipping between "chrome" (deleted) and
    "content" (kept); the threshold is only trustworthy while this list is empty."""
    return sorted(
        ((t, f) for t, f in frequencies.items() if abs(f - threshold) < margin),
        key=lambda item: item[1],
    )


def remove_chrome(blocks: list[Block], chrome: set[str]) -> tuple[list[Block], int]:
    kept = [b for b in blocks if b.text not in chrome]
    return kept, len(blocks) - len(kept)


def to_segments(blocks: list[Block]) -> list[dict]:
    """Merge consecutive blocks of one source into {source, text} segments (newline-joined).

    GRANULARITY WARNING for steps 012 (chunking) and 016 (citations): blocks are emitted DOM
    first, then payload, so a page has AT MOST TWO segments. "Per segment" means "per source";
    the interleaving of DOM and payload text in the original page is not preserved. A citation
    may say "this text came from the page's visible text / its embedded data", not "from this
    position on the page".
    """
    segments: list[dict] = []
    for block in blocks:
        if segments and segments[-1]["source"] == block.source:
            segments[-1]["text"] += "\n" + block.text
        else:
            segments.append({"source": block.source, "text": block.text})
    return segments
