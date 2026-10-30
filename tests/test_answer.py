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
    _numbers_without_ordinals,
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


# The default claim asserts the number its span contains: since 016c rule 7a a span may not
# carry numbers the claim does not assert.
def claim(text="सेवा शुल्क रु. १००० लाग्छ", ids=(1,), span="सेवा शुल्क रु. १००० लाग्छ"):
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


@pytest.mark.parametrize("span", ["।", "प", "फा", "सेवा"])
def test_trivial_span_that_is_a_real_substring_is_rejected(span):
    # Each of these IS a substring of chunk 1, so before the floor they proved nothing yet passed.
    assert _norm_in_chunk(span)
    assert "span_too_short" in rules(check(good(claims=[claim(span=span)])))


def test_span_floor_is_structural_not_a_character_count():
    # 016c replaced MIN_SPAN_CHARS: 2+ tokens with at least one letter/digit is enough, however
    # short in characters. "रु. १" (2 tokens, 5 chars) used to be rejected by the char cliff.
    assert not hasattr(answer_mod, "MIN_SPAN_CHARS")
    assert check(good(claims=[claim(text="रु. १", span="रु. १")]), [make_hit(1, "रु. १ लाग्छ")]) == []
    assert check(good(claims=[claim(text="x", span="ab cd")]), [make_hit(1, "ab cd ef")]) == []
    # The 7-char "रू. ५००" vs 8-char "रु. १०००" cliff is gone: both are judged the same way.
    hits = [make_hit(1, "शुल्क रू. ५०० र रु. १००० हो")]
    for text, span in [("रू. ५००", "रू. ५००"), ("रु. १०००", "रु. १०००")]:
        assert check(good(claims=[claim(text=text, span=span)]), hits) == []


def test_span_floor_still_needs_two_tokens():
    # One long token is still one token: it is a single word, not evidence of a sentence.
    assert "span_too_short" in rules(check(good(claims=[claim(span="आवेदनफारमबुझाउनुपर्छ")])))


@pytest.mark.parametrize("span", ["। ।", "- -", "... ।", ", ."])
def test_span_of_pure_punctuation_is_rejected_even_with_two_tokens(span):
    hits = [make_hit(1, "क ख । । ग - - घ ... । ङ , . च")]
    assert "span_too_short" in rules(check(good(claims=[claim(text="x", span=span)]), hits))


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
    # Citing source 2 makes the number legitimate; the span must now come from it too (rule 7a
    # would reject source 1's span, which carries 1000, a number this claim does not assert).
    ans = good(claims=[claim(text="फोटो 2 प्रति चाहिन्छ", ids=(1, 2), span="फोटो २ प्रति र परिचयपत्र")])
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


# ---------------------------------------------------------------- rule 7: pairing (016c pass B)

# Real crawled text from https://immigration.gov.np/visa-information (chunk_index 1), copied
# exactly: a fee table is the case rules 4 and 5 cannot judge, because it contains every number.
VISA_TABLE_CHUNK = (
    "If you obtained a visa from a Nepalese Diplomatic Mission, you must enter Nepal within six "
    "months of the visa issue date. Your total stay is counted from the day you enter Nepal.\n"
    "On-Arrival Visa Fees\n15 Days\n$30\nUSD\n30 Days\n$50\n90 Days\n$125\n"
    "3-Step On-Arrival Process"
)
TABLE_SPAN = "15 Days\n$30\nUSD\n30 Days\n$50\n90 Days\n$125"
VISA_HITS = [make_hit(1, VISA_TABLE_CHUNK)]


def check_visa(text, span=TABLE_SPAN):
    return check(good(claims=[claim(text=text, ids=(1,), span=span)]), VISA_HITS, "ne")


def test_visa_fixture_table_is_inside_the_chunk():
    assert answer_mod._norm(TABLE_SPAN) in answer_mod._norm(VISA_TABLE_CHUNK)


def test_true_three_pairing_claim_is_now_rejected_as_unverifiable():
    # Deliberate cost (developer, 2026-10-21): this claim is TRUE and used to be served (q14).
    # Three numbers means several pairings this validator cannot verify, so it abstains.
    got = rules(check_visa("$30 for 15 days, $50 for 30 days, and $125 for 90 days"))
    assert "too_many_numbers" in got


def test_swapped_table_claim_is_rejected():
    assert rules(check_visa("$125 for 15 days, $50 for 30 days, and $30 for 90 days"))


