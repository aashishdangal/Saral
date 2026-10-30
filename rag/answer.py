"""Answer prompt, JSON contract and grounding validator (step 016a-2). OFFLINE: no network, no LLM.

Everything here is a pure function. The live Gemini call is step 016b; it will feed
`decide_answer` the raw text the model returned.

Why a validator at all: the model is asked for one JSON object whose every claim carries a
source id and a verbatim span. Code then CHECKS those promises. An answer is served only when
every check passes; any problem means abstain (CLAUDE.md: a confident guess is a bug).

Why abstention is never a score threshold: step 014b measured the true negative q21 at 0.5476,
higher than an answerable question's 0.5401, so no threshold separates them. This module
therefore never looks at how well a chunk matched; it only asks whether the model's claims are
supported by the text of the chunks it cited. (tests/test_answer.py proves the verdict is the
same whatever the retrieval numbers are.)
"""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from rag.language import QueryLanguage
from rag.normalise import normalise_for_search
from rag.search import Hit

# The version lives in the file name so versions can be compared on the same questions.
# answer_v2 promoted 2026-10-30 after 017k-2 (temperature 0, repair on: 0 ungrounded / 0 wrongly
# paired; grounded claims 16 and 13 vs v1's 8 over two runs; statuses identical across runs).
# answer_v1 is kept for rollback: flip this constant back.
PROMPT_VERSION = "answer_v2"
PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"
PROMPT_PATH = PROMPTS_DIR / f"{PROMPT_VERSION}.md"
# Versions that may be selected for an evaluation run. The default above changes only after a
# new version has been judged; an allow-list also stops a version string from becoming a path.
PROMPT_VERSIONS = ("answer_v1", "answer_v2", "answer_v3")

# What to tell the model to write in. Per the developer's 2026-10-21 decision, Romanized
# Nepali is answered in Devanagari: transliterating office names invites invented spellings.
_LANGUAGE_NAMES = {
    QueryLanguage.NE: "Nepali (Devanagari script)",
    QueryLanguage.RN: "Nepali in Devanagari script (do NOT use Latin letters)",
    QueryLanguage.EN: "English",
}


class AnswerParseError(ValueError):
    """The model's reply was not a JSON object. Callers must abstain; there is nothing to repair."""


# ---------------------------------------------------------------- prompt


def _render_source(number: int, hit: Hit) -> str:
    # Only public chunk content and its citation metadata. Nothing about the user, and no
    # retrieval score: the model must not be nudged by how "relevant" the retriever thought a
    # chunk was. The crawl date is here because every answer must show how fresh its sources are.
    return (
        f"[Source {number}]\n"
        f"id: {number}\n"
        f"title: {hit.title or 'unknown'}\n"
        f"office_name: {hit.office_name}\n"
        f"crawl_date: {hit.crawl_date.isoformat()}\n"
        f"is_ocr: {'true' if hit.is_ocr else 'false'}\n"
        f"text:\n{hit.text}\n"
    )


_EXAMPLE_BLOCK = re.compile(r"<!--EXAMPLE:(ne|rn|en)-->\n?(.*?)<!--/EXAMPLE-->\n?", re.DOTALL)


