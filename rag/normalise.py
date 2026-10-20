"""One shared text normalisation for keyword search (step 015a).

The SAME function runs on documents (db/load_chunks.py fills chunks.text_search with it) and
on queries (rag/search.py keyword_search). That symmetry is the whole point: exact keyword
matching only works when both sides were folded the same way. Step 009 recorded the rule that
user queries must be normalised exactly as documents are; this module is where it lives.

chunks.text itself is never altered. We show and cite the citizen the original text and only
*match* against the normalised copy.
"""

from __future__ import annotations

import unicodedata

# Zero-width non-joiner / joiner. Step 009 strips them in the OCR path but the HTML path keeps
# them, so two copies of the same word can differ by an invisible character. Vector search
# absorbs that; exact matching does not.
_JOINERS = {0x200C: None, 0x200D: None}

# Devanagari digits U+0966..U+096F -> ASCII 0-9. A query typed "2081" must match "२०८१".
_DIGITS = {0x0966 + i: ord("0") + i for i in range(10)}

_TABLE = {**_JOINERS, **_DIGITS}

# Function words that carry no retrieval signal ("how do I get the ..."). They would match
# nearly every chunk and drown the content terms. This list is NOT linguistics: it was seeded
# by hand from the words that open our smoke questions and is tuned by measurement against
# eval/questions/smoke.jsonl. Add a word only when a measured query shows it hurting.
# Entries are compared after normalise_for_search() + casefold(), so write them plainly.
STOP_WORDS = frozenset({
    # Nepali
    "के", "कसरी", "गर्ने", "गर्नुपर्छ", "कति", "चाहिन्छ", "हो", "छ", "र", "मा", "को",
    "लागि", "भई", "कहाँ",
    # English
    "what", "how", "do", "i", "is", "are", "the", "a", "an", "for", "to", "in", "of", "my",
    "where", "does",
    # Added after measuring smoke q09/q11/q13/q16: these leaked into the OR query and pulled
    # in unrelated chunks. Romanized Nepali function words (users type them; see CLAUDE.md)
    # and two English leftovers ("as", and the "s" of "department's").
    "ko", "ma", "lagi", "kun", "kati", "jane", "as", "s",
})


def normalise_for_search(text: str) -> str:
    """NFC, strip ZWNJ/ZWJ, fold Devanagari digits to ASCII. Pure and idempotent.

    A NUL is deliberately NOT touched: 008b's rule is that a NUL proves a character was lost
    upstream, so it must keep failing loudly at the loader rather than be cleaned up here.
    Joiners are stripped BEFORE NFC so the composition step sees the final character
    sequence; that ordering is what makes a second pass a no-op."""
    return unicodedata.normalize("NFC", text.translate(_TABLE))


def _is_word_char(ch: str) -> bool:
    # Letters, combining marks and numbers. Python's \w would split Devanagari words at
    # vowel signs (they are category M, not alphanumeric), so classify by category instead.
    return unicodedata.category(ch)[0] in "LMN"


def extract_terms(query: str) -> list[str]:
    """Content terms of a query: normalised, lower-cased, stop words dropped, duplicates
    removed (first occurrence wins). May be empty; callers must treat that as 'no search'."""
    text = normalise_for_search(query).casefold()
    # Split on anything that is not a word character; "के-के" therefore becomes two के.
    words: list[str] = []
    current: list[str] = []
    for ch in text:
        if _is_word_char(ch):
            current.append(ch)
        elif current:
            words.append("".join(current))
            current = []
    if current:
        words.append("".join(current))
    seen: set[str] = set()
    terms = []
    for w in words:
        if w in STOP_WORDS or w in seen:
            continue
        seen.add(w)
        terms.append(w)
    return terms