def test_wrong_pairing_of_two_real_numbers_is_rejected_by_span_tightness():
    got = rules(check_visa("The tourist visa fee is $30 for 90 days"))
    assert "span_has_unasserted_numbers" in got


# ---- 017o: rule 7a ignores LIST ORDINALS in the span (and nothing else)


def check_span(text, span, source):
    ans = good(claims=[claim(text=text, span=span)])
    return validate_grounding(ans, [make_hit(1, source)], QueryLanguage.NE)


STEPS = "राहदानी आवेदन दर्ता गर्न १. फाराम रुजू गर्ने २. राजस्व भुक्तानी गर्ने ३. फोटो खिच्ने"


def test_passport_step_span_with_ordinals_passes_7a():
    span = "१. फाराम रुजू गर्ने २. राजस्व भुक्तानी गर्ने"
    got = rules(check_span("फाराम रुजू गर्नुपर्छ र राजस्व भुक्तानी गर्नुपर्छ", span, STEPS))
    assert "span_has_unasserted_numbers" not in got


@pytest.mark.parametrize("span", ["1) form submit 2) pay fee", "(1) form submit (2) pay fee", "1. form submit 2. pay fee"])
def test_ascii_and_wrapped_ordinals_pass_7a(span):
    src = "Steps: 1) form submit 2) pay fee (1) form submit (2) pay fee 1. form submit 2. pay fee"
    assert "span_has_unasserted_numbers" not in rules(check_span("form submit then pay fee", span, src))


FEE_ROW = "१. नयाँ (New)/ नवीकरण (Renew) ३४ रु. १२,०००/- ६६ रु. २०,०००/-"


def test_ordinal_ignored_but_fee_row_numbers_still_enforced():
    got = check_span("नयाँ ३४ रु. १२,०००", FEE_ROW, FEE_ROW)
    msgs = [p.detail for p in got if p.rule == "span_has_unasserted_numbers"]
    assert len(msgs) == 2 and any("66" in m for m in msgs) and any("20000" in m for m in msgs)
    assert not any("number 1 " in m for m in msgs)  # the ordinal "१." is the only thing ignored


@pytest.mark.parametrize(
    "span",
    [
        "शुल्क रु. १२,०००/- लाग्छ",       # amount
        "दर 1.5 प्रतिशत हुन्छ",           # decimal
        "शुल्क ५.०० रुपैयाँ हो",           # decimal then letters
        "मिति २०७७।१२।०२ देखि लागू",       # date
        "दफा ११(४) बमोजिम गर्ने",          # digit glued to the left
        "शुल्क ३४ रु. तिर्ने",             # number + space + letter, but no "." / ")"
        "कुल रु. १२. ",                    # "." then nothing
    ],
)
def test_non_ordinals_are_still_enforced_by_7a(span):
    # The claim asserts none of the span's numbers, so each must be reported.
    assert "span_has_unasserted_numbers" in rules(check_span("यो सेवा उपलब्ध छ", span, span))


@pytest.mark.parametrize(
    "span, number",
    [
        ("अवधि ७. दिन", "7"),
        ("(२) दिनभित्र", "2"),          # at span start but followed by a unit word
        ("सात (७) दिनभित्र", "7"),
        ("शुल्क ५) रुपैयाँ", "5"),
        ("15. Days", "15"),
        ("७. दिनभित्रमा", "7"),
        ("७. दिनसम्म", "7"),
        ("७. दिनहरु", "7"),
        ("७. हप्तामा", "7"),
        ("७. वर्षसम्म", "7"),
        ("७. घण्टाभित्र", "7"),
        ("७. कार्यदिन भित्र", "7"),
        ("7. din ma", "7"),
        ("रु. 10. दिन", "10"),
        ("दिन 7) बाट", "7"),
        ("आवेदन १. फाराम ४. भुक्तानी", "1"),  # mid-span, non-consecutive: not a sequence
        ("आवेदन १. फाराम ४. भुक्तानी", "4"),
    ],
)
def test_quantities_shaped_like_ordinals_are_kept(span, number):
    assert number in _numbers_without_ordinals(span)


@pytest.mark.parametrize(
    "span, ignored",
    [
        ("१. फाराम रुजू गर्ने", "1"),
        ("(३) आवेदन", "3"),
        ("राहदानी आवेदन दर्ता गर्न १. फाराम रुजू गर्ने २. राजस्व भुक्तानी गर्ने", "1"),
        ("राहदानी आवेदन दर्ता गर्न १. फाराम रुजू गर्ने २. राजस्व भुक्तानी गर्ने", "2"),
        ("steps 2. form 3. pay", "3"),
    ],
)
def test_real_list_ordinals_are_ignored(span, ignored):
    assert ignored not in _numbers_without_ordinals(span)


