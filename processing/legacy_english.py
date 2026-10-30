"""AUDIT-ONLY detector: English words that were typed in a Preeti font, then converted to Unicode.

The damage (step 017m-1): somebody typed "Personal" or "www.ird.gov.np" while a Preeti font was
active. A CMS converter turned each Latin keystroke into the Devanagari letter Preeti draws for
that key, so the page now holds "एभचकयलब" (= P e r s o n a l). This is NOT raw Preeti (the text is
already Devanagari, so processing/legacy_text.py never sees it) and it is NOT mark-initial damage
(unicode_damage.py), so neither existing rule fires.

The idea: run the Preeti table BACKWARDS. For each Devanagari token, recover the keystrokes that
would have produced it; if they spell a word the corpus itself uses in English, the token is
English typed in the wrong font. Nothing here changes any text or any selection decision.

HOW THE INVERSE IS BUILT AND WHERE IT IS AMBIGUOUS (every point is a measured limit):
  * Several keys can draw the same output ("फ" = `m` or `km`; "आ" = `cf` or `c`+`f`). A greedy
    longest-match parse would pick one and be wrong half the time, so candidates() enumerates EVERY
    segmentation (a superset of the greedy parse). The price is a few more chances for a Nepali
    word to collide with an English one, which the audit measures instead of hiding.
  * Only LETTER keys are used (plus `.` for the danda). Keys such as `'` `[` `]` `}` `\\` `|`
    draw matras and halant that never occur in an English word, so a token needing one is not
    English by construction. This is the main precision lever.
  * Case is thrown away: Preeti's capital keys draw half-forms (`S` = क्, `s` = क), and the
    vocabulary is lower-case, so both invert to `s`.
  * The page's own converter differs from our 008a table in three ways that chunk 246 proves:
        `i` draws "ष्" (halant included), not "ष"      -> extra inverse "ष्" -> i
        `B` draws "द्य"; our table leaves B unmapped     -> extra inverse "द्य" -> b
        `m` was left as a LATIN 'm' (e.g. "क्गदmष्ककष्यल")  -> 'm' passes through inside a token
    Every OTHER capital key absent from our table (C E I Q ...) is not inverted, so words that
    use them are missed. That is a recall limit; this audit does not try to fix it.
  * Short `ि` (key `l`) is typed before its consonant in Preeti, so the converter may leave it at
    the front of the NEXT word ("एभचकयलब ितथा"). A leading `ि` is therefore moved back onto the
    previous word, and each `ि` is tried both in place and hoisted before the previous letter.
  * The reph (`{` = र्) is not inverted: its position cannot be recovered from the output.

MEASURED LIMITS (2026-10-30, on the 29,786 kept chunks):
  * min length 3: ~2,544 chunks flagged, ~2.5% precision on a 40-sample. Short Nepali words
    collide with corpus junk in the vocabulary (e.g. बचत -> "art"). Unusable as a detector.
  * min length 5: 17 flagged, 17/17 true (16 on ird.gov.np/faq/, 1 on mofa). Precision is high.
  * Recall at length 5 is only about half on ird.gov.np/faq/: 31 chunks carry the 3-letter "PAN"
    junk "एब्ल्", which length 5 cannot see. Raising recall costs precision; that trade is open.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable

from processing.preeti_map import CHAR_MAP, REPH, SEQUENCE_MAP, SHORT_I

# --- the inverse table --------------------------------------------------------------------
# Extras observed in the damaged page itself (see module docstring); not part of preeti_map.py,
# which stays the single verified table.
_EXTRA_INVERSE = {"ष्": "i", "द्य": "b"}
_SHORT_I_SIGN = "ि"


def build_inverse() -> dict[str, list[str]]:
    """Unicode output -> every LETTER keystroke sequence that draws it (danda -> '.')."""
    inverse: dict[str, list[str]] = {}
    for table in (SEQUENCE_MAP, CHAR_MAP):
        for keys, out in table.items():
            if out in (SHORT_I, REPH):  # sentinels, handled separately / not invertible
                continue
            if out == "।":
                inverse.setdefault(out, []).append(keys)  # '.', kept so domains can be rebuilt
                continue
            # letters only: a token needing a punctuation key cannot be an English word
            if all(ch.isascii() and ch.isalpha() for ch in keys):
                inverse.setdefault(out, []).append(keys.lower())
    for out, key in _EXTRA_INVERSE.items():
        inverse.setdefault(out, []).append(key)
    return inverse


INVERSE = build_inverse()
_MAX_UNIT = max(len(k) for k in INVERSE)
# Partial parses kept per position. Repeated ambiguous letters (e.g. "फ" = `m` or `km`) double the
# count each time and reach 128 candidates at 20 chars, so long tokens DO hit this cap. Truncation
# always happens after sorted() so the surviving parses never depend on hash randomisation.
_CAP = 64

# A "damage token": a run of Devanagari plus the stray Latin `m` (and joiners), containing at
# least one Devanagari character. Punctuation splits runs, like whitespace does.
_RUN = re.compile("[ऀ-ॿ‌‍m]+")
_DEVANAGARI = re.compile("[ऀ-ॿ]")
# `ि` that has drifted past a space onto the next word: put it back on the word before.
_DRIFTED_I = re.compile(r"(\S)(\s+)" + _SHORT_I_SIGN)
_VOWEL = re.compile("[aeiouy]")
_DOMAIN = re.compile(r"[a-z]+(?:\.[a-z]+)+")
_DOMAIN_END = (".gov.np", ".com", ".org", ".net", ".edu.np", ".np")


def candidates(token: str) -> set[str]:
    """Every lower-case ASCII string the token could be the Preeti rendering of."""
    token = token.replace("‌", "").replace("‍", "")
    # states[i]: partial keystroke lists (one entry per output unit) covering token[:i]
    states: list[set[tuple[str, ...]]] = [set() for _ in range(len(token) + 1)]
    states[0].add(())
    for i, ch in enumerate(token):
        if not states[i]:
            continue
        here = sorted(states[i])[:_CAP]
        if ch == "m":  # the converter left this key as plain Latin
            states[i + 1].update(p + ("m",) for p in here)
            continue
        if ch == _SHORT_I_SIGN:
            for p in here:
                states[i + 1].add(p + ("l",))  # in place
                if p:  # hoisted before the previous unit (Preeti typed it first)
                    states[i + 1].add((*p[:-1], "l", p[-1]))
            continue
        for length in range(1, min(_MAX_UNIT, len(token) - i) + 1):
            piece = token[i : i + length]
            for key in INVERSE.get(piece, ()):
                states[i + length].update(p + (key,) for p in here)
    return {"".join(p) for p in sorted(states[len(token)])[: _CAP * 4]}


def trim_danda(token: str) -> str:
    """Sentence-final '।' is punctuation, not a '.' of a domain name."""
    return token.strip("।")


def recover(token: str, vocabulary: frozenset[str] | set[str]) -> str | None:
    """The English word/domain this Devanagari token spells in Preeti keys, or None."""
    token = trim_danda(token)
    if not token or not _DEVANAGARI.search(token):
        return None
    found = []
    for cand in candidates(token):
        word = cand.replace("।", ".")
        if "." in word:
            if _DOMAIN.fullmatch(word) and (word.startswith("www.") or word.endswith(_DOMAIN_END)):
                found.append(word)
        elif word in vocabulary:
            found.append(word)
    return min(found, key=lambda w: (len(w), w)) if found else None


def find_tokens(text: str, vocabulary: frozenset[str] | set[str]) -> list[tuple[str, str]]:
    """[(junk_token, recovered_word), ...] for one chunk's text, in order of appearance."""
    text = _DRIFTED_I.sub(r"\1" + _SHORT_I_SIGN + r"\2", text or "")
    out = []
    for m in _RUN.finditer(text):
        word = recover(m.group(), vocabulary)
        if word:
            out.append((m.group(), word))
    return out


