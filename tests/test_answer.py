"""Tests for rag/answer.py (step 016a-2). Offline: Hit fixtures and canned model output only.

Fixture content is fictional on purpose (CLAUDE.md: never invent government facts). The office,
fee and document names below are placeholders that exist only to exercise the validator.
"""

from __future__ import annotations

import dataclasses
import json
from datetime import date
from pathlib import Path

import pytest

from rag import answer as answer_mod
from rag.answer import (
    PROMPT_PATH,
    AnswerParseError,
    build_prompt,
    decide,
    decide_answer,
    parse_answer,
    validate_grounding,
)
from rag.language import QueryLanguage
from rag.search import Hit


def make_hit(chunk_id: int, text: str, *, score: float = 0.5, is_ocr: bool = False) -> Hit:
    return Hit(
        chunk_id=chunk_id,
        score=score,
        text=text,
        source_url=f"https://example.invalid/{chunk_id}",
        citation_urls=None,
        crawl_date=date(2026, 10, 1),
        office_name="नमुना कार्यालय TODO_VERIFY",
        office_name_en=None,
        title=f"Sample page {chunk_id}",
        document_type="service",
        is_ocr=is_ocr,
        language="ne",
        chunk_index=0,
        token_count=None,
    )


# Source 1 states a fee in Devanagari digits; source 2 lists documents; source 3 is unrelated.
HITS = [
    make_hit(1, "सेवा शुल्क रु. १००० लाग्छ।\nआवेदन फारम बुझाउनुपर्छ।"),
    make_hit(2, "आवश्यक कागजात: फोटो २ प्रति र परिचयपत्र।"),
    make_hit(3, "यो कार्यालय आइतबारदेखि शुक्रबारसम्म खुल्छ।"),
]


def claim(text="सेवा शुल्क लाग्छ", ids=(1,), span="सेवा शुल्क रु. १००० लाग्छ"):
    return {"text": text, "source_ids": list(ids), "span": span}


def good(**over):
    base = {"abstained": False, "language": "ne", "claims": [claim()], "abstain_reason": None}
    base.update(over)
    return base


def rules(problems):
    return {p.rule for p in problems}


def check(ans, hits=HITS, lang="ne"):
    return validate_grounding(ans, hits, lang)


# ---------------------------------------------------------------- baseline


def test_fully_grounded_answer_has_no_problems():
    assert check(good()) == []


def test_decide_serves_a_grounded_answer():
    d = decide(good(), HITS, "ne")
    assert d.serve and d.answer is not None and d.problems == []


# ---------------------------------------------------------------- rule 1: structure


@pytest.mark.parametrize("key", ["abstained", "language", "claims", "abstain_reason"])
def test_missing_key(key):
    ans = good()
    del ans[key]
    assert "missing_key" in rules(check(ans))


@pytest.mark.parametrize(
    "bad",
    [
        {"abstained": "false"},
        {"language": 5},
        {"claims": "none"},
        {"abstain_reason": 3},
        {"claims": [{"text": "x", "source_ids": "1", "span": "x"}]},
        {"claims": [{"text": "x", "source_ids": [True], "span": "x"}]},
        {"claims": [{"text": "x", "source_ids": [1], "span": None}]},
        {"claims": ["just a string"]},
    ],
)
def test_wrong_types(bad):
    assert "bad_type" in rules(check(good(**bad)))


def test_non_object_answer_is_a_problem_not_a_crash():
    assert "bad_type" in rules(check(["a"]))


# ---------------------------------------------------------------- rule 2: abstain consistency


def test_abstained_with_claims_fails():
    ans = good(abstained=True, abstain_reason="not covered")
    assert "abstained_with_claims" in rules(check(ans))


def test_abstained_without_reason_fails():
    ans = good(abstained=True, claims=[], abstain_reason="  ")
    assert "abstained_without_reason" in rules(check(ans))


def test_not_abstained_with_no_claims_fails():
    assert "no_claims" in rules(check(good(claims=[])))


def test_valid_abstention_passes_validation_but_is_not_served():
    ans = good(abstained=True, claims=[], abstain_reason="no source covers this")
    assert check(ans) == []
    d = decide(ans, HITS, "ne")
    assert not d.serve and d.reason == "no source covers this"


# ---------------------------------------------------------------- rule 3: citations


def test_invented_source_id_fails():
    ans = good(claims=[claim(ids=(1, 9))])
    assert "unknown_source" in rules(check(ans))