def build_prompt(question: str, hits: Sequence[Hit], lang: QueryLanguage | str,
                 prompt_version: str = PROMPT_VERSION) -> str:
    """Fill rag/prompts/{prompt_version}.md. Sources are numbered 1..n in the order given; those
    numbers are the only ids the validator will accept."""
    if prompt_version not in PROMPT_VERSIONS:
        raise ValueError(f"unknown prompt version {prompt_version!r}; allowed: {list(PROMPT_VERSIONS)}")
    lang = QueryLanguage(lang)
    template = (PROMPTS_DIR / f"{prompt_version}.md").read_text(encoding="utf-8")
    # The file holds one example block per language. Keep only the target language's: a model
    # tends to imitate the example's language, so an English example in a Nepali prompt would
    # invite English prose that the `language` field check cannot catch.
    template = _EXAMPLE_BLOCK.sub(
        lambda m: m.group(2) if m.group(1) == lang.value else "", template
    )
    values = {
        "LANGUAGE_NAME": _LANGUAGE_NAMES[lang],
        "LANGUAGE_CODE": lang.value,
        "QUESTION": question,
        "SOURCES": "\n".join(_render_source(i, h) for i, h in enumerate(hits, start=1)),
    }
    # One regex pass, not repeated str.replace: a question or a chunk that happens to contain
    # the text "{{SOURCES}}" must not be substituted a second time.
    return re.sub(r"\{\{([A-Z_]+)\}\}", lambda m: values[m.group(1)], template)


REPAIR_PROMPT_VERSION = "repair_v1"


def build_repair_prompt(original_prompt: str, previous_raw: str, problems: Sequence[Problem]) -> str:
    """The one corrective call (017l). It carries the ORIGINAL prompt verbatim (so the sources and
    every rule are in force again), the model's own previous reply, and the validator's problems
    as a plain list. Nothing here tells the model to "pass the check": it is asked to be faithful."""
    template = (PROMPTS_DIR / f"{REPAIR_PROMPT_VERSION}.md").read_text(encoding="utf-8")
    # Cap each detail: an "unparseable" detail comes from a parser message and could in principle
    # echo model output; the previous answer is already in the prompt, so a short hint is enough.
    listed = "\n".join(f"- {p.rule}: {p.detail[:200]}" for p in problems) or "- (none listed)"
    values = {
        "ORIGINAL_PROMPT": original_prompt,
        "PREVIOUS_ANSWER": previous_raw,
        "PROBLEMS": listed,
    }
    # Single regex pass, as in build_prompt: text inside a value is never substituted again.
    return re.sub(r"\{\{([A-Z_]+)\}\}", lambda m: values[m.group(1)], template)


# ---------------------------------------------------------------- parsing

_FENCE = re.compile(r"^\s*```[a-zA-Z]*\s*\n?(.*?)\n?\s*```\s*$", re.DOTALL)


def parse_answer(raw: str) -> dict[str, Any]:
    """Raw model text -> the JSON object. Tolerates a ```json fence; raises AnswerParseError
    for anything else. Shape/type checks are NOT done here but in validate_grounding, so all
    contract rules live in one place."""
    if not isinstance(raw, str):
        raise AnswerParseError("model output is not text")
    text = raw.strip()
    fenced = _FENCE.match(text)
    if fenced:
        text = fenced.group(1).strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise AnswerParseError(f"model output is not valid JSON: {exc.msg}") from exc
    if not isinstance(data, dict):
        raise AnswerParseError("model output is JSON but not an object")
    return data


# ---------------------------------------------------------------- validation


@dataclass(frozen=True)
class Problem:
    rule: str  # stable code that tests and logs can match on
    detail: str


def _norm(text: str) -> str:
    """Comparison form: NFC, joiners stripped, Devanagari digits -> ASCII (the shared
    rag.normalise function, so answers and sources are folded the way search folds them),
    then runs of whitespace collapsed because chunks keep their line breaks, then ब/व folded.

    The ब/व fold lives HERE and not in rag.normalise on purpose: normalise_for_search builds
    chunks.text_search at load time, and chunks.text_search_tsv is a STORED generated column
    over it (db/migrations/004_text_search_tsv.sql). Changing that shared function would
    desynchronise the stored rows from query-time normalisation until a full reload.

    Why fold at all: government text mixes spellings of the same word (ब्यक्तिगत in 67 chunks,
    व्यक्तिगत in 971). A model told to copy a span verbatim tends to "correct" the rare spelling,
    and rule 4's exact substring test would then reject a legitimate span.

    Trade-off, stated plainly: the fold makes matching MORE permissive. बन and वन ("forest")
    become identical, so this moves safety in the loosening direction. It is accepted because both
    spellings genuinely occur in the corpus for the same words. Rule 7a/7b and number checks
    are unaffected: digits are not touched."""
    return " ".join(normalise_for_search(text).split()).replace("ब", "व")


