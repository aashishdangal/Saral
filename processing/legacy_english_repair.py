"""Step 017m-2b: apply the REVIEWED table of English-typed-in-a-Preeti-font repairs.

017m-1 (legacy_english.py) only DETECTS "एभचकयलब" (= Personal). It cannot repair automatically,
because at short lengths ordinary Nepali (बचत "savings") decodes to an English word. So the
developer reviewed every junk token and approved `legacy_english_reviewed.toml` (2026-10-30). This
module applies exactly that table and nothing else:

  * only to documents whose source URL is listed in the table's `urls`;
  * only to WHOLE tokens: the junk must not touch another Devanagari letter (a junk string inside
    a longer Nepali word is left alone). Real digits do not count as token characters, because the
    source writes "(एब्ल्०" with the closing bracket glued on;
  * the short-i drift: the source holds "एभचकयलब ितथा" (the ि was typed before its consonant and
    landed on the NEXT word). The detector undoes this globally before looking; here it is undone
    only where a table entry actually matches, so unrelated text is never rewritten. The result is
    "Personal तथा": the stray ि is removed and the original spacing is kept;
  * `only_after`: an entry applies only when the previous repaired token is that entry's junk
    ("इल" -> "On" only right after "ीयन" -> "Log");
  * english = "" deletes the token and the doubled space it leaves behind;
  * `repair_brackets`: Preeti draws "(" as ९ and ")" as ०. They become brackets only when they
    directly wrap a span made ONLY of repaired tokens, so ९५० and "समूह १०" are never touched.
    In the real text the opening bracket is often already a correct "(", so "(" is accepted as
    the opener too; the closing ० is then converted. Whitespace inside the brackets is dropped.
    Extended rule: a ९ before a repaired token with no ० after it also becomes "(" when a real
    ")" closes it later in the same sentence (before "।", "?" or a newline) with no "(" between.
    Digit guards: a ९ right after a digit, or a ० right before a digit, is part of a number.

It is idempotent: a repaired text contains no junk token, so a second run finds nothing.
Raw data is never touched; this runs on the text step 012 is about to chunk.
"""

from __future__ import annotations

import hashlib
import re
import tomllib
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

TABLE_PATH = Path(__file__).with_name("legacy_english_reviewed.toml")

_SHORT_I = "ि"
_EVIDENCE = {"table", "context"}
_TOP_KEYS = {"reviewed", "urls", "repair_brackets", "repair"}
_ENTRY_KEYS = {"junk", "english", "evidence", "note", "only_after"}
# What counts as part of a token: Devanagari letters, signs, danda and joiners, plus the stray
# Latin `m` the page's converter left behind (same set as legacy_english._RUN) but NOT the
# Devanagari digits U+0966-U+096F, so "एब्ल्०" still has a boundary after the junk.
_TOKEN_CHARS = "ऀ-॥॰-ॿ‌‍m"
_NOT_BEFORE = f"(?<![{_TOKEN_CHARS}])"
# After a token: not a token char; a sentence-final danda directly after is allowed.
_NOT_AFTER = f"(?=।?(?![{_TOKEN_CHARS}]))"
_OPENERS = ("९", "(")
_CLOSER = "०"
_DIGITS = "०१२३४५६७८९0123456789"  # Devanagari + ASCII
_DIGITS_OR_EMPTY = frozenset(_DIGITS)  # single chars; "" is handled by the slicing below
# Where a sentence ends for the "bracket closed later" rule.
_SENTENCE_END = "।?\n"
# Safety cap for the repair-until-stable loop (see repair_text).
MAX_PASSES = 5


class RepairLoopError(RuntimeError):
    """The repair loop still changed the text after MAX_PASSES passes. Something is wrong."""


class RepairTableError(ValueError):
    """The reviewed table is malformed. Nothing is repaired from a table we cannot trust."""


@dataclass(frozen=True)
class Entry:
    junk: str
    english: str
    evidence: str
    note: str | None = None
    only_after: str | None = None