def test_source_id_zero_and_negative_are_invented():
    for bad in (0, -1):
        assert "unknown_source" in rules(check(good(claims=[claim(ids=(bad,))])))


def test_claim_with_no_citation_fails():
    assert "no_citation" in rules(check(good(claims=[claim(ids=())])))


# ---------------------------------------------------------------- rule 4: span


def test_span_not_in_any_chunk_fails():
    ans = good(claims=[claim(span="यो वाक्य कुनै स्रोतमा छैन")])
    assert "span_not_in_cited" in rules(check(ans))


def test_span_in_a_different_uncited_chunk_still_fails():
    # The span is real text, but from source 3, while the claim cites only source 1.
    ans = good(claims=[claim(text="कार्यालय खुल्छ", ids=(1,), span="आइतबारदेखि शुक्रबारसम्म खुल्छ")])
    assert "span_not_in_cited" in rules(check(ans))
    # Citing source 3 as well makes the same span legitimate.
    ans = good(claims=[claim(text="कार्यालय खुल्छ", ids=(1, 3), span="आइतबारदेखि शुक्रबारसम्म खुल्छ")])
    assert check(ans) == []


def test_empty_span_fails():
    assert "span_too_short" in rules(check(good(claims=[claim(span="   ")])))


@pytest.mark.parametrize("span", ["।", "प", "फा", "सेवा", "रु. १"])
def test_trivial_span_that_is_a_real_substring_is_rejected(span):
    # Each of these IS a substring of chunk 1, so before the floor they proved nothing yet passed.
    assert _norm_in_chunk(span)
    assert "span_too_short" in rules(check(good(claims=[claim(span=span)])))


def test_span_floor_needs_both_tokens_and_characters():
    # 2 tokens but only 5 characters; and 1 long token. Each fails one half of the floor.
    assert "span_too_short" in rules(check(good(claims=[claim(span="रु. १")])))
    assert "span_too_short" in rules(check(good(claims=[claim(span="आवेदनफारमबुझाउनुपर्छ")])))
    # Exactly at the floor passes: 2 tokens, 8 characters.
    hits = [make_hit(1, "ab cdefg hij")]
    assert check(good(claims=[claim(text="x", span="ab cdefg")]), hits) == []


def _norm_in_chunk(span):
    return answer_mod._norm(span) in answer_mod._norm(HITS[0].text)


def test_span_may_cross_a_line_break_and_extra_spaces():
    # The chunk has a newline between the two sentences; models often flatten it.
    ans = good(claims=[claim(span="लाग्छ।  आवेदन   फारम")])
    assert check(ans) == []


def test_span_matches_across_digit_scripts():
    # Chunk has Devanagari digits; the model copied them as ASCII.
    assert check(good(claims=[claim(span="सेवा शुल्क रु. 1000 लाग्छ")])) == []


# ---------------------------------------------------------------- rule 5: numbers


def test_invented_fee_fails():
    ans = good(claims=[claim(text="सेवा शुल्क रु. 5000 लाग्छ")])
    assert "number_not_in_cited" in rules(check(ans))


def test_fee_matches_after_devanagari_normalisation():
    # Source says १०००; the answer says 1000 (and the reverse below).
    assert check(good(claims=[claim(text="Fee is Rs. 1000")])) == []


def test_ascii_digits_in_source_match_devanagari_digits_in_answer():
    hits = [make_hit(1, "Processing fee: Rs. 1500 per application.")]
    ans = good(claims=[claim(text="शुल्क रु. १५००", ids=(1,), span="Processing fee: Rs. 1500")])
    assert check(ans, hits) == []
    ans = good(claims=[claim(text="शुल्क रु. २५००", ids=(1,), span="Processing fee: Rs. 1500")])
    assert "number_not_in_cited" in rules(check(ans, hits))


def test_number_must_come_from_a_cited_chunk_not_any_chunk():
    # "2 प्रति" is in source 2 only; the claim cites source 1.
    ans = good(claims=[claim(text="फोटो 2 प्रति चाहिन्छ", ids=(1,))])
    assert "number_not_in_cited" in rules(check(ans))
    ans = good(claims=[claim(text="फोटो 2 प्रति चाहिन्छ", ids=(1, 2))])
    assert check(ans) == []