# "1,000", "1,00,000" (Nepali lakh grouping) and "100000" are the same amount. A comma between
# digits that is followed by a group of 2 or 3 digits is a grouping comma. Western grouping
# uses 3-digit groups, lakh grouping uses 2-digit groups after the first comma. A single digit
# after the comma ("1,2") is left alone as a list. Known limit: "5,10" (a list) is merged to
# 510; that errs toward comparing a bigger number on both sides, never toward inventing a match.
_THOUSANDS = re.compile(r"(?<=[0-9]),(?=[0-9]{2,3}(?![0-9]))")

# Minimum evidence for rule 4 is STRUCTURAL, not a character count: at least MIN_SPAN_TOKENS
# whitespace-separated tokens, and at least one token containing a letter or digit. Why a floor
# at all: "।" (the danda that ends nearly every Nepali sentence) or pure punctuation is a
# substring of almost any chunk, so without it a claim with no numbers would be checked by
# nothing. There used to be a MIN_SPAN_CHARS = 8 as well; it was an untuned guess with an
# arbitrary cliff ("रू. ५००", 7 chars, rejected; "रु. १०००", 8 chars, passed). 016c measured all
# 13 real model spans from the 016b run: the shortest is 32 characters / 4 tokens, so nothing
# real came within 24 characters of it. It was inert, so it was deleted rather than retuned.
MIN_SPAN_TOKENS = 2
# Rule 7b: a claim asserting this many distinct numbers pairs several of them (or relates them)
# and this validator cannot check pairings, only presence. It is a structural limit (one
# pairing per claim means at most two numbers), not a tuned threshold.
MAX_CLAIM_NUMBERS = 2
_NUMBER = re.compile(r"[0-9]+(?:\.[0-9]+)?")


def _number_list(text: str) -> list[str]:
    # Every number occurrence in order, repeats kept. Rule 7c needs the repeats.
    return _NUMBER.findall(_THOUSANDS.sub("", _norm(text)))


def _numbers(text: str) -> set[str]:
    # Whole tokens, compared as sets: "10" must not be "found" inside "1000".
    return set(_number_list(text))


