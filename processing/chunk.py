"""Split each record's authoritative text into chunks sized for BAAI/bge-m3 (step 012).

Pure logic, no file I/O and no tokenizer import: the caller passes `count_tokens`, which is the
real bge-m3 tokenizer in the CLI (processing/chunk_run.py) and a cheap fake in the tests.

The one property everything is built around (the ROUND-TRIP INVARIANT): for every record, take each
chunk's `text`, remove its first `overlap_chars` characters (the overlap carried from the previous
chunk), and concatenate in `chunk_index` order. The result is the record's input text, character for
character. That is why a chunk is always a plain slice of the source text and nothing is ever
stripped, re-joined with a different separator or "cleaned": a citation can quote the chunk and it
will match the page.

Measured on the corpus these numbers were chosen for (all 10,628 records): 59,930,076 characters of
text, about 15.9 million bge-m3 tokens at 3.78 characters per token (median over 184 sampled
records; Nepali 3.73, English 3.91).
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable
from typing import NamedTuple

from processing.metadata import MetadataError, check_plan, count_scripts

# Target chunk size in bge-m3 tokens. About 1,900 characters at 3.78 chars/token: big enough for a
# whole fee table or a list of required documents, small enough that one chunk is one topic.
TARGET_TOKENS = 512
# 15% of the target (512 * 0.15 = 76.8, rounded up). A fact that sits on a chunk boundary (a fee and
# its currency, a document and the condition on it) is then whole in at least one of the two chunks.
OVERLAP_TOKENS = 77
# Hard cap for a single piece of text that cannot be split at a sentence boundary. bge-m3 accepts
# 8192 tokens, so nothing is truncated at this size; the cap exists to catch pathological input
# (a 5,000-character run with no sentence end), which then gets cut at a word boundary.
MAX_TOKENS = 1024
# The stub floor: a record with fewer Devanagari + ASCII letters than this produces no chunk.
# Measured: 5,424 of 10,628 records are under 200 characters and hold 0.8% of the corpus; they are
# "No contents found." / "Updated: <date>" stubs that would only add noise to retrieval.
MIN_LETTERS = 30
# Largest single atom kept whole. MAX_TOKENS caps a whole chunk, and a chunk holding one big atom
# also carries the overlap, so the atom itself must leave room for it.
ATOM_LIMIT = MAX_TOKENS - OVERLAP_TOKENS

RECORD_VERSION = 1

# The ladder, coarsest first. Order is driven by what the corpus actually has: only 1,457 of 10,628
# records have any blank line, so blocks rarely fire; 9,171 have none at all, and inside records
# over 2,000 characters lines run median 39 / p90 89 characters, so the LINE is the primary
# boundary; 254 lines exceed 1,000 characters, and only those need sentences.
BLOCK, LINE, SENTENCE, TOKEN_WINDOW, END_OF_RECORD = (
    "block",
    "line",
    "sentence",
    "token_window",
    "end_of_record",
)

SKIP_BELOW_FLOOR = "below_letter_floor"
SKIP_EMPTY = "empty_after_strip"

# Metadata copied verbatim from tags.json onto every chunk (CLAUDE.md: every chunk inherits it).
TAG_FIELDS = (
    "source_url",
    "title",
    "crawl_date",
    "office_name_ne",
    "office_name_en",
    "government_level",
    "province",
    "district",
    "local_level",
    "language",
    "is_ocr",
    "document_type",
)

_BLOCK_SEP = re.compile(r"(\n\n+)")
_LINE_SEP = re.compile(r"(\n+)")
_DIGIT = "0-9०-९"  # ASCII and Devanagari digits
# A sentence ends after danda, "?", "!", or a "." that is followed by whitespace ("2.5" and
# "www.x.np" are not ends), plus the whitespace after it. The danda is ALSO a numeric separator in
# this corpus (२०८३।०८४ is a fiscal year, २०८२।१२।०४ a date), so a danda with a digit on BOTH
# sides is not an end: the first alternative accepts a danda not preceded by a digit, the second a
# danda not followed by one, and together they reject exactly "digit।digit".
# Known: it also splits after abbreviations such as "Rs. " and "No. ". Harmless: sentences are only
# used to cut lines longer than the target, and the round trip holds wherever the cuts fall.
_SENTENCE_END = re.compile(rf"(?:(?<![{_DIGIT}])।|।(?![{_DIGIT}])|[?!]|\.(?=\s))\s*")
# Leading \s* so that a piece that STARTS with whitespace is not silently dropped by findall (the
# trailing \s* already eats inner whitespace, so the leading one only ever matches at the start).
_WORD = re.compile(r"\s*\S+\s*")


# 017d-2: a run of OCR pages left out by the readability gate is replaced by one marker line.
# The chunker treats it as a HARD boundary: text before and after a gap is not adjacent in the
# source, so a chunk (or its overlap) must never splice a fee row onto an unrelated label.
_GAP_MARKER = re.compile(r"\s*\[पृष्ठ [^\]\n]* हटाइयो / pages? [^\]\n]* omitted: unreadable OCR\]\s*")


def gap_marker(first: int, last: int) -> str:
    """The marker line for skipped pages first..last (kept short; bilingual as chunks are Nepali)."""
    span = f"{first}" if first == last else f"{first}–{last}"
    return f"[पृष्ठ {span} हटाइयो / pages {span} omitted: unreadable OCR]"


def _is_gap(atom_text: str) -> bool:
    return _GAP_MARKER.fullmatch(atom_text) is not None


class ChunkError(ValueError):
    """The inputs do not reconcile (a planned record has no tags, a tag field is missing)."""


class Atom(NamedTuple):
    """An indivisible piece of the text, as far as the packer is concerned."""

    text: str
    kind: str  # the coarsest boundary that ENDS this atom: block / line / sentence / token_window
    tokens: int
    windowed: bool  # came out of a hard token window (the pathological case)


class Chunk(NamedTuple):
    index: int
    text: str  # a slice of the source: overlap + new text
    overlap_chars: int  # leading characters of `text` that the previous chunk also ends with
    token_count: int
    split_reason: str
    windowed: bool  # built from a hard-window piece (the designed path for an oversized run)
    over_cap: bool  # token_count > MAX_TOKENS: a real defect a person must look at


# ------------------------------------------------------------------------ 1. splitting ----------


def _split_after(text: str, separator: re.Pattern) -> list[str]:
    """Pieces that concatenate back to `text`, each keeping the separator that ends it."""
    parts = separator.split(text)  # [content, sep, content, sep, ..., content]
    pieces = []
    for i in range(0, len(parts), 2):
        piece = parts[i] + (parts[i + 1] if i + 1 < len(parts) else "")
        if piece:
            pieces.append(piece)
    return pieces


def _split_sentences(text: str) -> list[str]:
    pieces, start = [], 0
    for match in _SENTENCE_END.finditer(text):
        if match.end() > start:
            pieces.append(text[start : match.end()])
            start = match.end()
    if start < len(text):
        pieces.append(text[start:])
    return pieces


def _hard_windows(text: str, count_tokens: Callable[[str], int]) -> list[str]:
    """Cut `text` into runs of whole words of at most TARGET_TOKENS (never inside a word)."""
    words = _WORD.findall(text)
    windows, i = [], 0
    while i < len(words):
        # Largest k with tokens(words[i:i+k]) <= TARGET, by binary search (each probe is a real
        # tokenizer call, so a linear scan over a long run would be quadratic). At least one word
        # always goes in: a single word longer than the target cannot be split without breaking it.
        lo, hi = 1, len(words) - i
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if count_tokens("".join(words[i : i + mid])) <= TARGET_TOKENS:
                lo = mid
            else:
                hi = mid - 1
        windows.append("".join(words[i : i + lo]))
        i += lo
    # Fail loudly here: a window list that does not rejoin to the input would silently misalign
    # every later offset in chunk_text.
    if "".join(windows) != text:
        raise ChunkError("internal error: hard windows do not rejoin to the original text")
    return windows


_LEVELS = (BLOCK, LINE, SENTENCE)


def _atoms(text: str, count_tokens: Callable[[str], int], level: int = 0) -> list[Atom]:
    """Walk the ladder only as far as needed: a piece that fits TARGET_TOKENS is not split further."""
    kind = _LEVELS[level]
    if kind == BLOCK:
        pieces = _split_after(text, _BLOCK_SEP)
    elif kind == LINE:
        pieces = _split_after(text, _LINE_SEP)
    else:
        pieces = _split_sentences(text)

    atoms: list[Atom] = []
    for piece in pieces:
        tokens = count_tokens(piece)
        if tokens <= TARGET_TOKENS:
            atoms.append(Atom(piece, kind, tokens, False))
        elif level + 1 < len(_LEVELS):
            atoms.extend(_atoms(piece, count_tokens, level + 1))
        elif tokens <= ATOM_LIMIT:
            atoms.append(Atom(piece, kind, tokens, False))  # one long sentence, kept whole
        else:
            # `or [piece]`: if no window came back, keep the piece whole (flagged over the cap by
            # the packer) rather than drop text or crash on atoms[-1]; one bad input must not
            # kill a whole site's run.
            windows = _hard_windows(piece, count_tokens) or [piece]
            atoms.extend(Atom(w, TOKEN_WINDOW, count_tokens(w), True) for w in windows)
        # The piece ended at THIS level's boundary, so its last atom reports that coarser reason
        # (a block that was cut into lines still ends on a block boundary).
        atoms[-1] = atoms[-1]._replace(kind=kind)
    return atoms


# -------------------------------------------------------------------------- 2. overlap ----------


def _overlap_start(text: str, floor: int, end: int, count_tokens: Callable[[str], int]) -> int:
    """Where the next chunk's overlap begins in `text`; `end` means "no overlap".

    The window is the trailing OVERLAP_TOKENS of text[floor:end] (`floor` = where the previous
    chunk's own new text began, so an overlap never reaches back into the overlap before it). The
    start is then moved forward, never back, to a line start if there is one in the window, else to
    the start of a word: an overlap that begins mid-word would hand the embedder a broken token.
    """
    if end <= floor:
        return end
    lo, hi = floor, end  # smallest start whose tail fits OVERLAP_TOKENS
    while lo < hi:
        mid = (lo + hi) // 2
        if count_tokens(text[mid:end]) <= OVERLAP_TOKENS:
            hi = mid
        else:
            lo = mid + 1
    raw = lo
    if raw == floor or text[raw - 1] == "\n":
        start = raw  # `floor` is an atom boundary; a position after "\n" is a line start
    else:
        newline = text.find("\n", raw, end - 1)
        if newline != -1:
            start = newline + 1
        else:
            start = end
            for p in range(raw, end):
                if text[p - 1].isspace() and not text[p].isspace():
                    start = p
                    break
    # An overlap with no real text in it (only whitespace) is worth nothing.
    return start if text[start:end].strip() else end


# --------------------------------------------------------------------------- 3. packing ----------


def chunk_text(text: str, count_tokens: Callable[[str], int]) -> list[Chunk]:
    """Chunks of one record's text. Greedy: add atoms until the next would pass TARGET_TOKENS."""
    atoms = _atoms(text, count_tokens)
    chunks: list[Chunk] = []
    i = pos = 0  # next atom, and its character offset in `text`
    new_start = 0  # where the previous chunk's own new text began
    while i < len(atoms):
        # No overlap across a gap: the previous chunk ended on the marker, so start fresh.
        after_gap = bool(chunks) and _is_gap(atoms[i - 1].text)
        start = _overlap_start(text, new_start, pos, count_tokens) if chunks and not after_gap else pos
        used = count_tokens(text[start:pos]) if start < pos else 0
        j, end, windowed = i, pos, False
        # The overlap counts toward the target, so a chunk is about TARGET_TOKENS in all. An atom
        # is always taken when the chunk has none yet, so every chunk makes progress.
        while j < len(atoms) and (j == i or used + atoms[j].tokens <= TARGET_TOKENS):
            used += atoms[j].tokens
            end += len(atoms[j].text)
            windowed = windowed or atoms[j].windowed
            j += 1
            if _is_gap(atoms[j - 1].text):
                break  # the marker closes this chunk; the next one starts after the gap
        body = text[start:end]
        tokens = count_tokens(body)
        if tokens > MAX_TOKENS and start < pos:
            # Token counts of pieces do not add up exactly; if the overlap pushed the chunk over
            # the cap, the overlap is what gets dropped (the invariant holds with overlap_chars=0).
            start, body = pos, text[pos:end]
            tokens = count_tokens(body)
        chunks.append(
            Chunk(
                index=len(chunks),
                text=body,
                overlap_chars=pos - start,
                token_count=tokens,
                split_reason=atoms[j - 1].kind if j < len(atoms) else END_OF_RECORD,
                windowed=windowed,
                over_cap=tokens > MAX_TOKENS,
            )
        )
        new_start, pos, i = pos, end, j
    return chunks


def below_letter_floor(text: str) -> bool:
    """True if the text has fewer than MIN_LETTERS Devanagari + ASCII letters (a stub)."""
    return sum(count_scripts(text)) < MIN_LETTERS


# ------------------------------------------------------------------------- 4. whole run ----------


def _embed_prefix(tag: dict) -> str | None:
    """The title line step 013 MAY prepend when embedding; text itself is never modified.

    Why it is stored beside the text and not in it: a chunk from the middle of the 683-page tariff
    book says nothing about customs duty, and step 005 found all 86 /process/ pages share one
    identical <title> and have no headings, so the title is the only context there is. But the
    prefix helps the embedding and would hurt everything else: citations must quote the real page
    text and the full-text index must match it, so `text` stays clean and step 013 decides whether
    to embed the prefix.
    """
    title = (tag.get("title") or "").strip()
    return f"{title} — {tag['office_name_ne']}" if title else None


def chunk_all(
    plan: dict,
    tags: dict[str, dict],
    texts: dict[str, str],
    count_tokens: Callable[[str], int],
    ocr_usage: dict[str, dict] | None = None,
) -> tuple[list[dict], dict[str, dict], list[str], dict[str, dict]]:
    """(chunk rows ordered by (content_hash, chunk_index), skipped records, review notes, windowed).

    `review` (exit 2) holds real defects only: a record that produced no chunk, or a chunk over
    MAX_TOKENS, one note per record. `windowed` (sha -> source_url + chunk indexes) is DATA, not a
    defect: records that used the designed hard-window path for an oversized run.

    `tags`: sha -> tags.json record. `texts`: sha -> authoritative text with shared blocks removed.
    A planned record with no tags entry or a missing tag field is an error, never a default.

    `ocr_usage` (017d-2): sha -> {"pages_used", "skipped_fail", "skipped_empty"} for records whose
    OCR text was gated page by page. Those records' chunks get an `ocr_gate` key with it; chunks of
    every other record are unchanged. rag/selection.py reads it as the evidence that a reviewed
    OCR record really supplied the text.
    """
    ocr_usage = ocr_usage or {}
    try:
        check_plan(plan)
    except MetadataError as exc:
        raise ChunkError(str(exc)) from exc

    rows: list[dict] = []
    skipped: dict[str, dict] = {}
    review: list[str] = []
    windowed: dict[str, dict] = {}
    for sha, entry in sorted(plan["records"].items()):
        if not entry["include_in_chunking"]:
            skipped[sha] = {"source_url": entry["url"], "reason": entry["reason"]}
            continue
        if sha not in tags:
            raise ChunkError(f"{entry['url']}: in the plan but not in tags.json; re-run step 010b")
        if sha not in texts:
            raise ChunkError(f"{entry['url']}: no authoritative text for a planned record")
        tag = tags[sha]
        missing = [f for f in TAG_FIELDS if f not in tag]
        if missing:
            raise ChunkError(f"{entry['url']}: tags.json lacks {missing}; re-run step 010b")

        text = texts[sha]
        if not text.strip():
            skipped[sha] = {"source_url": entry["url"], "reason": SKIP_EMPTY}
            continue
        if below_letter_floor(text):
            skipped[sha] = {"source_url": entry["url"], "reason": SKIP_BELOW_FLOOR}
            continue
        chunks = chunk_text(text, count_tokens)
        if not chunks:  # cannot happen for non-empty text; checked because it would be silent
            review.append(f"{entry['url']}: above the letter floor but produced no chunk")
            continue

        # Only the owner of the shared FAQ body lists the pages that embed it (see README 010a):
        # without them 78 real pages would vanish from the citations of those chunks.
        from_shared = bool(entry["holds_shared_body"])
        urls = {entry["url"], *entry["duplicate_urls"]}
        if from_shared:
            urls.update(entry["shared_body_carrier_urls"])
        over = [c.index for c in chunks if c.over_cap]
        if over:
            review.append(
                f"{entry['url']}: chunk(s) {over} have more than {MAX_TOKENS} tokens "
                "(an unbroken run with no whitespace?)"
            )
        used_window = [c.index for c in chunks if c.windowed]
        if used_window:
            windowed[sha] = {"source_url": entry["url"], "chunks": used_window}
        for chunk in chunks:
            rows.append(
                {
                    "record_version": RECORD_VERSION,
                    "content_hash": sha,
                    "chunk_index": chunk.index,
                    "text": chunk.text,
                    "overlap_chars": chunk.overlap_chars,
                    "token_count": chunk.token_count,
                    "char_count": len(chunk.text),
                    "embed_prefix": _embed_prefix(tag),
                    "citation_urls": sorted(urls),
                    "from_shared_body": from_shared,
                    "split_reason": chunk.split_reason,
                    **{field: tag[field] for field in TAG_FIELDS},
                    **({"ocr_gate": ocr_usage[sha]} if sha in ocr_usage else {}),
                }
            )
    return rows, skipped, review, windowed


def _percentile(sorted_values: list[int], percent: int) -> int:
    """Nearest-rank percentile of an ascending list (0 for an empty one); integer maths only."""
    if not sorted_values:
        return 0
    rank = max(1, -(-percent * len(sorted_values) // 100))  # ceil(percent * n / 100)
    return sorted_values[rank - 1]


def _breakdown(rows: list[dict], field: str) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    for row in rows:
        entry = out.setdefault(
            "null" if row[field] is None else str(row[field]),
            {"chunks": 0, "tokens": 0, "text_bytes": 0},
        )
        entry["chunks"] += 1
        entry["tokens"] += row["token_count"]
        entry["text_bytes"] += len(row["text"].encode("utf-8"))
    return dict(sorted(out.items()))


def build_index(
    rows: list[dict], skipped: dict[str, dict], windowed: dict[str, dict] | None = None
) -> dict:
    """index.json: the numbers step 013 needs to choose what to upload (500 MB hosted cap)."""
    tokens = sorted(r["token_count"] for r in rows)
    return {
        "record_version": RECORD_VERSION,
        "settings": {
            "target_tokens": TARGET_TOKENS,
            "overlap_tokens": OVERLAP_TOKENS,
            "max_tokens": MAX_TOKENS,
            "min_letters": MIN_LETTERS,
        },
        "token_window_records": dict(sorted((windowed or {}).items())),
        "counts": {
            "records_chunked": len({r["content_hash"] for r in rows}),
            "records_skipped": len(skipped),
            "records_skipped_by_reason": dict(
                sorted(Counter(s["reason"] for s in skipped.values()).items())
            ),
            "chunks": len(rows),
            # Hard-window use is reported, not failed: it is the designed path for an oversized
            # run of text, and its chunks are at most TARGET_TOKENS.
            "chunks_from_token_window": sum(len(w["chunks"]) for w in (windowed or {}).values()),
            "records_with_token_window": len(windowed or {}),
            "tokens": sum(tokens),
            "text_bytes": sum(len(r["text"].encode("utf-8")) for r in rows),
            # halfvec(1024) = 1024 dimensions * 2 bytes = 2048 bytes per vector (no index, no row
            # overhead): the floor of what the vectors cost in the hosted database.
            "estimated_vector_bytes": len(rows) * 2048,
            "chunk_token_percentiles": {
                "min": tokens[0] if tokens else 0,
                "p50": _percentile(tokens, 50),
                "p90": _percentile(tokens, 90),
                "p99": _percentile(tokens, 99),
                "max": tokens[-1] if tokens else 0,
            },
            "by_document_type": _breakdown(rows, "document_type"),
            "by_language": _breakdown(rows, "language"),
        },
    }