def test_number_is_a_whole_token_not_a_substring():
    # 10 is a prefix of 1000 but is a different amount.
    assert "number_not_in_cited" in rules(check(good(claims=[claim(text="शुल्क 10 रुपैयाँ")])))


def test_thousands_separator_is_not_a_different_number():
    assert check(good(claims=[claim(text="Fee is Rs. 1,000")])) == []


@pytest.mark.parametrize("written", ["१,००,०००", "100000", "1,00,000", "१००,०००", "100,000"])
def test_lakh_grouping_equals_plain_number(written):
    hits = [make_hit(1, "कुल रकम रु. १,००,००० तिर्नुपर्छ।")]
    ans = good(claims=[claim(text=f"रकम {written}", span="कुल रकम रु. १,००,००० तिर्नुपर्छ")])
    assert check(ans, hits) == []


def test_lakh_grouped_number_still_detects_a_different_amount():
    hits = [make_hit(1, "कुल रकम रु. १,००,००० तिर्नुपर्छ।")]
    ans = good(claims=[claim(text="रकम 1,50,000", span="कुल रकम रु. १,००,००० तिर्नुपर्छ")])
    assert "number_not_in_cited" in rules(check(ans, hits))


def test_normalised_lakh_numbers_are_one_token():
    assert answer_mod._numbers("१,००,०००") == answer_mod._numbers("100000") == {"100000"}


# ---------------------------------------------------------------- rule 6: language


@pytest.mark.parametrize("wrong", ["en", "rn", "", "NE"])
def test_wrong_language_value_fails(wrong):
    assert "wrong_language" in rules(check(good(language=wrong)))


def test_language_follows_the_label_passed_in():
    assert check(good(language="rn"), lang=QueryLanguage.RN) == []
    assert "wrong_language" in rules(check(good(language="ne"), lang="rn"))


# ---------------------------------------------------------------- q21 shape and policy


def test_q21_shape_unrelated_sources_force_abstain():
    # Water-tap connection question; none of the retrieved chunks is about it. A model that
    # answers anyway cannot find a span in them, so the policy refuses to serve.
    hits = [make_hit(1, "पासपोर्ट आवेदन फारम भर्नुपर्छ।"), make_hit(2, "कार्यालय समय बिहान १० बजे।")]
    guess = good(claims=[claim(text="धारा जडान गर्न वडा कार्यालय जानुहोस्", ids=(1,), span="धारा जडान गर्न वडा कार्यालय जानुहोस्")])
    d = decide(guess, hits, "ne")
    assert not d.serve and d.answer is None and "span_not_in_cited" in rules(d.problems)


def test_any_single_problem_means_abstain():
    d = decide(good(language="en"), HITS, "ne")
    assert not d.serve and d.answer is None


# ---------------------------------------------------------------- score invariance


def test_verdict_ignores_hit_scores():
    # 014b: the true negative scored 0.5476, above an answerable question's 0.5401, so
    # abstention must be a consequence of grounding, not of a number.
    cases = [
        good(),
        good(claims=[claim(span="not anywhere")]),
        good(claims=[claim(text="Rs. 9999")]),
        good(abstained=True, claims=[], abstain_reason="no source"),
    ]
    verdicts = []
    for forced in (0.0, 1.0):
        hits = [dataclasses.replace(h, score=forced) for h in HITS]
        verdicts.append([(decide(c, hits, "ne").serve, check(c, hits)) for c in cases])
    assert verdicts[0] == verdicts[1]
    # And the cases genuinely differ from each other, so the equality above is not vacuous.
    assert [v[0] for v in verdicts[0]] == [True, False, False, False]


def test_answer_module_never_reads_the_score_field():
    src = Path(answer_mod.__file__).read_text(encoding="utf-8")
    assert ".score" not in src


# ---------------------------------------------------------------- parsing


def test_parse_plain_json():
    assert parse_answer(json.dumps(good()))["language"] == "ne"


def test_parse_fenced_json_block():
    raw = "```json\n" + json.dumps(good(), ensure_ascii=False) + "\n```"
    assert parse_answer(raw) == good()


def test_parse_bare_fence_without_language_tag():
    assert parse_answer("```\n{\"a\": 1}\n```") == {"a": 1}


@pytest.mark.parametrize("raw", ["", "not json", '{"abstained": ', "[1, 2]", '"text"', "null"])
def test_malformed_output_raises_typed_error(raw):
    with pytest.raises(AnswerParseError):
        parse_answer(raw)


