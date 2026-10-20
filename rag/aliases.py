"""Cross-script alias table and query expansion (step 015c-1).

The problem: keyword search is an exact-token match over a mostly Devanagari corpus, so the
Romanized query "nagarikta pramanpatra" matches nothing even though "नागरिकता प्रमाणपत्र" matches
hundreds of chunks. The vector side already copes with this; the keyword side does not.

The chosen fix (CLAUDE.md, 2026-10-10: no transliterator or translator subsystem) is a small
hand-curated table, rag/aliases.toml, mapping each service concept to its spellings in three
scripts. expand_query() turns one user query into a few variants so the keyword leg has
something to match. NOTHING calls it yet; wiring it into search is step 015c-2.

Matching is done on the output of extract_terms(), i.e. the same normalisation (NFC, joiners,
digits, casefold, stop words) documents and queries already go through. 015a's lesson was one
shared normalisation, so there is deliberately no second tokenizer here: alias spellings are
indexed with extract_terms(), and query words are split with the same word-character rule.
Variants keep the whole sentence (only matched aliases change), because the vector leg embeds
the variant text as given.
"""

from __future__ import annotations

import re
import tomllib
from functools import lru_cache
from pathlib import Path

from rag.normalise import extract_terms, is_word_char, normalise_for_search

DEFAULT_ALIASES_PATH = Path(__file__).resolve().parent / "aliases.toml"

_DEVANAGARI = re.compile("[ऀ-ॿ]")
_ALLOWED_KEYS = {"ne", "en", "rn"}


def _check_no_nul(value: str, where: str) -> None:
    # 008b's rule: a NUL proves a character was lost upstream, so fail loudly.
    if "\x00" in value:
        raise ValueError(f"NUL character in {where}")


def _split_runs(text: str) -> list[tuple[bool, str]]:
    """Alternate (False, separator) / (True, word) runs; joining the texts gives `text` back.
    Word characters are classified by the same rule extract_terms uses."""
    runs: list[tuple[bool, str]] = []
    for ch in text:
        is_word = is_word_char(ch)
        if runs and runs[-1][0] == is_word:
            runs[-1] = (is_word, runs[-1][1] + ch)
        else:
            runs.append((is_word, ch))
    return runs


class Concept:
    """One service concept and its spellings. Canonicals are the first ne / first en entry."""

    def __init__(self, name: str, ne: list[str], en: list[str], rn: list[str]):
        self.name = name
        self.ne, self.en, self.rn = tuple(ne), tuple(en), tuple(rn)

    @property
    def ne_canonical(self) -> str:
        return normalise_for_search(self.ne[0]).strip()

    @property
    def en_canonical(self) -> str | None:
        # A concept may have no English spelling (ne + rn only); callers then keep the term.
        return normalise_for_search(self.en[0]).strip() if self.en else None