# LIST ORDINALS (017o), used by rule 7a ONLY. Government pages write steps inline as
# "१. फाराम रुजू गर्ने २. राजस्व भुक्तानी गर्ने"; a span copied from such text carries "१." and
# "२.", which a claim never restates, so 7a used to reject every step list. An ordinal is a LABEL
# for the item, not a fact the citizen will act on, so it is ignored there.
# Exact definition (matched on _norm text, so digits are already ASCII and whitespace is single
# spaces): 1-2 digits written "n." / "n)" or wrapped "(n)", that OPEN a list item:
#   - preceded by the start of the span or whitespace (so "11(4)" or "x2." never match), and
#   - followed by whitespace and then a LETTER (Devanagari or Latin), never a digit or nothing.
# Therefore NOT ordinals (still enforced): "रु. 12,000/-", "1.5", "5.00 रुपैयाँ", "2077।12।02",
# "दफा 11(4)", "34 रु." (no "." or ")" after the number), and "...12." at the end of a sentence.
# A table row's real numbers ("34 रु. 12,000/-") stay enforced; only the leading label goes.
#
# SHAPE ALONE IS NOT ENOUGH (017o review): "सात (७) दिनभित्र", "अवधि ७. दिन", "15. Days" have the
# same shape but the number is a real quantity. So a shape match is an ordinal only if ALL hold:
#   1. the shape above;
#   2. the next word is not a unit/quantity word (_UNIT_WORDS);
#   3. it is at the very start of the span, OR it belongs to an ascending consecutive run of
#      ordinal-shaped numbers (1 then 2, ...) - a lone mid-span "(७)" is never an ordinal.
# Every failed test errs toward ENFORCING the number (a lost answer, never a wrong one).
_ORDINAL_PARTS = re.compile(r"(?<![^\s])(?:\(([0-9]{1,2})\)|([0-9]{1,2})[.)])(?=\s+([^\W\d_]\S*))")
# Unit words are matched by STEM (startswith), so suffixed/variant forms ("दिनभित्रमा", "दिनसम्म",
# "दिनहरु", "हप्तामा", "वर्षसम्म", "घण्टाभित्र", "din ma") are still units. Any word containing
# "दिन" also counts (covers "कार्यदिन"). Built through _norm so ब/व and other folds match the
# normalised text. SAFE-DIRECTION TRADE-OFF: a real list item whose first word merely starts
# with a stem (e.g. "रुजू" starts with "रु") loses its ordinal exemption, so that ordinal is
# enforced - at worst a lost answer, never a wrong one.
_UNIT_STEMS_NE = tuple(
    _norm(w)
    for w in ["दिन", "हप्ता", "महिना", "वर्ष", "साल", "घण्टा", "मिनेट", "पटक", "पृष्ठ", "प्रति", "प्रतिशत", "रु", "रू", "रुपै"]
)
_UNIT_STEMS_EN = (
    "day", "week", "month", "year", "hour", "minute", "rs", "npr", "usd", "percent",
    "din", "mahina", "barsa", "barsha", "ghanta", "rupaiya", "rupees",
)


def _is_unit_word(word: str) -> bool:
    w = word.strip(".,;:)(-/।").lower()
    return w.startswith(_UNIT_STEMS_NE) or "दिन" in w or w.startswith(_UNIT_STEMS_EN)


def _numbers_without_ordinals(text: str) -> set[str]:
    norm = _norm(text)
    cands = []  # (start, end, value) of shape matches whose next word is not a unit
    for m in _ORDINAL_PARTS.finditer(norm):
        if not _is_unit_word(m.group(3)):
            cands.append((m.start(), m.end(), int(m.group(1) or m.group(2))))
    drop = []
    for i, (start, end, val) in enumerate(cands):
        at_start = norm[:start].strip() == ""
        in_run = (i > 0 and cands[i - 1][2] == val - 1) or (i + 1 < len(cands) and cands[i + 1][2] == val + 1)
        if at_start or in_run:
            drop.append((start, end))
    for start, end in reversed(drop):
        norm = norm[:start] + " " + norm[end:]
    return set(_NUMBER.findall(_THOUSANDS.sub("", norm)))