def test_decide_answer_abstains_on_garbage():
    d = decide_answer("Sure! The fee is 500.", HITS, "ne")
    assert not d.serve and rules(d.problems) == {"unparseable"}


def test_decide_answer_end_to_end_serves():
    d = decide_answer("```json\n" + json.dumps(good(), ensure_ascii=False) + "\n```", HITS, "ne")
    assert d.serve


# ---------------------------------------------------------------- prompt


def test_prompt_comes_from_the_versioned_file():
    assert PROMPT_PATH.name == "answer_v1.md" and PROMPT_PATH.exists()
    assert answer_mod.PROMPT_VERSION == "answer_v1"


def test_prompt_numbers_sources_and_carries_dates_and_ocr_flag():
    hits = [make_hit(7, "पहिलो पाठ"), make_hit(8, "दोस्रो पाठ", is_ocr=True)]
    p = build_prompt("कति शुल्क लाग्छ?", hits, "ne")
    assert "[Source 1]" in p and "[Source 2]" in p and "[Source 3]" not in p
    assert "crawl_date: 2026-10-01" in p
    assert "is_ocr: true" in p and "is_ocr: false" in p
    assert "title: Sample page 7" in p and "office_name: नमुना कार्यालय" in p
    assert "पहिलो पाठ" in p and "दोस्रो पाठ" in p
    assert "कति शुल्क लाग्छ?" in p
    assert "{{" not in p.replace('{"abstained"', "")  # every placeholder was filled


def test_prompt_labels_each_source_with_its_list_position():
    # 016b resolves a citation as hits[id-1]; the prompt must label hit k as id k.
    hits = [make_hit(70, "first"), make_hit(80, "second"), make_hit(90, "third")]
    p = build_prompt("q", hits, "en")
    for n, title in [(1, "Sample page 70"), (2, "Sample page 80"), (3, "Sample page 90")]:
        assert f"[Source {n}]\nid: {n}\ntitle: {title}\n" in p


def test_prompt_states_the_rules_and_verbatim_span_requirement():
    p = build_prompt("q", HITS, "ne")
    assert "ONLY from the numbered SOURCES" in p
    assert "VERBATIM" in p
    assert "Abstain" in p
    assert "No partial answers" in p
    assert "Do not number your claims" in p
    assert "escape it correctly for JSON" in p
    assert "SHAPE" in p


@pytest.mark.parametrize("lang", ["ne", "rn"])
def test_nepali_prompts_have_a_devanagari_example_and_no_english_one(lang):
    p = build_prompt("q", HITS, lang)
    assert "वडा कार्यालयमा बुझाउनुपर्छ" in p
    assert "submitted at the ward office" not in p
    assert "No source covers this question" not in p


def test_english_prompt_has_the_english_example_only():
    p = build_prompt("q", HITS, "en")
    assert "submitted at the ward office" in p
    assert "वडा कार्यालयमा बुझाउनुपर्छ" not in p
    assert "EXAMPLE" not in p  # block markers never reach the model


def test_example_spans_satisfy_the_span_floor():
    # An example that its own validator would reject would teach the model to fail.
    for text in ("वडा कार्यालयमा बुझाउनुपर्छ", "submitted at the ward office"):
        n = answer_mod._norm(text)
        assert len(n.split()) >= answer_mod.MIN_SPAN_TOKENS and len(n) >= answer_mod.MIN_SPAN_CHARS


@pytest.mark.parametrize(
    "lang, must_contain",
    [("ne", "Nepali (Devanagari script)"), ("rn", "do NOT use Latin letters"), ("en", "English")],
)
def test_prompt_language_instruction(lang, must_contain):
    p = build_prompt("q", HITS, lang)
    assert must_contain in p
    assert f'exactly "{lang}"' in p


def test_romanized_question_is_answered_in_devanagari_per_decision():
    assert "Devanagari" in build_prompt("passport kasari banaune", HITS, QueryLanguage.RN)


def test_prompt_does_not_leak_scores_or_urls():
    p = build_prompt("q", [make_hit(1, "text", score=0.987654)], "en")
    assert "0.987654" not in p and "example.invalid" not in p


def test_placeholder_text_inside_a_question_is_not_expanded():
    p = build_prompt("{{SOURCES}}", HITS, "en")
    assert p.count("[Source 1]") == 1