def test_leading_ordinal_ignored_but_fee_numbers_kept():
    got = _numbers_without_ordinals("१. नयाँ ३४ रु. १२,०००/-")
    assert got == {"34", "12000"}


def test_invented_number_is_still_rejected():
    assert "number_not_in_cited" in rules(check_visa("The tourist visa fee is $47 for 15 days"))


def test_split_claim_with_tight_span_is_accepted():
    assert check_visa("15 days costs $30", span="15 Days\n$30") == []


def test_split_claim_with_wrong_value_is_rejected():
    got = rules(check_visa("15 days costs $125", span="15 Days\n$30"))
    assert "span_has_unasserted_numbers" in got


def test_wrong_value_with_whole_table_span_is_rejected():
    got = rules(check_visa("15 days costs $125"))
    assert "span_has_unasserted_numbers" in got


def test_two_numbers_in_one_claim_are_allowed():
    # 3 or more distinct numbers are rejected, so at most 2 are allowed: one pairing is fine.
    assert check_visa("15 days costs $30", span="15 Days\n$30") == []
    assert "too_many_numbers" not in rules(check_visa("15 days costs $30"))


def test_numbers_helper_does_not_double_count_a_repeat():
    # Original intent, pinned on the helper: the SET of numbers has one 50, not two.
    assert answer_mod._numbers("Fee 50 for 50 days") == {"50"}
    assert answer_mod._number_list("Fee 50 for 50 days") == ["50", "50"]


def test_repeating_a_number_in_a_claim_is_rejected_as_ambiguous():
    hits = [make_hit(1, "Fee 50 for 50 days only")]
    ans = good(claims=[claim(text="Fee 50 for 50 days", span="Fee 50 for 50 days")])
    assert "ambiguous_number_reuse" in rules(check(ans, hits))


def test_label_reused_as_value_is_rejected_rule_7c():
    # The evasion: "30 days costs $30" has the same numbers as the span, yet the real table
    # says 30 days costs $50 and 15 days costs $30.
    got = rules(check_visa("30 days costs $30", span="$30\nUSD\n30 Days"))
    assert "ambiguous_number_reuse" in got


# ---------------------------------------------------------------- rule 7d: numbers in words


def test_number_word_not_in_span_is_rejected_rule_7d():
    # Without 7d this passed: "चौतिस" (34) is invisible to every digit rule, so the wrong
    # pairing "34 pages costs 20,000" got through.
    hits = [make_hit(1, "रु. २०,०००/- ३४ ६६")]
    ans = good(claims=[claim(text="चौतिस पृष्ठको रू. २०,०००", span="रु. २०,०००/-")])
    assert "number_in_words" in rules(check(ans, hits))


def test_number_word_copied_from_span_is_fine():
    hits = [make_hit(1, "फोटो दुई प्रति चाहिन्छ")]
    ans = good(claims=[claim(text="फोटो दुई प्रति चाहिन्छ", span="फोटो दुई प्रति")])
    assert "number_in_words" not in rules(check(ans, hits))


def test_chha_as_a_verb_is_not_a_number_word():
    hits = [make_hit(1, "कार्यालय खुला छ")]
    ans = good(claims=[claim(text="कार्यालय खुला छ", span="कार्यालय खुला छ")])
    assert check(ans, hits) == []


def test_q03_claim_zero_from_017i_flags_both_words():
    text = "नयाँ वा नवीकरण राहदानीको लागि चौतिस पृष्ठको रू. १२,०००/- र छैसट्टी पृष्ठको रू. २०,०००/- दस्तुर लाग्छ।"
    span = "नयाँ (New)/ नवीकरण (Renew) ३४ रु. १२,०००/- ६६ रु. २०,०००/-"
    hits = [make_hit(1, span)]
    problems = [p for p in check(good(claims=[claim(text=text, span=span)]), hits) if p.rule == "number_in_words"]
    assert len(problems) == 2
    joined = " ".join(p.detail for p in problems)
    # The detail shows the words as the claim wrote them, not the detection fold.
    assert "'चौतिस'" in joined and "'छैसट्टी'" in joined
    assert "छैसट्टि'" not in joined