def build_vocabulary(
    texts: Iterable[str | tuple[str, str]],
    min_count: int = 3,
    min_docs: int = 1,
    min_len: int = 3,
) -> set[str]:
    """Latin words (>= min_len letters, lower-cased) occurring >= `min_count` times in the corpus.

    Built from the corpus itself so no external word list is needed. `texts` holds plain strings,
    or (document_id, text) pairs when `min_docs` > 1 (the word must appear in that many distinct
    documents). Counting by occurrence alone lets one noisy document add a word; min_docs is the
    knob the audit uses to measure how much that matters.
    """
    counts: Counter[str] = Counter()
    docs: dict[str, set[str]] = {}
    for item in texts:
        doc, text = item if isinstance(item, tuple) else ("", item)
        found = [w.lower() for w in re.findall(f"[A-Za-z]{{{min_len},}}", text or "")]
        counts.update(found)
        if min_docs > 1:
            for w in found:
                docs.setdefault(w, set()).add(doc)
    # A vowel is required. Measured first run without it: the corpus holds raw-Preeti and OCR
    # junk that repeats (`gfd` is नाम typed in Preeti, `ldlt` is मिति), and such junk made 29% of
    # kept chunks "English". Real English words of 3+ letters in this corpus have a vowel
    # (acronyms like PAN/IRD/NPR are exempt only if they contain one: pan, ird, npr -> 'npr' lost).
    return {
        w
        for w, n in counts.items()
        if n >= min_count and _VOWEL.search(w) and len(docs.get(w, ())) >= (min_docs if min_docs > 1 else 0)
    }
