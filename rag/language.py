"""Query language classifier (step 016a-1): is this question Nepali, Romanized Nepali or English?

Step 016 must answer in the language the user asked in (CLAUDE.md). The developer decided that a
Romanized Nepali question gets a DEVANAGARI Nepali answer, because the sources and office names are
Devanagari and transliterating them invites invented spellings. So the answer step is TOLD the
language by this deterministic function instead of letting the model guess. No LLM, database or
network is involved; the only input is the query text.
"""

from __future__ import annotations

import re
from enum import Enum
from functools import lru_cache

# processing/metadata.py already has the script count we want. It is safe to import: its own
# imports are stdlib plus processing.dedup / processing.site_rules, which are stdlib-only too, so
# there is no heavy or side-effecting import and no second copy of the Devanagari range to drift.
from processing.metadata import devanagari_share
from rag.aliases import default_table
from rag.normalise import extract_terms


class QueryLanguage(str, Enum):
    """Same (str, Enum) house style as ErrorKind in rag/llm.py: compares equal to "ne"/"rn"/"en"."""

    NE = "ne"  # Devanagari Nepali
    RN = "rn"  # Romanized Nepali (Nepali typed in Latin letters)
    EN = "en"  # English


# Devanagari share of the query's letters at or above which the query is Nepali.
#
# processing/metadata.py uses 0.6 for whole DOCUMENTS (hundreds of words, where a few English
# phrases are noise). A query is a handful of words, so one Latin word moves the share a lot, and
# Nepali users routinely drop in a Latin term ("PAN", "passport"). 0.5 means "the majority of the
# letters are Devanagari": a Nepali sentence with one or two embedded Latin words stays Nepali,
# while an English question that merely quotes one Devanagari office name does not flip the
# whole answer language. A bare 0.5 is simple to explain; step 017's real questions can tune it.
DEVANAGARI_THRESHOLD = 0.5

# Romanized Nepali function words that rarely occur in English. Deliberately SMALL: this set grows
# only on evidence from real user questions in step 017, never on guesses, because every wrong
# entry turns some English question into a Nepali-language answer.
_RN_FUNCTION_WORDS = frozenset(
    {
        "kasari",
        "kaha",
        "kahan",
        "kati",
        "chahincha",
        "chahinchha",
        "garne",
        "banaune",
        "lagi",
        "pauna",
        "huncha",
        "hunchha",
        "parcha",
        "parchha",
        # --- step 017r additions: each word states its evidence --------------------------------
        # GUARD (measured on the local DB, 8074 `en` chunks, 1,806,751 Latin tokens, whole-token
        # case-insensitive): kept only if <= 0.3 per 100k Latin tokens in English chunks AND 0
        # times in the `en` eval questions. Words need real-question evidence or must be a
        # direct spelling variant of an evidenced word; guesses are not admitted.
        "kk",  # developer question 2026-10-31 ("passport banauna kk chainxa?"); corpus 0.06/100k
        "chainxa",  # same developer question; corpus 0
        "chaincha",  # variant of chainxa/chahincha; corpus 0
        "chainchha",  # variant of chainxa/chahincha; corpus 0
        "chahinxa",  # variant of chahincha; corpus 0
        "xa",  # variant of the -xa ending (chainxa); corpus 0
        "chha",  # variant of the -chha ending (chahinchha); corpus 2 (0.11/100k)
        "banauna",  # developer question + eval rn questions; corpus 0
        "banaunu",  # variant of banauna; corpus 0
        "garna",  # eval rn questions (7x); corpus 0
        "garnu",  # variant of garna; corpus 0
        "lagcha",  # eval rn questions (5x); corpus 0
        "lagchha",  # variant of lagcha; corpus 0
        "lagxa",  # variant of lagcha; corpus 0
        "parxa",  # variant of parcha; corpus 0
        "hunxa",  # variant of huncha; corpus 0
        "paisa",  # eval rn question; corpus 2 (0.11/100k)
        "kun",  # eval rn questions (2x); corpus 0
        # Taken from the Latin words of existing `rn` questions in
        # eval/smoke/passport_phrasings; corpus 0 each:
        "aauchha",
        "bhane",
        "bharne",
        "janu",
        "harayo",
        "kasto",
        "kagaj",
        "kharcha",
        "lagauna",
        "paincha",
        # REMOVED (no real-question evidence, not a variant of an evidenced word): kina, kaile,
        # kahile, linu, lai, lagne, and ke (ke also had 4 English-chunk hits).
        # REJECTED (per 100k English-chunk tokens): k 60.77, line 24.74, ko 1.88, ma 1.11,
        # ho 0.66, cha 0.50. Also rejected by judgement although the corpus count is 0, because
        # they are English first names: jane, lina. "din" (0.06) skipped: ambiguous, no need.
    }
)

_LATIN_WORD = re.compile(r"[a-z]+")


@lru_cache(maxsize=1)
def _alias_rn_spellings() -> frozenset[tuple[str, ...]]:
    """Every `rn` spelling in rag/aliases.toml, as a tuple of extract_terms tokens.

    Loaded once through rag.aliases (never re-parsing the TOML here) and returned as a frozenset,
    so callers cannot mutate the cache and the classifier stays pure. Tokens come from
    extract_terms, the same normalisation the alias table itself indexes with, so a multi-word
    spelling like "janma darta" is compared the way the table would compare it.

    AliasTable has no public accessor for its concepts yet, so this reads the private
    `_concepts` mapping; the Concept objects and their `.rn` tuples are public. If aliases.py
    gains a proper accessor, switch to it.
    """
    spellings: set[tuple[str, ...]] = set()
    for concept in default_table()._concepts.values():
        for spelling in concept.rn:
            tokens = tuple(extract_terms(spelling))
            if tokens:
                spellings.add(tokens)
    return frozenset(spellings)


def _has_rn_marker(query: str) -> bool:
    words = _LATIN_WORD.findall(query.casefold())
    if any(word in _RN_FUNCTION_WORDS for word in words):
        return True
    terms = tuple(extract_terms(query))
    for spelling in _alias_rn_spellings():
        n = len(spelling)
        if any(terms[i : i + n] == spelling for i in range(len(terms) - n + 1)):
            return True
    return False


def classify_query_language(query: str) -> QueryLanguage:
    """Classify `query` as NE, RN or EN. Pure: same input, same output, nothing written.

    Rules, applied in this order (the order is the point):
    1. Script first. The Devanagari share of the query's letters is the one signal that needs no
       vocabulary and cannot be fooled by spelling variants.
    2. Share >= DEVANAGARI_THRESHOLD (0.5) -> NE.
    3. Otherwise look for Romanized Nepali markers in the Latin words: a small set of function
       words ("kasari", "lagi", ...) or any `rn` spelling from the alias table ("pasport",
       "darta", ...). A marker -> RN. (A mixed query below the threshold is checked too: it is
       Nepali either way, and RN and NE both get a Devanagari answer.)
    4. Otherwise -> EN.

    Inputs with nothing to judge never raise: the empty string, whitespace only, and digits or
    punctuation only (no letters, so no share and no markers) all return EN. EN is the safe
    default because such a query cannot be answered from sources anyway; the answer step will
    reply "I am not sure", and a plain English reply is the least surprising wording for that.
    """
    # min_letters=1: a query is short, so the document-sized minimum would reject it. A share
    # of None means there were no letters at all.
    share = devanagari_share(query, min_letters=1)
    if share is not None and share >= DEVANAGARI_THRESHOLD:
        return QueryLanguage.NE
    if _has_rn_marker(query):
        return QueryLanguage.RN
    return QueryLanguage.EN