def test_satra_session_is_not_a_number_word():
    hits = [make_hit(1, "शैक्षिक सत्र सुरु भएपछि आवेदन दिनुपर्छ")]
    ans = good(claims=[claim(text="शैक्षिक सत्र सुरु भएपछि आवेदन दिनुपर्छ", span="सुरु भएपछि आवेदन दिनुपर्छ")])
    assert "number_in_words" not in rules(check(ans, hits))


def test_spelling_variant_number_word_is_rejected():
    hits = [make_hit(1, "रु. २०,०००/- ३४")]
    ans = good(claims=[claim(text="चौँतीस पृष्ठको रू. २०,०००", span="रु. २०,०००/-")])
    assert "number_in_words" in rules(check(ans, hits))


def test_both_spellings_of_forty_are_detected():
    for word in ("चालीस", "चालिस"):
        hits = [make_hit(1, "रु. १०")]
        ans = good(claims=[claim(text=f"{word} दिन रु. १०", span="रु. १०")])
        assert "number_in_words" in rules(check(ans, hits)), word


def test_same_number_word_in_two_spellings_counts_as_copied():
    hits = [make_hit(1, "चौँतीस पृष्ठ रु. १०")]
    ans = good(claims=[claim(text="चौतिस पृष्ठ रु. १०", span="चौँतीस पृष्ठ रु. १०")])
    assert "number_in_words" not in rules(check(ans, hits))


def test_blind_spot_is_caught_only_by_rule_7d():
    # Shows 7d is the only guard: the wrong pairing "34 pages costs 20,000" (the span has only
    # the fee) trips no other rule, so every problem returned here is number_in_words.
    hits = [make_hit(1, "रु. २०,०००/- ३४ ६६")]
    ans = good(claims=[claim(text="चौतिस पृष्ठको रू. २०,०००", span="रु. २०,०००/-")])
    got = rules(check(ans, hits))
    assert got and set(got) == {"number_in_words"}


def test_english_hyphenated_number_word_is_rejected():
    hits = [make_hit(1, "Passport 34 pages costs 12000")]
    ans = good(language="en", claims=[claim(text="thirty-four pages", span="Passport 34 pages")])
    got = [p for p in check(ans, hits, lang="en") if p.rule == "number_in_words"]
    assert len(got) == 2  # "thirty" and "four" are both number words


def test_number_word_matched_after_ba_va_fold():
    # "नब्बे" (90) contains ब, which _norm rewrites to व. The word list is built through _norm
    # too, so the normalised word must still be in the set and be flagged in a claim.
    assert answer_mod._norm("नब्बे") in answer_mod.NUMBER_WORDS
    hits = [make_hit(1, "रु. १०")]
    ans = good(claims=[claim(text="नब्बे दिन रु. १०", span="रु. १०")])
    assert "number_in_words" in rules(check(ans, hits))


# ---------------------------------------------------------------- ब/व orthography (016c pass D)


def test_ba_va_fold_lives_in_norm_not_in_the_shared_normaliser():
    from rag.normalise import normalise_for_search

    # Stored text_search rows were built without the fold; changing this would desync them.
    assert normalise_for_search("ब्यक्तिगत") == "ब्यक्तिगत"
    assert answer_mod._norm("ब्यक्तिगत") == answer_mod._norm("व्यक्तिगत")


def test_span_with_standard_spelling_matches_chunk_with_variant_spelling():
    hits = [make_hit(1, "ब्यक्तिगत विवरण रु. १०० बुझाउनुपर्छ")]
    ans = good(claims=[claim(text="रु. 100", span="व्यक्तिगत विवरण रु. 100")])
    assert check(ans, hits) == []


def test_span_with_variant_spelling_matches_chunk_with_standard_spelling():
    hits = [make_hit(1, "व्यक्तिगत विवरण रु. १०० बुझाउनुपर्छ")]
    ans = good(claims=[claim(text="रु. 100", span="ब्यक्तिगत विवरण रु. 100")])
    assert check(ans, hits) == []


def test_ba_va_fold_does_not_weaken_the_number_rules():
    hits = [make_hit(1, "ब्यक्तिगत विवरण रु. १०० बुझाउनुपर्छ")]
    ans = good(claims=[claim(text="रु. 500", span="व्यक्तिगत विवरण रु. 100")])
    assert {"number_not_in_cited", "span_has_unasserted_numbers"} <= rules(check(ans, hits))
    assert answer_mod._numbers("बन १००") == answer_mod._numbers("वन 100") == {"100"}


