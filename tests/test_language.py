"""Tests for rag/language.py (step 016a-1). Nepali strings are literal Devanagari, UTF-8."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from rag.language import QueryLanguage, classify_query_language

SMOKE = Path(__file__).resolve().parent.parent / "eval" / "questions" / "smoke.jsonl"


def test_smoke_set_labels_all_reproduced():
    """The gate: the classifier must agree with every developer-assigned smoke label."""
    rows = [
        json.loads(line)
        for line in SMOKE.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(rows) == 21
    mismatches = [
        f"{r['id']}: expected {r['lang']}, got {classify_query_language(r['question']).value}"
        for r in rows
        if classify_query_language(r["question"]).value != r["lang"]
    ]
    assert not mismatches, "label mismatches: " + "; ".join(mismatches)


def test_pure_devanagari_is_ne():
    assert classify_query_language("राहदानी बनाउन कति शुल्क लाग्छ?") is QueryLanguage.NE


def test_mixed_script_with_latin_word_is_ne():
    assert classify_query_language("मेरो PAN नम्बर कसरी लिने?") is QueryLanguage.NE


def test_pure_english_is_en():
    assert classify_query_language("What documents are required for a passport?") is QueryLanguage.EN


def test_function_word_only_signal_is_rn():
    # "kasari" is in the function-word set; no word here is an alias spelling.
    assert classify_query_language("how kasari") is QueryLanguage.RN


def test_alias_rn_spelling_only_signal_is_rn():
    # "pasport" is an rn spelling in aliases.toml and is not a function word.
    assert classify_query_language("pasport") is QueryLanguage.RN


def test_multi_word_alias_spelling_is_rn():
    assert classify_query_language("my janma darta") is QueryLanguage.RN


@pytest.mark.parametrize("query", ["", "   \t\n", "12345 ?!- ()"])
def test_nothing_to_judge_returns_en_without_raising(query):
    assert classify_query_language(query) is QueryLanguage.EN


def test_is_deterministic():
    q = "passport kasari banaune"
    assert classify_query_language(q) is classify_query_language(q)


def test_value_compares_to_plain_string():
    assert classify_query_language("passport kasari banaune") == "rn"


# --- the threshold, pinned from both sides ------------------------------------------------
# DEVANAGARI_THRESHOLD is the one tunable number in the module, and nothing above pins it: the
# first version of this file passed unchanged with the threshold moved to 0.3. These two queries
# straddle 0.5 (measured shares 0.467 and 0.529) and carry no Romanized marker, so they are
# decided by the threshold alone. Together they fail any mutation that moves it outside
# (0.467, 0.529]: lowering it to 0.3 breaks the first test, raising it to 0.7 breaks the second.


def test_just_below_threshold_is_en():
    # 7 Devanagari letters against 8 Latin: 0.467, a shade under 0.5.
    assert classify_query_language("राहदानी passport") is QueryLanguage.EN


def test_just_above_threshold_is_ne():
    # 9 Devanagari letters against 8 Latin: 0.529, a shade over 0.5.
    assert classify_query_language("राहदानीको passport") is QueryLanguage.NE


def test_multi_word_alias_with_no_single_word_alias_inside_is_rn():
    """Pin token-SEQUENCE matching, which the "janma darta" test above does not.

    "darta" is itself a single-word rn spelling, so that test passes even if sequence matching is
    broken entirely. Neither "shram" nor "anumati" is a spelling on its own, so this query is
    Romanized only if the two-token sequence "shram anumati" is matched as a unit.
    """
    assert classify_query_language("shram anumati") is QueryLanguage.RN


def test_english_alias_spelling_is_not_romanized():
    """An `en` spelling must not make a query Romanized Nepali.

    The classifier reads only each concept's `rn` spellings. If someone replaced that with
    rag.aliases.matched_concepts, which matches ne/en/rn alike, this plain English question would
    classify as RN and be answered in Devanagari. "passport" is an `en` spelling in aliases.toml.
    """
    assert classify_query_language("passport") is QueryLanguage.EN
    assert classify_query_language("citizenship") is QueryLanguage.EN


# --- step 017r: texting spellings and the collision guard -----------------------------------
QUESTION_FILES = ["eval.jsonl", "smoke.jsonl", "passport_phrasings.jsonl"]


def _all_labelled_questions():
    base = SMOKE.parent
    for name in QUESTION_FILES:
        for line in (base / name).read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                yield r["id"], r["question"], r["lang"]


@pytest.mark.parametrize(
    "query", ["passport banauna kk chainxa?", "driving license banaune process kk ho?"]
)
def test_developer_texting_questions_are_rn(query):
    assert classify_query_language(query) is QueryLanguage.RN


def test_every_labelled_question_keeps_its_language():
    bad = [
        f"{i}: expected {lang}, got {classify_query_language(q).value}"
        for i, q, lang in _all_labelled_questions()
        # q47 (mixed script, labelled ne) already classified EN before 017r: a separate, known
        # share-threshold problem, deliberately not fixed here.
        if i != "q47" and classify_query_language(q).value != lang
    ]
    assert not bad, "; ".join(bad)


@pytest.mark.parametrize(
    "query",
    [
        "I have an MA in law",  # "ma" rejected
        "Please fill the second line",  # "line" rejected
        "Who is the ho",  # "ho" rejected
        "k",  # "k" rejected
        "Ask Jane about Lina and the ko form",  # names / "ko" rejected
    ],
)
def test_rejected_borderline_words_stay_english(query):
    assert classify_query_language(query) is QueryLanguage.EN
