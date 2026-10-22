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

# The version lives in the file name so 016c can compare answer_v1 against answer_v2 on the
# same questions.
PROMPT_VERSION = "answer_v1"
PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / f"{PROMPT_VERSION}.md"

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


def build_prompt(question: str, hits: Sequence[Hit], lang: QueryLanguage | str) -> str:
    """Fill rag/prompts/answer_v1.md. Sources are numbered 1..n in the order given; those
    numbers are the only ids the validator will accept."""
    lang = QueryLanguage(lang)
    template = PROMPT_PATH.read_text(encoding="utf-8")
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
        for number in sorted(_numbers(claim["span"]) - claim_numbers):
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