@dataclass(frozen=True)
class RepairTable:
    reviewed: str
    urls: frozenset[str]
    repair_brackets: bool
    entries: tuple[Entry, ...]
    sha256: str = ""


@dataclass
class RepairStats:
    """What a run changed, for provenance. `by_entry` counts every table entry (0 if unused)."""

    by_entry: dict[str, int] = field(default_factory=dict)
    brackets: int = 0
    by_url: dict[str, int] = field(default_factory=dict)

    @property
    def replacements(self) -> int:
        return sum(self.by_entry.values())

    def add(self, other: RepairStats) -> None:
        for junk, n in other.by_entry.items():
            self.by_entry[junk] = self.by_entry.get(junk, 0) + n
        self.brackets += other.brackets
        for url, n in other.by_url.items():
            self.by_url[url] = self.by_url.get(url, 0) + n


# --- loading + strict validation ---------------------------------------------------------------
def _fail(message: str) -> None:
    raise RepairTableError(message)


def load_table(path: Path = TABLE_PATH) -> RepairTable:
    raw = Path(path).read_bytes()
    try:
        data = tomllib.loads(raw.decode("utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise RepairTableError(f"{path}: not valid UTF-8 TOML ({exc})") from exc
    return parse_table(data, hashlib.sha256(raw).hexdigest())


def parse_table(data: dict, sha256: str = "") -> RepairTable:
    unknown = set(data) - _TOP_KEYS
    if unknown:
        _fail(f"unknown top-level key(s): {sorted(unknown)}")
    reviewed = data.get("reviewed")
    try:
        date.fromisoformat(reviewed)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        _fail(f"`reviewed` must be an ISO date string, got {reviewed!r}")
    brackets = data.get("repair_brackets", False)
    if not isinstance(brackets, bool):
        _fail("`repair_brackets` must be true or false")
    urls = data.get("urls")
    if not isinstance(urls, list) or not urls:
        _fail("`urls` must be a non-empty list")
    for url in urls:
        if not isinstance(url, str) or not re.fullmatch(r"https?://[^\s/]+\S*", url):
            _fail(f"bad url in `urls`: {url!r}")
    if len(set(urls)) != len(urls):
        _fail("duplicate url in `urls`")

    entries: list[Entry] = []
    seen: set[str] = set()
    for i, raw in enumerate(data.get("repair") or [], start=1):
        where = f"[[repair]] #{i}"
        if not isinstance(raw, dict):
            _fail(f"{where}: not a table")
        extra = set(raw) - _ENTRY_KEYS
        if extra:
            _fail(f"{where}: unknown key(s) {sorted(extra)}")
        junk, english = raw.get("junk"), raw.get("english")
        if not isinstance(junk, str) or not junk.strip():
            _fail(f"{where}: `junk` must be a non-empty string")
        if re.search(r"\s", junk):
            _fail(f"{where}: `junk` {junk!r} contains whitespace; entries are single tokens")
        if not isinstance(english, str):
            _fail(f"{where} ({junk}): `english` must be a string ('' deletes the token)")
        if junk in seen:
            _fail(f"{where}: duplicate junk {junk!r}")
        seen.add(junk)
        if raw.get("evidence") not in _EVIDENCE:
            _fail(f"{where} ({junk}): `evidence` must be one of {sorted(_EVIDENCE)}")
        note, after = raw.get("note"), raw.get("only_after")
        if note is not None and not isinstance(note, str):
            _fail(f"{where} ({junk}): `note` must be a string")
        if after is not None and (not isinstance(after, str) or not after):
            _fail(f"{where} ({junk}): `only_after` must be a non-empty string")
        entries.append(Entry(junk, english, raw["evidence"], note, after))
    if not entries:
        _fail("no [[repair]] entries")
    for e in entries:
        if e.only_after is not None and e.only_after not in seen:
            _fail(f"{e.junk!r}: `only_after` {e.only_after!r} is not a junk in the table")
    return RepairTable(reviewed, frozenset(urls), brackets, tuple(entries), sha256)


# --- matching ----------------------------------------------------------------------------------
def _build_regex(table: RepairTable) -> tuple[re.Pattern[str], dict[str, Entry]]:
    """One alternation over all entries, LONGEST junk first.

    Longest first matters: "भ(एब्ल्" (e-PAN) must win over the shorter "एब्ल्" (PAN) that sits
    inside it. Group names are g0, g1, ... because junk strings are not valid group names.
    """
    ordered = sorted(table.entries, key=lambda e: (-len(e.junk), e.junk))
    parts, by_group = [], {}
    for i, e in enumerate(ordered):
        name = f"g{i}"
        by_group[name] = e
        body = re.escape(e.junk)
        alt = f"{body}{_NOT_AFTER}"
        if e.junk.endswith(_SHORT_I):
            # Drifted form: the ि sits at the front of the NEXT word. No boundary after it, the
            # next word's own letters follow directly. `w{i}` captures the spacing to keep.
            stem = re.escape(e.junk[:-1])
            alt = f"{alt}|{stem}(?P<w{i}>\\s+){_SHORT_I}"
        parts.append(f"(?P<{name}>{alt})")
    return re.compile(_NOT_BEFORE + "(?:" + "|".join(parts) + ")"), by_group


_DELETED = ""  # private-use marker for a deleted token; removed in the final tidy-up
_CLOSE_SPACE = re.compile(r"(?:(?<=\s)|^)" + _DELETED + r"[ \t]+", re.MULTILINE)


def repair_text(text: str, table: RepairTable) -> tuple[str, RepairStats]:
    """Repair one document's text. The caller has already checked the URL is in scope.

    Repeats until nothing changes. Why: a drifted ि lands directly in front of the next word
    ("एभचकयलब िएब्ल्" = Personal + PAN). In that text the second junk is glued to the ि, so it has
    no token boundary until the first repair has removed the ि; the second pass picks it up. The
    same loop is what makes the function idempotent.
    """
    total = RepairStats(by_entry={e.junk: 0 for e in table.entries})
    for _ in range(MAX_PASSES):  # each pass strictly removes junk; far more than any chain seen
        new, stats = _repair_once(text, table)
        total.add(stats)
        if new == text:
            return text, total
        text = new
    # Still changing after the cap: fail loudly rather than return half-repaired text silently.
    raise RepairLoopError(f"repair still changing the text after {MAX_PASSES} passes")


def _repair_once(text: str, table: RepairTable) -> tuple[str, RepairStats]:
    stats = RepairStats(by_entry={e.junk: 0 for e in table.entries})
    if _DELETED in text:
        raise RepairTableError("text contains the private-use deletion marker U+E000")
    regex, by_group = _build_regex(table)
    ordinal = {name: int(name[1:]) for name in by_group}

    pieces: list[tuple[str, bool]] = []  # (text, is_repaired)
    pos = 0
    last_junk, last_end = None, 0  # the previous repaired match, for `only_after`
    for m in regex.finditer(text):
        name = next(n for n in by_group if m.group(n) is not None)
        entry = by_group[name]
        if entry.only_after is not None and not (
            last_junk == entry.only_after and not text[last_end : m.start()].strip()
        ):
            continue  # a bare "इल" elsewhere is not repaired
        spacing = m.groupdict().get(f"w{ordinal[name]}") or ""
        replacement = entry.english if entry.english else _DELETED
        pieces.append((text[pos : m.start()], False))
        pieces.append((replacement + spacing, True))
        pos, last_junk, last_end = m.end(), entry.junk, m.end()
        stats.by_entry[entry.junk] += 1
    pieces.append((text[pos:], False))
    if table.repair_brackets:
        stats.brackets = _fix_brackets(pieces)
    out = "".join(p for p, _ in pieces)
    out = _CLOSE_SPACE.sub("", out).replace(_DELETED, "")
    return out, stats


def _fix_brackets(pieces: list[tuple[str, bool]]) -> int:
    """९ / ० (or an existing "(") around a span of ONLY repaired tokens become ( and ). In place.

    A span is a run of repaired pieces separated by whitespace-only gaps. The text before the
    span must end with the opener (optionally followed by whitespace) and the text after must
    start with ० (optionally preceded by whitespace). Anything else is left exactly as it was.
    """
    fixed = 0
    i = 0
    while i < len(pieces):
        if not pieces[i][1]:
            i += 1
            continue
        j = i  # extend the span over repaired pieces joined by whitespace-only gaps
        while j + 2 < len(pieces) and pieces[j + 2][1] and not pieces[j + 1][0].strip():
            j += 2
        before, after = pieces[i - 1][0] if i else "", pieces[j + 1][0]
        open_part, close_part = before.rstrip(), after.lstrip()
        # Digit guards: a ९ right after a digit is part of a number ("९५९"), and a ० right before
        # a digit is too ("०५"). Neither is a bracket. A real "(" is never a digit, so no guard.
        opener_ok = open_part.endswith("(") or (
            open_part.endswith("९") and open_part[-2:-1] not in _DIGITS_OR_EMPTY
        )
        closer_ok = close_part.startswith(_CLOSER) and close_part[1:2] not in _DIGITS_OR_EMPTY
        if opener_ok and closer_ok:
            pieces[i - 1] = (open_part[:-1] + "(", False)
            pieces[j + 1] = (")" + close_part[1:], False)
            # Whitespace inside the brackets is dropped so the result reads "(PAN)". A trailing
            # space on the last repaired piece can only come from drift spacing.
            pieces[j] = (pieces[j][0].rstrip(), True)
            fixed += 1
        elif (
            open_part.endswith("९")
            and open_part[-2:-1] not in _DIGITS_OR_EMPTY
            and _closed_later(pieces, j + 1)
        ):
            # Extended rule: no ० follows, but a real ")" closes this bracket in the same sentence
            # ("९एब्ल् पाउनका ... फाराम)"). Only the opener needs fixing.
            pieces[i - 1] = (open_part[:-1] + "(", False)
            pieces[j] = (pieces[j][0].rstrip(), True)
            fixed += 1
        i = j + 2 if j + 1 < len(pieces) else j + 1
    return fixed


def _closed_later(pieces: list[tuple[str, bool]], start: int) -> bool:
    """True if, from pieces[start] on, a ")" comes before any "(" or sentence end ("।", "?", newline)."""
    for text, _ in pieces[start:]:
        for ch in text:
            if ch == ")":
                return True
            if ch == "(" or ch in _SENTENCE_END:
                return False
    return False


def repair_documents(
    texts: dict[str, str], urls: dict[str, str], table: RepairTable
) -> tuple[dict[str, str], RepairStats]:
    """Repair every document whose URL is in the table's scope; return (new texts, stats).

    `texts` and `urls` are keyed by content hash. Documents outside scope are returned as the
    very same strings, so they are byte-identical by construction.
    """
    total = RepairStats(by_entry={e.junk: 0 for e in table.entries})
    out = dict(texts)
    for sha, text in texts.items():
        url = urls.get(sha)
        if url not in table.urls:
            continue
        new, stats = repair_text(text, table)
        out[sha] = new
        total.add(stats)
        total.by_url[url] = total.by_url.get(url, 0) + stats.replacements
    return out, total


def provenance(table: RepairTable, stats: RepairStats) -> dict:
    """What chunks/index.json records: which table was applied and how often each entry fired."""
    return {
        "table": TABLE_PATH.name,
        "table_sha256": table.sha256,
        "reviewed": table.reviewed,
        "urls": sorted(table.urls),
        "replacements_total": stats.replacements,
        "replacements_by_url": dict(sorted(stats.by_url.items())),
        "replacements_by_entry": dict(sorted(stats.by_entry.items())),
        "brackets_repaired": stats.brackets,
    }
