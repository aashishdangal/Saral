"""The Preeti -> Unicode Devanagari mapping table, and nothing else (logic is in legacy_text.py).

Preeti is a font, not an encoding: the PDF stores ordinary Latin letters ("g" = 0x67) and the
Preeti font DRAWS them as Devanagari. So the text we extract is Latin gibberish, and the only way
back is a lookup table "which glyph does this key draw".

ACCURACY RULE: a key is listed here only if we are confident what it draws. Keys we are not sure
of are deliberately ABSENT, so the converter leaves them visible and counts them as unmapped.
A visible hole can be found and fixed later; an invented letter would silently misquote a law.
Deliberately absent (verify against a real Preeti chart / more documents before adding):
    1 2 4 Q I B E C < > ~ `
`I` on its own is absent, but the pair "If" (= क्ष) is present: the document evidence
("lIfKt" = संक्षिप्त) shows `I` is a half-glyph that only makes sense together with `f`.
"""

from __future__ import annotations

# Private-use sentinels for the two keys whose position in the stream is WRONG for Unicode.
# The converter replaces them with the real text only after moving them (see legacy_text.py).
SHORT_I = ""  # Preeti `l`: the ि sign, typed BEFORE its consonant
REPH = ""  # Preeti `{`: the र् (reph), typed AFTER its syllable

# Multi-key sequences. Matched first, longest first, because "f]" is ो and not ा followed by े.
SEQUENCE_MAP: dict[str, str] = {
    "cf]": "ओ",
    "cf}": "औ",
    "cf": "आ",
    "f]": "ो",
    "f}": "ौ",
    "If": "क्ष",
    "km": "फ",  # evidence: "bkmf" = दफा, "kmf/fd" = फाराम (k+m is one ligature, not प + m)
    "O{": "ई",  # must beat plain `{` (reph), otherwise ई would become इ + a reph
}

CHAR_MAP: dict[str, str] = {
    # Consonants (full forms)
    "s": "क", "v": "ख", "u": "ग", "3": "घ",
    "r": "च", "5": "छ", "h": "ज",
    # UNVERIFIED HYPOTHESIS (step 008e): in the passport directive the output shows a spurious ा
    # after ण and ष ("प्रमाणापत्र", "विशेषा", "कारणावश" for कारणवश). That suggests `0f` is ण and
    # `if` is ष as PAIRS, exactly as `If` -> क्ष already works. Do NOT act on this yet: the public
    # Preeti charts conflict on where ष sits (variously `i`, `s`, `k`), so it must be checked
    # against the font's own glyphs first.
    "6": "ट", "7": "ठ", "8": "ड", "9": "ढ", "0": "ण",
    "t": "त", "y": "थ", "b": "द", "w": "ध", "g": "न",
    "k": "प", "m": "फ", "a": "ब", "e": "भ", "d": "म",
    "o": "य", "/": "र", "n": "ल", "j": "व",
    # (`i` -> ष: same unverified hypothesis as the comment above `0`; do not change without it.)
    "z": "श", "i": "ष", ";": "स", "x": "ह",
    "q": "त्र",
    # Half forms (consonant + halant) that can start a conjunct
    "S": "क्", "V": "ख्", "U": "ग्", "R": "च्", "H": "ज्", "T": "त्", "Y": "थ्",
    "W": "ध्", "G": "न्", "K": "प्", "A": "ब्", "D": "म्", "N": "ल्", "J": "व्",
    "Z": "श्", "X": "ह्", ":": "स्",
    # Independent vowels
    "c": "अ", "p": "उ", "O": "इ", "P": "ए",
    # Vowel signs and marks
    "f": "ा", "L": "ी", "'": "ु", '"': "ू", "[": "ृ", "]": "े", "}": "ै",
    "+": "ं", "F": "ँ", "M": "ः", "\\": "्", "|": "्र",
    "l": SHORT_I, "{": REPH,
    # Punctuation and digits (Preeti digits are the shifted number row)
    ".": "।", "=": ".", ",": ",", "?": "रु", "-": "(", "_": ")",
    ")": "०", "!": "१", "@": "२", "#": "३", "$": "४",
    "æ": "“", "Æ": "”",  # evidence: æ/fxbfgL ... @)&!Æ wraps the quoted title
    "%": "५", "^": "६", "&": "७", "*": "८", "(": "९",
}  # fmt: skip