class AliasTable:
    """Validated alias table. Build with load_aliases() or AliasTable.from_dict()."""

    def __init__(self, concepts: dict[str, Concept], index: dict[tuple[str, ...], str]):
        self._concepts = concepts
        # spelling (as a tuple of extract_terms tokens) -> concept name
        self._index = index
        self._max_len = max((len(k) for k in index), default=1)

    @classmethod
    def from_dict(cls, data: dict) -> AliasTable:
        """Validate a parsed table (the "concepts" mapping) and index every spelling.

        Raises TypeError if a concept is not a table; every other validation failure (no
        concepts at all, unknown key, bad list, empty ne, no en/rn, NUL, duplicate or
        stop-word-only spelling) raises ValueError. A malformed TOML file raises
        tomllib.TOMLDecodeError, itself a ValueError subclass."""
        if not data:
            # An empty table is far more likely a misspelled section than an intent.
            raise ValueError("alias table has no concepts")
        concepts: dict[str, Concept] = {}
        index: dict[tuple[str, ...], str] = {}
        owner_text: dict[tuple[str, ...], str] = {}  # for the error message only
        # sorted(): the result must not depend on the order the file or dict lists concepts.
        for name in sorted(data):
            _check_no_nul(name, f"concept name {name!r}")
            body = data[name]
            if not isinstance(body, dict):
                raise TypeError(f"concept {name!r} must be a table")
            unknown = set(body) - _ALLOWED_KEYS
            if unknown:
                raise ValueError(f"concept {name!r} has unknown keys {sorted(unknown)}")
            lists: dict[str, list[str]] = {}
            for key in sorted(_ALLOWED_KEYS):
                spellings = body.get(key, [])
                if not isinstance(spellings, list) or not all(isinstance(s, str) for s in spellings):
                    raise ValueError(f"concept {name!r}: {key} must be a list of strings")
                for s in spellings:
                    _check_no_nul(s, f"concept {name!r} ({key})")
                lists[key] = spellings
            if not lists["ne"]:
                raise ValueError(f"concept {name!r} needs a non-empty ne list")
            if not lists["en"] and not lists["rn"]:
                raise ValueError(f"concept {name!r} needs at least one of en / rn")
            concepts[name] = Concept(name, lists["ne"], lists["en"], lists["rn"])
            for spelling in lists["ne"] + lists["en"] + lists["rn"]:
                key = tuple(extract_terms(spelling))
                if not key:
                    # Empty or all stop words: it could never match a query term.
                    raise ValueError(f"concept {name!r}: spelling {spelling!r} has no content terms")
                other = index.get(key)
                if other is not None and other != name:
                    raise ValueError(
                        f"spelling {spelling!r} maps to two concepts: "
                        f"{other!r} (as {owner_text[key]!r}) and {name!r}"
                    )
                index[key] = name
                owner_text[key] = spelling
        return cls(concepts, index)

    def _matches(self, terms: list[str]) -> list[tuple[int, int, Concept]]:
        """Non-overlapping (start, length, concept) matches, longest alias first.

        Choosing globally by (-length, start) rather than scanning left to right means a long
        phrase beats a shorter alias that merely overlaps it, wherever it starts."""
        candidates = []
        for i in range(len(terms)):
            for length in range(1, min(self._max_len, len(terms) - i) + 1):
                name = self._index.get(tuple(terms[i : i + length]))
                if name is not None:
                    candidates.append((-length, i, name))
        candidates.sort()
        taken = [False] * len(terms)
        chosen = []
        for neg_len, start, name in candidates:
            length = -neg_len
            if any(taken[start : start + length]):
                continue
            for j in range(start, start + length):
                taken[j] = True
            chosen.append((start, length, self._concepts[name]))
        chosen.sort(key=lambda m: m[0])
        return chosen

    @staticmethod
    def _tokenise(query: str):
        """(normalised text, runs, run index per word, casefolded words): the one place a query
        is split, shared by expand() and matched_concepts() so they cannot disagree."""
        text = normalise_for_search(query)
        runs = _split_runs(text)  # list of (is_word, text)
        word_pos = [i for i, (is_word, _) in enumerate(runs) if is_word]  # run index per word
        words = [runs[i][1].casefold() for i in word_pos]
        return text, runs, word_pos, words

    def matched_concepts(self, query: str) -> list[str]:
        """Names of the concepts whose aliases match the query, de-duplicated, ordered by first
        match position (then name). Same matcher as expand(); nothing is rewritten. Matches in
        an already-Devanagari query are included even though expand() would not act on them."""
        words = self._tokenise(query)[3]
        names: list[str] = []
        for _, _, concept in sorted(self._matches(words), key=lambda m: (m[0], m[2].name)):
            if concept.name not in names:
                names.append(concept.name)
        return names

    def expand(self, query: str, *, max_variants: int = 3) -> list[str]:
        if isinstance(max_variants, bool) or not isinstance(max_variants, int) or max_variants < 1:
            raise ValueError("max_variants must be an integer >= 1")
        result = [query]  # the baseline leg: first, unchanged, always
        if max_variants == 1:
            return result
        # Split the WHOLE normalised query into alternating non-word / word runs, keeping every
        # word (stop words too). A variant must differ from the original only by the substituted
        # aliases: the vector leg embeds the variant text, so a term-bag would measure the wrong
        # thing. Matching uses casefolded words; unmatched text keeps its typed casing.
        text, runs, word_pos, words = self._tokenise(query)
        matches = self._matches(words)
        # Only expand when something was typed outside Devanagari. A query that is already
        # Devanagari needs no help: the corpus is Devanagari, so a variant would just cost an
        # extra query embedding for no keyword gain.
        if not any(not _DEVANAGARI.search(" ".join(words[s : s + n])) for s, n, _ in matches):
            return result

        def rebuild(pick) -> str:
            # Replace the run span from a match's first word to its last word (separators
            # between them included); everything else is copied through untouched.
            starts = {word_pos[s]: (word_pos[s + n - 1], c) for s, n, c in matches}
            out: list[str] = []
            i = 0
            while i < len(runs):
                if i in starts:
                    last, concept = starts[i]
                    out.append(pick(concept) or "".join(r[1] for r in runs[i : last + 1]))
                    i = last + 1
                else:
                    out.append(runs[i][1])
                    i += 1
            return "".join(out)

        seen = {query, text}
        for variant in (rebuild(lambda c: c.ne_canonical), rebuild(lambda c: c.en_canonical)):
            if len(result) >= max_variants:
                break
            if variant.strip() and variant not in seen:
                seen.add(variant)
                result.append(variant)
        return result


