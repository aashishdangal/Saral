"""Detect text in the legacy Preeti font encoding and convert it to Unicode Devanagari.

Pure functions, plain dicts, no file access. The caller decides what to feed in and what to do
with the result.

Scope (step 008a): genuine Preeti only ("/fxbfgL lgb]{lzsf" = राहदानी निर्देशिका). NOT handled:
Devanagari-looking but wrong Unicode ("नपे ाल", step 008b) and scans with a junk Latin text layer
("ilqrf,ffirfirRrfr", step 009). The detector must stay silent on both.

Step 008e adds repair_transposed_signs(): a separate, conservative pre-pass on the Preeti SOURCE
for glyphs the PDF extraction emitted one position out of order (see the comment block above it).

Preeti is not a plain letter-for-letter substitution. Three things need real logic:
1. `l` draws the ि sign BEFORE its consonant; Unicode stores it AFTER the consonant cluster.
2. `{` draws a reph (र्) AFTER the syllable; Unicode stores it BEFORE the consonant cluster.
3. Some keys are sequences ("f]" is ो, one sign), so sequences are matched before single keys.

Real Preeti PDFs also carry real English (e-mails, URLs, phone numbers). Preeti reuses every ASCII
key, so converting those turns "www" into "धधध": confident-looking Nepali gibberish. Hence
conversion is decided at three levels: the document, then each LINE, then each TOKEN (see
preeti_to_unicode). Whatever is not converted is reported, never silently dropped.

KNOWN LIMITS of 008a (accepted, not bugs to hide):
* English WORDS on a line we do convert (e.g. "Tel" next to Preeti) ARE converted to gibberish and
  nothing flags them. A WHOLE English line is vetoed by the vowel-ratio test, but that test is
  heuristic: an English line whose words are vowel-poor ("DOP", "Rs") or glued to symbols can
  still pass it if it also contains `| ; [`. Fixing both properly needs a dictionary check (later).
  Blind spots of the vowel test, each defaulting to "not English" (the UNSAFE direction): it only
  reads tokens that are pure letters, optionally joined by - or ' and digit parts. So English glued
  to digits or other symbols ("Form7", "Rs.50", "5%") and lines of two-letter words ("To Do; Go On
  [ok]", every word under 3 letters) are NOT recognised as English.
* The same test can trip on genuine Preeti: common pure-letter Preeti words ("ljefu" विभाग, "ePsf"
  भएका, "dfly" माथि, "nflu", "egL", "ugL") reach the vowel ratio, so a line dense in them crosses
  50% and stays unconverted. That fails safe and shows up in `skipped_lines`. The edge trim also
  strips Preeti keys (; स, : स्, " ू, ! १, ? रु), which inflates the share for "ePsf;".
* An empty `skipped_lines` does not mean nothing was wrong. When the DOCUMENT gate vetoes,
  `skipped_lines` is empty and only `converted: False` says so: `converted: False` on text that
  contains Latin letters means "unconverted, needs review", not "verified clean".
* A genuine Preeti line can fail the per-line bar and stay unconverted (visible untouched Preeti
  is the right failure direction). The bar is UNTUNED: on the only real document we have, 1 line
  of 74 failed it. Together with the 8-character floor (_MIN_CHARS), ANY genuine Preeti line with
  fewer than 8 non-space characters is never converted. The bare list numerals "1 2 3 4" survive
  because of that floor, not by a deliberate rule, and the same "5" in the middle of a longer line
  DOES become छ. That inconsistency is a trade-off for 008b to resolve.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Iterable

from processing.extract_docs import has_devanagari, script_counts, strip_subset_prefix
from processing.preeti_map import CHAR_MAP, REPH, SEQUENCE_MAP, SHORT_I

# Keys that are rare in English prose but frequent in Preeti: ; ] [ { } | \ (the keys that draw
# स, े, ृ, reph, ै, ्र and the halant). Deliberately NOT @ # $ % & ( ) : those appear in e-mail
# addresses, prices and ordinary punctuation, which would make English text look like Preeti.
_SIGNATURE_CHARS = frozenset(";[]{}|\\")
_SHARE_WITH_FONT = 0.01  # a font literally named Preeti already makes Preeti likely
_SHARE_WITHOUT_FONT = 0.05  # text shape alone has to be convincing
_SHARE_PER_LINE = 0.01  # once the DOCUMENT is confidently Preeti, a line needs only a trace
_MIN_CHARS = 8  # shorter than this decides nothing ("Page 1")
_MIN_LATIN_SHARE = 0.9  # of Latin+Devanagari letters; real Preeti text is all Latin letters
# A few very common English words. Preeti gibberish almost never spells them; English prose
# that happens to contain "[1]" or "a;b" does, so they veto the text-shape signal.
_ENGLISH_STOPWORDS = frozenset(
    [
        "the",
        "and",
        "of",
        "to",
        "is",
        "are",
        "for",
        "with",
        "that",
        "this",
        "you",
        "your",
        "in",
        "on",
    ]
)
_MAX_STOPWORD_SHARE = 0.10
# English-looking-LINE veto (see _english_like_share): catches nav bars, footers and version
# strings that contain a "|" ";" or "[" but no stopword.
_MIN_VOWEL_RATIO = 0.25
_MAX_ENGLISH_LIKE_SHARE = 0.5  # a line at or above this share is English
_EDGE_PUNCTUATION = '.,:;()|!?"'
# On a Preeti line ASCII digits are usually Preeti keys (0 3 5 6 7 8 9 are letters), so such tokens
# are converted but reported: all-digit ones as "ambiguous", any digit-bearing one in bulk.
_DIGIT_TOKEN_RE = re.compile("[0-9]")
_ALL_DIGIT_TOKEN_RE = re.compile(r"[0-9.,/-]*[0-9][0-9.,/-]*")

# Tokens that are real Latin text and must never be converted. Preeti's own digits are the
# symbols ! @ # ..., so an ASCII-digit-dominant token is a real number, and "@" alone is NOT
# enough to call a token an e-mail (Preeti writes the year 2071 as "@)&!").
_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_DOMAIN_RE = re.compile(r"\w+\.(?:gov|com|org|net|np)\b", re.IGNORECASE)
_MAX_DIGIT_SHARE = 0.5
# ...but only from 3 ASCII digits up. In genuine Preeti, real numbers are typed on the shifted row,
# so ASCII digit characters are ordinary glyph keys: "5" is छ, one of the commonest Nepali words.
# One or two digits are far more likely Preeti than a number; what the rule protects (phones,
# dates, ID numbers: "01-4211290", "2077/04/26") carries 6+ digits.
_MIN_DIGITS = 3

# Devanagari consonants, and a consonant cluster (क, क्ष, प्त ...) joined by halants (्).
_C = "[क-हक़-य़]"
_CLUSTER = f"{_C}(?:्{_C})*"
_MATRAS = "[ा-ौृँं]"
# ि goes after the first cluster that follows it. The lookahead refuses a cluster that ends in a
# dangling halant (a half form with nothing after it), where we cannot know where ि belongs.
_SHORT_I_RE = re.compile(f"{SHORT_I}({_CLUSTER})(?!्)")
# reph goes before the cluster (plus its signs) that precedes it; leftmost match = whole cluster.
_REPH_RE = re.compile(f"((?:{_C}्)*{_C}{_MATRAS}*){REPH}")
# If the INPUT already holds our private-use sentinels they are escaped to these look-alikes
# while converting, so they can never be mistaken for a real ि / reph.
_ESCAPES = {REPH: "", SHORT_I: ""}


def detect_preeti(
    text: str, font_names: Iterable[str] | None = None, *, min_share: float | None = None
) -> dict:
    """Is this text Preeti? Returns {"is_preeti", "reasons", "signature_share", "english_like_share"}.

    Two signals, reported like suspect_encoding_reasons() does:
    `preeti_font`       - a font is named Preeti (a subset prefix like "EYMCQG+Preeti" is ignored).
    `preeti_text_shape` - the text is (almost) all Latin letters AND has enough Preeti-typical
        keys (see _SIGNATURE_CHARS) AND does not read like English (stopword veto, and the
        English-looking-line veto of _english_like_share).
    `is_preeti` follows the TEXT shape only. A font name alone is not enough: that PDF might hold
    real Unicode in a Preeti-named font, and converting real Devanagari would corrupt it. The font
    only lowers the share of signature keys the text must show (`min_share` overrides that bar;
    the converter uses it for per-line checks inside an already-confirmed Preeti document).
    Why 008b/009 strings stay silent: "नपे ाल" is Devanagari (no Latin letters); "ilqrf,ffirfirRrfr"
    has no signature keys at all.

    UNTUNED FLOOR: the thresholds were checked against ONE real document (the Passport Directives)
    plus synthetic fixtures; they are not tuned on a corpus. They fail SAFE: a low signature share,
    or a Unicode heading pulling the Latin share under 0.9, leaves text unconverted. Known blind
    spots: the `[a-z]+` tokeniser splits Preeti on `/ ; ]`, so fragments like `to`, `in`, `of` can
    veto real Preeti by accident; and English dense in `; [ ] { } |` with no words (stop share 0.0)
    can be a FALSE POSITIVE if it also evades the vowel-ratio veto. Blind spots of that veto, all
    defaulting to "not English" (the unsafe direction): vowel-poor words ("DOP", "Rs"), English
    glued to digits or symbols ("Form7", "Rs.50"), and lines of two-letter words ("To Do; Go On
    [ok]"). The opposite risk: common pure-letter Preeti words ("ljefu", "ePsf", "dfly", "nflu",
    "egL", "ugL") reach the vowel ratio, so a line dense in them can be vetoed (fails safe), and
    the edge trim strips Preeti keys (; : " ! ?), inflating the share for tokens like "ePsf;". A `False` `is_preeti` means
    "no evidence found", NOT "verified clean".
    """
    reasons: list[str] = []
    has_font = any(
        strip_subset_prefix(name).lower().startswith("preeti") for name in font_names or ()
    )
    if has_font:
        reasons.append("preeti_font")

    # A standalone "|" is English layout ("Home | About"), never Preeti (Preeti's | is glued to a
    # letter: "k|df0f"), so it counts neither as a signature key nor as text.
    compact = "".join(w for w in text.split() if w != "|")
    counts = script_counts(text)
    letters = counts["latin"] + counts["devanagari"]
    share = sum(ch in _SIGNATURE_CHARS for ch in compact) / len(compact) if compact else 0.0
    english_share = _english_like_share(text)
    words = re.findall(r"[a-z]+", text.lower())
    stop_share = sum(w in _ENGLISH_STOPWORDS for w in words) / len(words) if words else 0.0
    needed = (
        min_share
        if min_share is not None
        else (_SHARE_WITH_FONT if has_font else _SHARE_WITHOUT_FONT)
    )
    if (
        len(compact) >= _MIN_CHARS
        and letters
        and counts["latin"] / letters >= _MIN_LATIN_SHARE
        and share >= needed
        and stop_share <= _MAX_STOPWORD_SHARE
        and english_share < _MAX_ENGLISH_LIKE_SHARE
    ):
        reasons.append("preeti_text_shape")
    return {
        "is_preeti": "preeti_text_shape" in reasons,
        "reasons": reasons,
        "signature_share": round(share, 4),
        "english_like_share": round(english_share, 4),
    }


def _english_like_share(text: str) -> float:
    """Share of the letter-bearing tokens that look like English words.

    English-like (after trimming . , : ; ( ) | ! ? " at the edges; see _is_english_like) = ASCII
    letters, optionally joined by - or ' and digit parts, with at least one 3+ letter part of
    which a quarter or more of the letters are a e i o u. Preeti is poor in Latin vowels
    because its own vowel signs are typed as f l ] ' ..., and its words are mostly glued to
    symbols ("g]kfn", "k|df0f"). Measured on the one real document (untuned): the busiest line is
    25% English-like (pure-letter Preeti words such as "nflu" reach the vowel ratio), the
    threshold is 50%. English nav bars, footers and version strings score 50-100%.
    """
    tokens = [w for w in text.split() if re.search("[A-Za-z]", w)]
    if not tokens:
        return 0.0
    likely = 0
    for token in tokens:
        likely += _is_english_like(token.strip(_EDGE_PUNCTUATION))
    return likely / len(tokens)


def _is_english_like(word: str) -> bool:
    """Split on internal - and ' ("Form-7", "Non-Resident", "don't"): every part must be ASCII
    letters (or digits only), and at least one part must be a 3+ letter word with enough vowels.
    Safe for Preeti because its - (draws "(") and ' (draws ु) sit next to ] { or other non-vowel
    keys ("ug'{", "-klxnf]"), so one of its parts is empty or has symbols and fails."""
    parts = re.split("[-']", word)
    if not all(re.fullmatch("[A-Za-z]+|[0-9]+", part) for part in parts):
        return False
    return any(
        len(part) >= 3
        and part.isalpha()
        and sum(ch in "aeiouAEIOU" for ch in part) / len(part) >= _MIN_VOWEL_RATIO
        for part in parts
    )


def _is_protected_token(token: str) -> bool:
    """Real Latin text that Preeti conversion would mangle: e-mail, URL, domain, phone, date."""
    if _EMAIL_RE.search(token) or "://" in token or token.lower().startswith("www."):
        return True
    if _DOMAIN_RE.search(token):
        return True
    digits = sum("0" <= ch <= "9" for ch in token)
    return digits >= _MIN_DIGITS and digits / len(token) >= _MAX_DIGIT_SHARE


def _convert_token(token: str, unmapped: Counter) -> str:
    """Map one whitespace-free token and fix the ि / reph order. Counts every hole in `unmapped`."""
    out: list[str] = []
    i = 0
    while i < len(token):
        for size in (3, 2):  # sequences first, longest first
            chunk = token[i : i + size]
            if chunk in SEQUENCE_MAP:
                out.append(SEQUENCE_MAP[chunk])
                i += size
                break
        else:
            ch = token[i]
            i += 1
            if ch in _ESCAPES:  # a sentinel in the input: keep it, but not as a real sign
                out.append(_ESCAPES[ch])
                unmapped[ch] += 1
            elif ch in CHAR_MAP:
                out.append(CHAR_MAP[ch])
            else:
                out.append(ch)
                # Holes = what we did NOT map. Already-Devanagari text is not a hole.
                if not has_devanagari(ch):
                    unmapped[ch] += 1
    mapped = "".join(out)
    # Order matters: move ि first, so the reph search sees the finished syllable "निद े".
    mapped = _SHORT_I_RE.sub(lambda m: m.group(1) + "ि", mapped)
    mapped = _REPH_RE.sub(lambda m: "र्" + m.group(1), mapped)
    # A sign that found no consonant is still a bare sentinel here: count it, then make it visible.
    for sentinel, label in ((SHORT_I, "l(unplaced)"), (REPH, "{(unplaced)")):
        if sentinel in mapped:
            unmapped[label] += mapped.count(sentinel)
    mapped = mapped.replace(SHORT_I, "ि").replace(REPH, "र्")
    for original, escaped in _ESCAPES.items():
        mapped = mapped.replace(escaped, original)
    return mapped


# --------------------------------------------------------------------------------------------
# Step 008e: repair glyphs that the PDF's text extraction emitted in the wrong ORDER.
#
# This is separate from the conversion above on purpose: the mapping tables are correct ("g]kfn"
# -> नेपाल, "b]xfosf" -> देहायका, "lgb]{lzsf" -> निर्देशिका, all verified). What is wrong is
# the SOURCE: in the one real Preeti document, the extractor sometimes writes the `]` glyph (े)
# one position too far to the right, and that document contains BOTH spellings ("g]kfn" and the
# scrambled "gk] fn" side by side), so it is extraction noise, not a different spelling.
#
# This REFINES step 008b's finding rather than contradicting it. 008b measured that glyph ORDER
# explained only 1 of 7 cases in the wrong-Unicode PDFs; the rest were unrecoverable substitutions
# (the source information is simply gone). Here, in a genuine Preeti document, ordering explains
# every scrambled word we looked at. Different documents, different mechanism.
#
# THE SAFETY RULE. A transposition cannot be seen in the Preeti alone: "gk]" could really be नपे
# (a consonant plus े is perfectly legal Nepali). But the CONSEQUENCES are often provably illegal
# Devanagari: "नपे ाल" puts the vowel sign ा straight after the vowel sign े, which no Nepali
# word does. That illegality is the only trigger. A repair is applied only if
#   1. the converted window around a movable glyph contains an illegal sign (find_illegal_signs)
#      that is not just a sign doubled with itself (that is a stray glyph, not a transposition),
#   2. moving that ONE glyph one position left leaves the window well-formed (_is_well_formed:
#      no illegal sign, and no halant after a sign or at a token start) and adds no new unmapped
#      key. A move that merely trades one invalid result for another (across "|") is rejected,
#   3. no other candidate in an overlapping window also fixes it (two legal readings = a guess).
# Everything else is left exactly as it was and reported. FLOOR: a word whose scrambling happens to
# produce LEGAL Devanagari is invisible to this rule and stays wrong; so does damage that is not a
# one-position move (a doubled sign "sf]]", an extra letter, "k|dfl0ft" for प्रमाणित).
# --------------------------------------------------------------------------------------------

_MOVABLE_GLYPHS = "]{"  # the "floating" keys: े and the reph. Nothing else is ever moved.
_MASK = "\x00"  # stands in for protected tokens (e-mails, numbers) so a repair can never touch them
# Source characters to each side of the moved glyph that the check looks at (whole words are
# included anyway). The value 2 is CHOSEN, not measured: wide enough to see the next syllable
# ("fn" after "gk]"), narrow enough that a distant, unrelated defect does not block a repair.
_WINDOW_CONTEXT = 2


def _is_sign(ch: str) -> bool:
    """A dependent vowel sign (matra): ा U+093E .. ौ U+094C. Not the anusvara/chandrabindu."""
    return "ा" <= ch <= "ौ"


def _can_carry_sign(ch: str) -> bool:
    """Only a consonant (or a consonant's nukta) can have a vowel sign attached to it."""
    return bool(re.fullmatch(_C, ch)) or ch == "़"


def find_illegal_signs(text: str) -> list[int]:
    """Indexes of dependent vowel signs that Devanagari cannot place where they are.

    A sign is illegal if the character before it is not a consonant: another sign ("नपे ाल" has
    ा after े, and a space in between changes nothing because whitespace is not a consonant
    either), whitespace (a sign that starts a token), or nothing at all (start of the text).
    """
    return [
        k
        for k, ch in enumerate(text)
        if _is_sign(ch) and (k == 0 or not _can_carry_sign(text[k - 1]))
    ]


def _repeated_signs(text: str, illegal: list[int]) -> bool:
    """True if an illegal sign merely repeats the sign before it ("सरकारले े": े after े).

    A transposition makes a sign collide with a DIFFERENT sign (े meets the ा that should have
    followed the consonant). A sign doubled with itself is a stray or duplicated glyph, a
    different defect; moving the first copy elsewhere would produce legal but invented text
    ("सरकारेले"), so such windows are never repaired.
    """
    for k in illegal:
        before = text[:k].rstrip()
        if before and before[-1] == text[k]:
            return True
    return False


def _is_well_formed(text: str) -> bool:
    """The POST-condition of a repair: stricter than "no illegal sign".

    find_illegal_signs() deliberately stays narrow because it also feeds the
    `illegal_signs_remaining` counts. A repair, though, must not trade one invalid result for
    another, and moving "]" across "|" (the rakar, ्र) passes the narrow test while producing
    "े" followed by a halant ("k|]f;" -> "k]|f;"). So after a move we additionally require that
    a halant (्) follows a consonant: that rules out sign + halant, a halant that starts a token,
    and a doubled halant. Signs that start a token are already covered by find_illegal_signs().
    """
    if find_illegal_signs(text):
        return False
    return all(ch != "्" or (k > 0 and _can_carry_sign(text[k - 1])) for k, ch in enumerate(text))


def _convert_plain(text: str) -> tuple[str, Counter]:
    """Convert every whitespace-separated word, ungated. Only for CHECKING a repair candidate:
    the real gates (document, line, token) have already decided that this line is Preeti."""
    unmapped: Counter = Counter()
    converted = re.sub(r"\S+", lambda m: _convert_token(m.group(), unmapped), text)
    return converted, unmapped


def _window(line: str, i: int) -> tuple[int, int]:
    """The whole words that touch the source characters around index i."""
    lo = max(0, i - _WINDOW_CONTEXT)
    hi = min(len(line), i + _WINDOW_CONTEXT + 1)
    while lo > 0 and not line[lo - 1].isspace():
        lo -= 1
    while hi < len(line) and not line[hi].isspace():
        hi += 1
    return lo, hi


def _edits(line: str, i: int) -> list[tuple[int, int, str]]:
    """Ways to move line[i] one position left, plainest first, as (start, end, replacement):
    "replace line[start:end] by `replacement`". Edits are small and local on purpose, so that
    several of them can be applied to one line without disturbing each other's positions.

    The last way also deletes the single space right behind the moved pair: "gk] fn" -> "g]k fn"
    still leaves ा starting a token, so the extractor's stray space has to go too ("g]kfn").
    The caller only tries it when the plain move did not already fix the window.
    """
    if i == 0:
        return []
    left = line[i - 1]
    if left == line[i] or (left.isspace() and left != " ") or left == _MASK:
        return []
    if left == " ":
        # "ul/g ] 5": the sign hops over the space that was in front of it. Where a space already
        # follows (or the line ends) the hop would leave two (or a trailing one): keep just one.
        if line[i + 1 : i + 2] in ("", " "):
            return [(i - 1, i + 1, line[i])]
        return [(i - 1, i + 1, line[i] + " ")]
    edits = [(i - 1, i + 1, line[i] + left)]
    if line[i + 1 : i + 2] == " " and line[i + 2 : i + 3].strip():
        edits.append((i - 1, i + 2, line[i] + left))
    return edits


def _repair_line(line: str, protected: frozenset[str] = frozenset()) -> tuple[str, list, list]:
    """Repair one line of Preeti source. Returns (new line, repairs, ambiguous)."""
    if _MASK in line:
        return line, [], []  # cannot mask safely; leave the line alone
    masked_tokens: list[str] = []

    def mask(match: re.Match) -> str:
        if match.group() in protected:
            masked_tokens.append(match.group())
            return _MASK * len(match.group())
        return match.group()

    work = re.sub(r"\S+", mask, line)

    # A fix is (window start, window end, edit start, edit end, replacement, window after, result).
    fixes: list[tuple[int, int, int, int, str, str, str]] = []
    for i, glyph in enumerate(work):
        if glyph not in _MOVABLE_GLYPHS:
            continue
        lo, hi = _window(work, i)
        before_text, before_unmapped = _convert_plain(work[lo:hi])
        illegal = find_illegal_signs(before_text)
        if not illegal or _repeated_signs(before_text, illegal):
            continue  # nothing provably wrong, or a doubled glyph: leave the word alone
        for start, end, replacement in _edits(work, i):
            window_after = work[lo:start] + replacement + work[end:hi]
            after_text, after_unmapped = _convert_plain(window_after)
            if _is_well_formed(after_text) and not (after_unmapped - before_unmapped):
                fixes.append((lo, hi, start, end, replacement, window_after, after_text))
                break

    def cures(fix: tuple, other: tuple) -> bool:
        """Does `fix` alone also make `other`'s window legal? Then both repair the SAME damage."""
        o_lo, o_hi = other[0], other[1]
        if not (o_lo <= fix[2] and fix[3] <= o_hi):
            return False  # the edit is not inside that window, so it cannot have cured it
        window = work[o_lo : fix[2]] + fix[4] + work[fix[3] : o_hi]
        return _is_well_formed(_convert_plain(window)[0])

    chosen, ambiguous = [], []
    for n, fix in enumerate(fixes):
        # Neighbouring defects have overlapping windows without competing. Two moves compete only
        # when EACH alone cures the other's window (one illegality, two legal readings), or when
        # their edits would touch the same characters.
        rival = any(
            m != n
            and (
                (cures(fix, other) and cures(other, fix))
                or (fix[2] < other[3] and other[2] < fix[3])
            )
            for m, other in enumerate(fixes)
        )
        if rival:  # a guess, not a fix
            entry = {"source": work[fix[0] : fix[1]]}
            if entry not in ambiguous:  # both rivals describe the same window
                ambiguous.append(entry)
        else:
            chosen.append(fix)

    repairs = []
    original = work
    # Apply right to left so the edits still to come keep their positions.
    for lo, hi, start, end, replacement, window_after, after_text in sorted(
        chosen, key=lambda f: f[2], reverse=True
    ):
        repairs.append(
            {
                "source_before": original[lo:hi],
                "source_after": window_after,
                "result": after_text,
                "removed_space": len(replacement) < end - start,
            }
        )
        work = work[:start] + replacement + work[end:]
    repairs.reverse()  # report in reading order

    # Put the protected tokens back, in order (edits never touch them).
    pieces = iter(masked_tokens)
    return re.sub(f"{_MASK}+", lambda _m: next(pieces), work), repairs, ambiguous


def repair_transposed_signs(text: str, protected_tokens: Iterable[str] = ()) -> dict:
    """Repair transposed Preeti glyphs in `text` (Preeti SOURCE, not Unicode), conservatively.

    Returns {"text", "repairs", "ambiguous"}. `repairs` lists every applied change as
    {"line", "source_before", "source_after", "result", "removed_space"}; `ambiguous` lists windows
    where two different moves would both give legal text, so NOTHING was changed there. Anything
    not listed was left byte for byte as it was, including every merely suspicious-looking word.
    Already-correct input is returned unchanged (no illegal sign, so no trigger).
    `protected_tokens` are whitespace-free words (e-mails, phone numbers) that are never touched.
    """
    protected = frozenset(protected_tokens)
    lines, repairs, ambiguous = [], [], []
    for index, line in enumerate(text.split("\n")):
        new, line_repairs, line_ambiguous = _repair_line(line, protected)
        lines.append(new)
        repairs += [{"line": index, **r} for r in line_repairs]
        ambiguous += [{"line": index, **a} for a in line_ambiguous]
    return {"text": "\n".join(lines), "repairs": repairs, "ambiguous": ambiguous}


def preeti_to_unicode(
    text: str,
    *,
    font_names: Iterable[str] | None = None,
    assume_preeti: bool = False,
    repair_transpositions: bool = False,
) -> dict:
    """Convert Preeti text to NFC Unicode.

    Returns {"text", "converted", "forced", "unmapped", "skipped_lines", "skipped_tokens",
    "ambiguous_digit_tokens", "digit_bearing_tokens", "repairs", "ambiguous_repairs",
    "illegal_signs_remaining"}. Output is NFC-normalised as a whole, so unconverted text is
    "identical up to NFC", not strictly byte-identical.

    `repair_transpositions=True` (step 008e, off by default so existing callers see no change) first
    runs repair_transposed_signs() on each line that passed the gates, then converts the repaired
    source. `repairs` / `ambiguous_repairs` are what it did and declined to do (each with the
    "line" index); `illegal_signs_remaining` counts the provably illegal vowel signs still in the
    converted lines, i.e. the damage that no safe one-glyph move could fix. It is computed (and
    meaningful) with or without the repair, so the unrepaired damage is always visible.

    Three gates, each failing SAFE (leave the text unconverted and report it):
    1. DOCUMENT: if detect_preeti() on the whole text says no, nothing is converted
       (`converted` False). Without this "Hello world." would become Devanagari, because Preeti
       reuses every ASCII key.
    2. LINE: inside a confirmed document, a line is converted only if it carries Preeti evidence
       itself (detect_preeti with the lower per-line bar). Otherwise it is listed in
       `skipped_lines` as {"line": index, "text": ...}. A short genuine Preeti line can fail this
       bar; it stays unconverted rather than guessed at. Lines with no non-Devanagari character
       are not "skipped", they are already fine.
    3. TOKEN: e-mails, URLs, domains and digit-dominant tokens (phone numbers, dates) are never
       converted, even on a converted line; they are listed in `skipped_tokens` (only tokens of
       CONVERTED lines; a token on a skipped line is covered by that line's entry). Digit-dominant
       means 3+ ASCII digits and at least half the token (see _MIN_DIGITS). Over-skipping is
       accepted: leaving a token alone is the safe direction.
    The remaining English words on a converted line (e.g. "Tel") ARE still converted to gibberish
    and nothing flags them; whole English lines are caught by the line gate (stopwords and the
    vowel-ratio veto), which is a heuristic (see the module's KNOWN LIMITS).

    `ambiguous_digit_tokens`: CONVERTED tokens made ENTIRELY of ASCII digits plus . , / - ("08",
    "5", "/2"). These are the tokens where a human cannot tell a number from a Preeti glyph
    (5 is छ) without looking, and the list is short enough to actually check.
    `digit_bearing_tokens`: every CONVERTED token with at least one ASCII digit ("Rs.50", "5%",
    "(08)", "A4", but also "k|df0fkq" प्रमाणपत्र). Mostly ordinary Preeti words that use a digit
    key, so it is a bulk signal only, NOT a review list; it exists so the mixed letter-digit class
    is visible somewhere rather than nowhere. Tokens skipped as numbers are in `skipped_tokens`.

    WHY `unmapped` EXISTS: we never guess. A key whose Devanagari we are not sure of is left as the
    original character and counted here ({"Q": 3}). A visible hole can be found and fixed later;
    invented Devanagari would silently misquote a Nepali law to a citizen. A ि or reph that has
    no consonant to attach to is also left in place and counted as "l(unplaced)" / "{(unplaced)".

    `assume_preeti=True` skips gates 1 (document) and 2 (line) (token protection still applies) and sets
    `forced` True. Use it ONLY when the caller already has per-font evidence that this exact string
    is Preeti. It is NOT idempotent: converting the converter's own output again corrupts it
    ("(१)" becomes "९१०"), and on English it silently produces gibberish with an empty `unmapped`.
    Never apply it to output of this function. Without it, the default mode is safe to repeat
    (the Devanagari output is no longer detected as Preeti).
    """
    result = {
        "text": text,
        "converted": False,
        "forced": assume_preeti,
        "unmapped": {},
        "skipped_lines": [],
        "skipped_tokens": [],
        "ambiguous_digit_tokens": [],
        "digit_bearing_tokens": [],
        "repairs": [],
        "ambiguous_repairs": [],
        "illegal_signs_remaining": 0,
    }
    if not assume_preeti and not detect_preeti(text, font_names)["is_preeti"]:
        return result

    unmapped: Counter = Counter()
    skipped_tokens: list[str] = []
    ambiguous: list[str] = []
    digit_bearing: list[str] = []
    skipped_lines: list[dict] = []
    out_lines: list[str] = []
    repairs: list[dict] = []
    ambiguous_repairs: list[dict] = []
    illegal_signs = 0
    for index, line in enumerate(text.split("\n")):
        # Split keeping the whitespace, so the line's spacing survives byte for byte.
        parts = re.split(r"(\s+)", line)
        words = [p for p in parts[::2] if p]
        protected = {w for w in words if _is_protected_token(w)}
        kept = " ".join(w for w in words if w not in protected)
        if (
            not assume_preeti
            and kept
            and not detect_preeti(kept, min_share=_SHARE_PER_LINE)["is_preeti"]
        ):
            out_lines.append(line)
            if any(not c.isspace() and not has_devanagari(c) for c in line):
                skipped_lines.append({"line": index, "text": line})
            continue
        if repair_transpositions:
            # After the gates (a skipped line stays untouched) and before conversion. Protected
            # tokens are passed in so an e-mail or phone number can never be edited.
            line, line_repairs, line_ambiguous = _repair_line(line, frozenset(protected))
            repairs += [{"line": index, **r} for r in line_repairs]
            ambiguous_repairs += [{"line": index, **a} for a in line_ambiguous]
            parts = re.split(r"(\s+)", line)
        converted = []
        for part in parts:
            if not part or part.isspace():
                converted.append(part)
            elif part in protected:
                converted.append(part)
                skipped_tokens.append(part)
            else:
                if _DIGIT_TOKEN_RE.search(part):
                    digit_bearing.append(part)
                    if _ALL_DIGIT_TOKEN_RE.fullmatch(part):
                        ambiguous.append(part)
                converted.append(_convert_token(part, unmapped))
        out_lines.append("".join(converted))
        illegal_signs += len(find_illegal_signs(out_lines[-1]))

    result.update(
        text=unicodedata.normalize("NFC", "\n".join(out_lines)),
        converted=True,
        unmapped=dict(unmapped),
        skipped_lines=skipped_lines,
        skipped_tokens=skipped_tokens,
        ambiguous_digit_tokens=ambiguous,
        digit_bearing_tokens=digit_bearing,
        repairs=repairs,
        ambiguous_repairs=ambiguous_repairs,
        illegal_signs_remaining=illegal_signs,
    )
    return result