# Rule 7d vocabulary: numbers written as WORDS, which every digit rule above cannot see
# ("चौतिस पृष्ठ" = 34 pages is invisible to rules 5 and 7a-7c). Each word goes through _norm so
# the set is in the same folded form as the text it is compared with (NFC, ब->व) and nobody
# hand-writes the folded spelling.
# "छ" (6) and "सत्र" (17) are deliberately EXCLUDED: "छ" is also the copula "is"
# ("शुल्क रु. ५० छ") and appears in nearly every Nepali sentence; "सत्र" is also the ordinary
# word "session" (शैक्षिक सत्र, budget session), common in government text. Either would
# reject legitimate claims.
# Accepted collisions (all fail closed: a lost answer, never a wrong one):
# - "एक" is also the indefinite article ("एक पटक"); kept because in government text it means 1
#   almost everywhere. English "one"/"ten" have the same trade-off.
# - After the fold, तीन->तिन ("those") and तीस->तिस are rare as standalone tokens.
# Only spellings we are sure of are listed: a missing word only lowers coverage, a wrong one
# could reject a legitimate claim.
_NUMBER_WORDS_RAW = """
एक दुई तीन चार पाँच सात आठ नौ दश दस
एघार बाह्र तेह्र चौध पन्ध्र सोह्र अठार उन्नाइस बीस
एक्काइस बाइस तेइस चौबिस पच्चिस छब्बिस सत्ताइस अठ्ठाइस उनन्तिस तीस
एकतिस बत्तिस तेत्तिस चौतिस पैंतिस छत्तिस सैंतिस अठतिस उनान्चालिस चालिस
एकचालिस बयालिस त्रिचालिस चवालिस पैंतालिस छयालिस सतचालिस अठचालिस उनान्पचास पचास
एकाउन्न बाउन्न त्रिपन्न चौवन्न पचपन्न छपन्न सन्ताउन्न अन्ठाउन्न उनान्साठी साठी
एकसट्ठी बासट्ठी त्रिसट्ठी चौसट्ठी पैंसट्ठी छैसट्ठी छैसट्टी सतसट्ठी अठसट्ठी उनान्सत्तरी सत्तरी
एकहत्तर बहत्तर त्रिहत्तर चौहत्तर पचहत्तर छयहत्तर सतहत्तर अठहत्तर उनान्असी असी
एकासी बयासी त्रियासी चौरासी पचासी छयासी सतासी अठासी उनान्नब्बे नब्बे
एकान्नब्बे बयान्नब्बे त्रियान्नब्बे चौरान्नब्बे पन्चान्नब्बे छयान्नब्बे सन्तान्नब्बे अन्ठान्नब्बे उनान्सय
सय हजार लाख करोड अर्ब
zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen
fifteen sixteen seventeen eighteen nineteen twenty thirty forty fifty sixty seventy eighty
ninety hundred thousand lakh crore million billion
"""


# Spelling fold used ONLY for number-word detection (rule 7d). Government Nepali writes the same
# number word with long or short vowels and with chandrabindu/anusvara (चौँतीस / चौतिस /
# चौंतिस), and listing every variant by hand would never be complete. It is NOT part of
# _norm on purpose: it can only WIDEN what counts as a number word (more words get compared),
# and it never touches rule 4's substring test or rules 5/7a-c, which keep using plain _norm.
# Long vowels are shortened and BOTH nasal marks (ँ ं) are dropped, so चौँतीस, चौंतीस and चौतिस
# all fold to the same string. Halant is left alone: removing it would change word shapes.
_FOLD = str.maketrans({"ी": "ि", "ू": "ु", "ई": "इ", "ऊ": "उ", "ँ": None, "ं": None})


def _fold_number_word(word: str) -> str:
    return word.translate(_FOLD)


NUMBER_WORDS = frozenset(_fold_number_word(_norm(w)) for w in _NUMBER_WORDS_RAW.split())

# Whitespace plus the punctuation that separates words in Nepali/English prose. Hyphen is
# included so "thirty-four" becomes two words. Not \W: Devanagari vowel signs are not
# alphanumeric, so \W would cut words in half.
_WORD_SPLIT = re.compile(r"[\s।॥,.;:!?/\\()\[\]{}\"'“”‘’|\-–—]+")


def _word_tokens(text: str) -> set[str]:
    # Whole tokens only. Known limit: inflected forms ("सातौं", "दुईवटा") are different tokens
    # and are NOT matched; that only lowers coverage, it never causes a false rejection.
    return {_fold_number_word(t) for t in _WORD_SPLIT.split(_norm(text).lower()) if t}


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)  # bool is an int subclass