def load_aliases(path: Path = DEFAULT_ALIASES_PATH) -> AliasTable:
    with Path(path).open("rb") as handle:  # tomllib wants bytes and always reads UTF-8
        data = tomllib.load(handle)
    # Fail loudly on a misspelled section ([concept.x] instead of [concepts.x]): it would
    # otherwise load as an empty table and silently disable expansion.
    extra = set(data) - {"concepts"}
    if extra:
        raise ValueError(f"unexpected top-level keys in alias file: {sorted(extra)}")
    return AliasTable.from_dict(data.get("concepts", {}))


@lru_cache(maxsize=1)
def default_table() -> AliasTable:
    return load_aliases()


def matched_concepts(query: str) -> list[str]:
    """Concept names matched in `query` by the default table (see AliasTable.matched_concepts)."""
    return default_table().matched_concepts(query)


def expand_query(query: str, *, max_variants: int = 3) -> list[str]:
    """Return [query, devanagari_variant?, english_variant?], at most `max_variants` long.

    - Element 0 is the original query, byte-identical and never reordered: it is the baseline
      leg of search. Later elements are extras.
    - The Devanagari variant replaces every matched alias with its Devanagari canonical (first
      `ne` entry); the English variant with its English canonical (first `en` entry). Unmatched
      words are kept. Longer aliases win over shorter overlapping ones ("labour permit" beats
      a lone "labour"), and multi-word aliases match as phrases.
    - Substitution is in place: every other word (stop words included) stays where it was, in
      its typed casing, so the alias is the ONLY difference between the query and a variant.
      Limitation: alias phrases match adjacent words only, so a stop word wedged inside a
      phrase ("labour ko permit", "citizen's charter") will not match. Accepted, not engineered
      around.
    - The query is normalised (NFC, joiners, digit folding) BEFORE splitting, so unmatched
      text in a variant carries that folding. Splitting raw text would cut words at joiners
      and break matching. A variant is a search string, never shown to a citizen.
    - A variant equal to the original or to an earlier variant is dropped, and a query whose
      matches are all already Devanagari yields just [query].
    - Deterministic: same input, same list.

    Cost: on the hosted path every variant is one more query embedding (a call to the embedding
    service), which is why max_variants exists and defaults to 3 (original + two)."""
    return default_table().expand(query, max_variants=max_variants)