def test_ba_va_fold_is_deliberately_permissive():
    # The documented trade-off: बन and वन ("forest") become the same string.
    assert answer_mod._norm("बन") == answer_mod._norm("वन")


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
    assert PROMPT_PATH.name == "answer_v2.md" and PROMPT_PATH.exists()
    assert answer_mod.PROMPT_VERSION == "answer_v2"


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
        assert len(n.split()) >= answer_mod.MIN_SPAN_TOKENS and any(c.isalnum() for c in n)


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


# ---------------------------------------------------------------- prompt versions (017k-1)


def test_v1_prompt_is_unchanged_by_version_selection():
    # Render the v1 file by hand the same way the old code did and compare byte for byte.
    hits = [make_hit(7, "पहिलो पाठ")]
    default = build_prompt("कति शुल्क लाग्छ?", hits, "ne")
    v1 = build_prompt("कति शुल्क लाग्छ?", hits, "ne", "answer_v1")
    # Since 017k-2 the default is v2; v1 must still render when chosen explicitly (rollback).
    assert default == build_prompt("कति शुल्क लाग्छ?", hits, "ne", "answer_v2")
    assert default != v1
    assert "Do not number your claims or steps" in v1 and "5a." not in v1
    assert "5a. One claim states one fact." in default
    raw = (Path(answer_mod.__file__).parent / "prompts" / "answer_v1.md").read_text(encoding="utf-8")
    assert "Put steps in separate claims in order, without numbering them." in raw


@pytest.mark.parametrize("lang", ["ne", "rn", "en"])
def test_v2_prompt_renders_with_all_placeholders_filled(lang):
    p = build_prompt("कति शुल्क लाग्छ?", [make_hit(7, "पहिलो पाठ")], lang, "answer_v2")
    assert "5a. One claim states one fact." in p
    assert "# Number format example" in p and "क सेवा ३ दिन रु. १००/-" in p
    assert "{{" not in p and "पहिलो पाठ" in p


# ---------------------------------------------------------------- answer_v3 (017p)


@pytest.mark.parametrize("lang", ["ne", "rn", "en"])
def test_v3_prompt_renders_with_all_placeholders_filled(lang):
    p = build_prompt("कति शुल्क लाग्छ?", [make_hit(7, "पहिलो पाठ")], lang, "answer_v3")
    assert "{{" not in p and "पहिलो पाठ" in p and "EXAMPLE" not in p
    assert "3. Partial coverage." in p


def test_default_prompt_is_still_v2_and_v3_is_opt_in():
    assert answer_mod.PROMPT_VERSION == "answer_v2"
    assert "answer_v3" in answer_mod.PROMPT_VERSIONS
    hits = [make_hit(7, "पहिलो पाठ")]
    assert build_prompt("q", hits, "ne") == build_prompt("q", hits, "ne", "answer_v2")
    assert build_prompt("q", hits, "ne", "answer_v3") != build_prompt("q", hits, "ne", "answer_v2")


def test_v3_differs_from_v2_only_in_rule_3_rule_5_and_the_example_addition():
    import difflib

    d = answer_mod.PROMPTS_DIR
    v2 = (d / "answer_v2.md").read_text(encoding="utf-8").splitlines()
    v3 = (d / "answer_v3.md").read_text(encoding="utf-8").splitlines()
    removed, added = [], []
    for line in difflib.unified_diff(v2, v3, lineterm="", n=0):
        if line.startswith(("---", "+++", "@@")):
            continue
        (removed if line.startswith("-") else added).append(line[1:])
    # Exactly rules 3 and 5 are replaced.
    assert len(removed) == 2
    assert removed[0].startswith("3. No partial answers.")
    assert removed[1].startswith("5. Write every number as digits, copied exactly")
    # Replacements plus the English example (a blank line, the intro line, a blank line, the claim).
    non_blank = [a for a in added if a.strip()]
    assert non_blank[0].startswith("3. Partial coverage.")
    assert non_blank[1].startswith("5. Write every number as digits, in Devanagari or Western")
    extra = non_blank[2:]
    assert extra[0] == "In an English answer the same row becomes:"
    assert extra[1].startswith('{"text": "Service क costs Rs 100 if taken in 3 days."')
    assert len(extra) == 2
    assert len(added) == 2 + len(extra) + 2  # two rules, the example, two blank separator lines


def test_unknown_prompt_version_is_rejected():
    with pytest.raises(ValueError):
        build_prompt("q", [make_hit(1, "x")], "ne", "answer_v9")
    with pytest.raises(ValueError):
        build_prompt("q", [make_hit(1, "x")], "ne", "../answer_v1")