def _check_structure(answer: dict[str, Any]) -> list[Problem]:
    """Rules 1 and 2: required keys, types, and abstain/claims consistency."""
    problems: list[Problem] = []
    for key in ("abstained", "language", "claims", "abstain_reason"):
        if key not in answer:
            problems.append(Problem("missing_key", f"missing key {key!r}"))
    if problems:
        return problems
    if not isinstance(answer["abstained"], bool):
        problems.append(Problem("bad_type", "abstained must be true or false"))
    if not isinstance(answer["language"], str):
        problems.append(Problem("bad_type", "language must be a string"))
    reason = answer["abstain_reason"]
    if reason is not None and not isinstance(reason, str):
        problems.append(Problem("bad_type", "abstain_reason must be a string or null"))
    claims = answer["claims"]
    if not isinstance(claims, list):
        problems.append(Problem("bad_type", "claims must be a list"))
        return problems
    for i, claim in enumerate(claims):
        if not isinstance(claim, dict):
            problems.append(Problem("bad_type", f"claim {i} must be an object"))
            continue
        if not isinstance(claim.get("text"), str) or not claim["text"].strip():
            problems.append(Problem("bad_type", f"claim {i}: text must be a non-empty string"))
        if not isinstance(claim.get("span"), str):
            problems.append(Problem("bad_type", f"claim {i}: span must be a string"))
        ids = claim.get("source_ids")
        if not isinstance(ids, list) or not all(_is_int(x) for x in ids):
            problems.append(Problem("bad_type", f"claim {i}: source_ids must be a list of integers"))
    if problems:
        return problems
    if answer["abstained"]:
        if claims:
            problems.append(Problem("abstained_with_claims", "abstained but claims is not empty"))
        if not (isinstance(reason, str) and reason.strip()):
            problems.append(Problem("abstained_without_reason", "abstained but no abstain_reason"))
    elif not claims:
        problems.append(Problem("no_claims", "not abstained but there are no claims"))
    return problems


def validate_grounding(answer: Any, hits: Sequence[Hit], lang: QueryLanguage | str) -> list[Problem]:
    """Every contract rule; returns all problems found (empty list = fully grounded).

    Source ids are 1-based positions in `hits`, the same numbering build_prompt gave the model.
    """
    lang = QueryLanguage(lang)
    if not isinstance(answer, dict):
        return [Problem("bad_type", "answer is not an object")]
    problems = _check_structure(answer)
    if problems:
        return problems  # later rules assume the shape is right

    # Rule 6: the language is decided by code (rag/language.py), never by the model.
    if answer["language"] != lang.value:
        problems.append(
            Problem("wrong_language", f"language is {answer['language']!r}, expected {lang.value!r}")
        )

    for i, claim in enumerate(answer["claims"]):
        ids = claim["source_ids"]
        if not ids:
            problems.append(Problem("no_citation", f"claim {i} cites no source"))
            continue

        # Rule 3: an id the model was never shown is an invented citation. It is the failure
        # that lets a confident wrong answer look sourced, so it is checked on its own.
        cited: list[Hit] = []
        for sid in ids:
            if 1 <= sid <= len(hits):
                cited.append(hits[sid - 1])
            else:
                problems.append(Problem("unknown_source", f"claim {i} cites source {sid}, which does not exist"))
        if not cited:
            continue

        cited_text = [_norm(h.text) for h in cited]

        # Rule 4: the span must be inside a CITED chunk. Being in some other chunk does not
        # help: the claim would then point a citizen at a page that does not say it.
        span = _norm(claim["span"])
        tokens = span.split()
        if len(tokens) < MIN_SPAN_TOKENS or not any(c.isalnum() for t in tokens for c in t):
            problems.append(Problem("span_too_short", f"claim {i}: span is too short to prove anything"))
        elif not any(span in t for t in cited_text):
            problems.append(Problem("span_not_in_cited", f"claim {i}: span not found in cited sources"))

        # Rule 5: every number in the claim must appear in a cited chunk. An invented fee
        # beside a real citation is what sends a citizen on a wasted trip.
        available: set[str] = set()
        for h in cited:
            available |= _numbers(h.text)
        claim_numbers = _numbers(claim["text"])
        for number in sorted(claim_numbers - available):
            problems.append(Problem("number_not_in_cited", f"claim {i}: number {number} not in cited sources"))

        # Rules 4 and 5 prove presence, not pairing: a fee table contains every number, so any
        # shuffle of its values passes both. Two rules close that.
        # Rule 7a, span tightness: the span may not carry a number the claim does not assert.
        # That is all it proves. It does NOT prove the claim pairs its numbers the way the span
        # does: if a claim reuses one number as both label and value ("30 days costs $30"),
        # its numbers equal the span's whatever the pairing. Rule 7c covers that limit.
        # List ordinals ("१." opening an item) are ignored here only; see _numbers_without_ordinals.
        for number in sorted(_numbers_without_ordinals(claim["span"]) - claim_numbers):
            problems.append(Problem("span_has_unasserted_numbers", f"claim {i}: span contains number {number} the claim does not assert"))
        # Rule 7b, one pairing per claim: 7a alone cannot stop a swapped table, because the
        # swapped claim asserts the same numbers as the true one and so is equally "tight".
        if len(claim_numbers) > MAX_CLAIM_NUMBERS:
            problems.append(Problem("too_many_numbers", f"claim {i}: asserts {len(claim_numbers)} numbers; split into one pairing per claim"))
        # Rule 7c, ambiguous number reuse: if the claim states the same number twice, the
        # validator cannot tell which occurrence is the label and which the value, so the
        # pairing is unverifiable. Needs no row structure, which the validator does not have.
        counts = Counter(_number_list(claim["text"]))
        for number in sorted(n for n, c in counts.items() if c > 1):
            problems.append(Problem("ambiguous_number_reuse", f"claim {i}: number {number} is asserted more than once, so its pairing cannot be verified"))
        # Rule 7d, number in words: a number spelled out in the claim that the span does not
        # contain cannot be checked against anything. We reject rather than convert words to
        # digits because conversion is unsafe: compounds ("पाँच हजार") need real parsing, and
        # words collide with ordinary ones ("छ"). Failing closed is the cheap, safe option.
        # A word copied from the span is fine: the source itself wrote it.
        span_words = _word_tokens(claim["span"])
        # Detection uses folded tokens, but humans read the report, so show the word as the
        # claim wrote it (first occurrence). setdefault keeps the first.
        original: dict[str, str] = {}
        for tok in _WORD_SPLIT.split(_norm(claim["text"]).lower()):
            if tok:
                original.setdefault(_fold_number_word(tok), tok)
        for word in sorted((_word_tokens(claim["text"]) & NUMBER_WORDS) - span_words):
            shown = original.get(word, word)
            problems.append(Problem("number_in_words", f"claim {i}: states a number in words ({shown!r}) that the span does not contain, so it cannot be checked"))
    return problems


# ---------------------------------------------------------------- policy


@dataclass(frozen=True)
class Decision:
    serve: bool  # True only for a fully grounded, non-abstaining answer
    answer: dict[str, Any] | None  # the validated answer when serve, else None
    reason: str  # why we abstained (empty when serving)
    problems: list[Problem] = field(default_factory=list)


def decide(answer: Any, hits: Sequence[Hit], lang: QueryLanguage | str) -> Decision:
    """Any problem -> abstain. Serving an answer that failed validation is never correct.

    A well-formed abstention from the model is honoured as an abstention (serve=False)."""
    problems = validate_grounding(answer, hits, lang)
    if problems:
        return Decision(False, None, "answer failed grounding checks", problems)
    if answer["abstained"]:
        return Decision(False, None, answer["abstain_reason"], [])
    return Decision(True, answer, "", [])


def decide_answer(raw: str, hits: Sequence[Hit], lang: QueryLanguage | str) -> Decision:
    """parse + validate + policy in one call, for 016b. Unparseable output also abstains."""
    try:
        answer = parse_answer(raw)
    except AnswerParseError as exc:
        return Decision(False, None, "model output could not be parsed", [Problem("unparseable", str(exc))])
    return decide(answer, hits, lang)
