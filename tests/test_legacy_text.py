"""Tests for the Preeti detector and converter. Every fixture is a literal string (no gov files)."""

from __future__ import annotations

import pytest

from processing.legacy_text import (
    detect_preeti,
    find_illegal_signs,
    preeti_to_unicode,
    repair_transposed_signs,
)

LINE_TITLE = "/fxbfgL -klxnf] ;+zf]wg_ lgb]{lzsf, @)&!"
LINE_BODY = "/fxbfgL lgb]{lzsf, @)^& df ;fdoLs ;+zf]wg ug'{ k/]sf]n] g]kfn ;/sf/n] ]"
LINE_CLAUSE = "!= ;+lIfKt gfd / k|f/De M -!_ o"
WRONG_UNICODE = ["नपे ाल सरकार", "राहदानी ननयमावली, २०७७"]  # step 008b: real Devanagari, wrong
JUNK_SCAN = "ilqrf,ffirfirRrfr"  # step 009


def convert(text: str) -> dict:
    return preeti_to_unicode(text, assume_preeti=True)


def test_title_line_converts_exactly():
    result = preeti_to_unicode(LINE_TITLE)
    assert result["text"] == "राहदानी (पहिलो संशोधन) निर्देशिका, २०७१"
    assert result["converted"] is True
    assert result["unmapped"] == {}


@pytest.mark.parametrize(
    ("line", "words"),
    [
        (LINE_BODY, ["राहदानी", "निर्देशिका", "२०६७", "संशोधन", "नेपाल", "सरकार"]),
        (LINE_CLAUSE, ["संक्षिप्त", "नाम", "प्रारम्भ", "(१)"]),
    ],
)
def test_other_lines_contain_expected_words(line, words):
    text = preeti_to_unicode(line)["text"]
    for word in words:
        assert word in text


def test_short_i_moves_after_its_consonant():
    # Typed "lg" (ि then न); Unicode wants न then ि.
    assert convert("lg")["text"] == "नि"


def test_reph_moves_before_its_consonant_cluster():
    # Stream is ि न द े र् ि श क ा; the answer has र् before द, not after े.
    assert convert("lgb]{lzsf")["text"] == "निर्देशिका"
    # Reph after a plain consonant + sign: गनु + reph -> गर्नु.
    assert convert("ug'{")["text"] == "गर्नु"


def test_digits_and_nfc():
    assert convert("@)&!")["text"] == "२०७१"
    result = convert("-!_")
    assert result["text"] == "(१)"


def test_sequences_beat_single_keys():
    assert convert("f]")["text"] == "ो"  # not ा + े
    assert convert("O{")["text"] == "ई"  # not इ + reph


def test_unknown_keys_are_left_and_counted_not_guessed():
    result = convert("gQ")
    assert result["text"] == "नQ"  # Q is deliberately unmapped
    assert result["unmapped"] == {"Q": 1}


def test_unplaceable_signs_are_counted():
    result = convert("l ")  # a ि with no consonant after it
    assert result["unmapped"] == {"l(unplaced)": 1}


@pytest.mark.parametrize(
    "text",
    [
        "राहदानी (पहिलो संशोधन) निर्देशिका, २०७१",
        "Passport fee is NPR 5,000. See [1] and the office list.",
        "Hello world.",
        "",
    ],
)
def test_correct_text_passes_through_byte_identical(text):
    result = preeti_to_unicode(text)
    assert result["text"] == text
    assert result["converted"] is False
    assert result["unmapped"] == {}
    assert result["skipped_lines"] == [] and result["skipped_tokens"] == []


def test_idempotent_over_its_own_output():
    once = preeti_to_unicode(LINE_BODY)["text"]
    assert preeti_to_unicode(once)["text"] == once
    assert preeti_to_unicode(once)["converted"] is False


def test_detector_fires_on_preeti():
    verdict = detect_preeti(LINE_TITLE)
    assert verdict["is_preeti"] is True
    assert verdict["reasons"] == ["preeti_text_shape"]


def test_font_name_with_subset_prefix_is_recorded():
    verdict = detect_preeti(LINE_TITLE, ["EYMCQG+Preeti", "Helvetica"])
    assert verdict["reasons"] == ["preeti_font", "preeti_text_shape"]


@pytest.mark.parametrize("text", [*WRONG_UNICODE, JUNK_SCAN])
def test_detector_stays_silent_on_other_problems(text):
    assert detect_preeti(text)["is_preeti"] is False
    # Even a Preeti-named font must not make real Devanagari or junk look converted.
    assert preeti_to_unicode(text, font_names=["ABCDEF+Preeti"])["converted"] is False


def test_font_alone_does_not_trigger_conversion():
    verdict = detect_preeti("नपे ाल सरकार", ["ABCDEF+Preeti"])
    assert verdict["reasons"] == ["preeti_font"]
    assert verdict["is_preeti"] is False


def test_km_ligature_is_pha():
    # k alone is प; the pair "km" is फ (दफा, not दपफा).
    assert convert("bkmf")["text"] == "दफा"
    assert convert("kmf/fd")["text"] == "फाराम"
    assert convert("pkbkmf")["text"] == "उपदफा"


def test_preeti_double_quotes():
    result = convert("æ/fxbfgLÆ")
    assert result["text"] == "“राहदानी”"
    assert result["unmapped"] == {}


def test_english_contact_line_is_left_alone_and_reported():
    contact = "Contact: info@dop.gov.np www.dop.gov.np Tel 01-4211290"
    doc = LINE_TITLE + "\n" + contact
    result = preeti_to_unicode(doc)
    assert result["converted"] is True
    lines = result["text"].split("\n")
    assert lines[0] == "राहदानी (पहिलो संशोधन) निर्देशिका, २०७१"
    assert lines[1] == contact  # byte-identical
    assert result["skipped_lines"] == [{"line": 1, "text": contact}]


def test_protected_tokens_survive_on_a_converted_line():
    line = LINE_BODY + " info@dop.gov.np www.dop.gov.np 01-4211290"
    result = preeti_to_unicode(line)
    assert result["text"].endswith(" info@dop.gov.np www.dop.gov.np 01-4211290")
    assert result["skipped_tokens"] == ["info@dop.gov.np", "www.dop.gov.np", "01-4211290"]
    assert "निर्देशिका" in result["text"]


def test_preeti_year_with_at_sign_is_not_an_email():
    assert convert("@)&!")["skipped_tokens"] == []


def test_short_preeti_line_without_evidence_is_left_unconverted():
    doc = LINE_TITLE + "\ndf gf]"  # real Preeti, but no signature key on the second line
    result = preeti_to_unicode(doc)
    assert result["text"].split("\n")[1] == "df gf]"
    assert result["skipped_lines"] == [{"line": 1, "text": "df gf]"}]


def test_assume_preeti_is_loud_and_not_idempotent():
    once = convert("-!_")
    assert once["text"] == "(१)"
    assert once["forced"] is True
    # Converting the converter's own output again corrupts it. This documents the danger.
    assert convert(once["text"])["text"] == "९१०"
    assert preeti_to_unicode("Hello world.")["forced"] is False


def test_holes_include_untouched_ascii_but_not_devanagari():
    result = convert("g> नेपाल")
    assert result["unmapped"] == {">": 1}


def test_private_use_input_is_not_taken_for_a_sign():
    result = convert("g")
    assert result["text"] == "न"
    assert result["unmapped"] == {"": 1}


def test_one_or_two_ascii_digits_are_preeti_keys_not_numbers():
    # "5" is छ in Preeti; only 3+ digit tokens count as real numbers.
    result = convert("5")
    assert result["text"] == "छ"
    assert result["skipped_tokens"] == []
    assert convert("2077/04/26")["skipped_tokens"] == ["2077/04/26"]


@pytest.mark.parametrize(
    "line",
    [
        "Home | About | Contact | Sitemap",
        "Contact Office; Kathmandu; Nepal",
        "Version 3.0 [draft]",
        "DOP-Form-7 | Rev 2",
    ],
)
def test_english_lines_with_layout_symbols_are_not_converted(line):
    # A realistic page: several Preeti lines, then an English footer.
    doc = f"{LINE_TITLE}\n{LINE_BODY}\n{LINE_CLAUSE}\n{line}"
    result = preeti_to_unicode(doc)
    assert result["converted"] is True
    assert result["text"].split("\n")[3] == line
    assert result["skipped_lines"] == [{"line": 3, "text": line}]
    assert detect_preeti(line)["is_preeti"] is False


def test_standalone_pipe_is_not_a_signature_key():
    assert detect_preeti("gfd gfd gfd | gfd")["signature_share"] == 0.0


def test_ambiguous_digit_tokens_are_converted_but_reported():
    for token, expected in (("08", "णड"), ("35", "घछ")):
        result = convert(token)
        assert result["text"] == expected
        assert result["ambiguous_digit_tokens"] == [token]
    assert convert("@)&!")["ambiguous_digit_tokens"] == []


def test_strip_subset_prefix():
    from processing.extract_docs import strip_subset_prefix

    assert strip_subset_prefix("EYMCQG+Preeti") == "Preeti"
    assert strip_subset_prefix("Preeti") == "Preeti"


@pytest.mark.parametrize(
    "line",
    [
        "Form-7 | Form-8 | Form-9; Annex-1",
        "Non-Resident Nepali; Pre-approved Re-issue",
    ],
)
def test_hyphenated_english_lines_are_not_converted(line):
    assert detect_preeti(line)["is_preeti"] is False
    assert detect_preeti(line)["english_like_share"] >= 0.5


def test_preeti_hyphen_and_apostrophe_are_not_english():
    # Preeti's - and ' are glued to Preeti keys, so these must not look like "Form-7".
    assert detect_preeti("-klxnf] ug'{kbf{ afa' ;+zf]wg_")["english_like_share"] == 0.0


def test_mixed_digit_tokens_are_reported_as_ambiguous():
    result = convert("Rs.50 5%")
    assert result["digit_bearing_tokens"] == ["Rs.50", "5%"]
    assert result["ambiguous_digit_tokens"] == []  # not entirely digits


def test_ambiguous_tokens_are_all_digit_only_in_a_realistic_line():
    # Literal fixture in the style of the real document: "5" (छ) and "/2" plus ordinary words.
    result = convert("k|df0fkq ;Sg]5 5 /2 g]kfnL")
    assert result["ambiguous_digit_tokens"] == ["5", "/2"]
    assert "k|df0fkq" in result["digit_bearing_tokens"]


# ---------------------------------------------------------------------------------------------
# Step 008e: repairing glyphs the PDF extraction emitted in the wrong order. Every fixture below
# is a literal slice of the real Passport Directives text layer (no files are read).
# ---------------------------------------------------------------------------------------------


def repaired(source: str) -> str:
    """Repair the Preeti source, then convert it: what preeti_apply does, minus the gates."""
    return convert(repair_transposed_signs(source)["text"])["text"]


@pytest.mark.parametrize(
    ("scrambled", "repaired_source", "expected"),
    [
        # "gk]" is the transposed "g]k"; the extractor also leaves a stray space before the ा.
        ("gk] fn", "g]kfn", "नेपाल"),
        ("gk] fnL", "g]kfnL", "नेपाली"),
        ("bx] fosf", "b]xfosf", "देहायका"),
        ("/xs] f", "/x]sf", "रहेका"),
        # Here it is the reph "{" that sits one place too far left of its "l".
        ("lgb]l{zsf,", "lgb]{lzsf,", "निर्देशिका,"),
        # The ] has drifted a whole space to the right; moving it back closes the gap.
        ("ug{ ;lsg ] 5 .", "ug{ ;lsg] 5 .", "गर्न सकिने छ ।"),
        ("ul/g ] 5", "ul/g] 5", "गरिने छ"),
        ("/fxbfgLsf ]", "/fxbfgLsf]", "राहदानीको"),  # at the end of a line: no trailing space left
    ],
)
def test_transposed_glyphs_are_repaired_where_the_result_was_illegal(
    scrambled, repaired_source, expected
):
    # First the evidence: without the repair the converter (correctly) converts what it is given.
    assert find_illegal_signs(convert(scrambled)["text"])
    result = repair_transposed_signs(scrambled)
    assert result["text"] == repaired_source
    assert [r["line"] for r in result["repairs"]] == [0]
    assert result["ambiguous"] == []
    assert convert(result["text"])["text"] == expected
    assert find_illegal_signs(convert(result["text"])["text"]) == []


def test_the_scrambled_and_the_well_formed_spelling_agree_after_repair():
    # The same file holds both "g]kfn" and "gk] fn"; after the repair they are one word.
    assert convert("gk] fn")["text"] == "नपे ाल"  # what the converter gives for the source it got
    assert repaired("gk] fn") == repaired("g]kfn") == "नेपाल"


def test_repair_is_off_by_default_and_opt_in_through_the_converter():
    off = preeti_to_unicode("gk] fn", assume_preeti=True)
    assert off["text"] == "नपे ाल" and off["repairs"] == []
    on = preeti_to_unicode("gk] fn", assume_preeti=True, repair_transpositions=True)
    assert on["text"] == "नेपाल"
    assert on["repairs"] == [
        {
            "line": 0,
            "source_before": "gk] fn",
            "source_after": "g]kfn",
            "result": "नेपाल",
            "removed_space": True,
        }
    ]
    assert on["illegal_signs_remaining"] == 0
    assert off["illegal_signs_remaining"] == 1  # the damage stays visible without the repair


@pytest.mark.parametrize("line", [LINE_TITLE, LINE_BODY, LINE_CLAUSE, "g]kfn", "lgb]{lzsf"])
def test_already_correct_input_is_left_byte_for_byte(line):
    result = repair_transposed_signs(line)
    assert result["text"] == line
    assert result["repairs"] == [] and result["ambiguous"] == []


def test_correct_word_still_converts_to_nepal_with_the_repair_on():
    result = preeti_to_unicode("g]kfn", assume_preeti=True, repair_transpositions=True)
    assert result["text"] == "नेपाल"
    assert result["repairs"] == []


def test_a_legal_reading_is_left_alone_even_if_it_looks_suspicious():
    # "gk]" is नपे, which is legal Devanagari (consonant + े). Nothing proves it is wrong,
    # so it is NOT guessed into "g]k". This is the floor of the whole approach.
    result = repair_transposed_signs("gk]")
    assert result["text"] == "gk]"
    assert result["repairs"] == []
    assert convert("gk]")["text"] == "नपे"


@pytest.mark.parametrize(
    "source",
    [
        ";/sf/n] ]",  # "सरकारले े": े doubled with itself; moving the first one invents "सरकारेले"
        "lgb]{lzsfsf]]",  # "निर्देशिकाकोे": the same doubling after ो
        ";Sg]]5",  # "सक्नेेछ"
        "g]k] fnL",  # two ] in one word: neither single move gives legal text
    ],
)
def test_when_a_move_does_not_cure_the_illegality_nothing_changes_and_it_is_reported(source):
    result = repair_transposed_signs(source)
    assert result["text"] == source
    assert result["repairs"] == []
    converted = preeti_to_unicode(source, assume_preeti=True, repair_transpositions=True)
    assert converted["text"] == convert(source)["text"]
    assert converted["illegal_signs_remaining"] > 0  # reported, not hidden


def test_two_moves_that_both_give_legal_text_are_a_guess_so_nothing_changes():
    # Synthetic: moving either floating glyph removes the illegality, so there is no way to know.
    result = repair_transposed_signs("gf{]")
    assert result["text"] == "gf{]"
    assert result["repairs"] == []
    assert result["ambiguous"] == [{"line": 0, "source": "gf{]"}]


def test_neighbouring_defects_are_each_repaired_and_do_not_count_as_rivals():
    result = repair_transposed_signs("gk] fn gk] fnL")
    assert result["text"] == "g]kfn g]kfnL"
    assert len(result["repairs"]) == 2 and result["ambiguous"] == []


def test_repair_works_line_by_line_and_reports_the_line():
    result = repair_transposed_signs("g]kfn\nbx] fosf\n;/sf/")
    assert result["text"] == "g]kfn\nb]xfosf\n;/sf/"
    assert [r["line"] for r in result["repairs"]] == [1]


def test_repair_is_idempotent():
    once = repair_transposed_signs("gk] fn ug{ ;lsg ] 5 .")["text"]
    again = repair_transposed_signs(once)
    assert again["text"] == once and again["repairs"] == []


def test_protected_tokens_are_never_edited():
    # The word beside the e-mail IS repairable, so a pass proves the repair ran and left the e-mail.
    assert repair_transposed_signs("gk] fn")["text"] == "g]kfn"
    result = repair_transposed_signs("gk] fn info@dop.gov.np", protected_tokens=["info@dop.gov.np"])
    assert result["text"] == "g]kfn info@dop.gov.np"
    # And a protected token that WOULD be repaired if it were not protected stays as it is.
    assert repair_transposed_signs("gk] fn", protected_tokens=["gk]"])["text"] == "gk] fn"
    line = LINE_TITLE + "\n" + LINE_BODY + " gk] fn info@dop.gov.np"
    converted = preeti_to_unicode(line, repair_transpositions=True)
    assert converted["text"].endswith(" नेपाल info@dop.gov.np")
    assert len(converted["repairs"]) == 1


def test_the_gates_still_decide_first_a_skipped_line_is_not_repaired():
    # "df gk] fn" is a real, repairable defect (see below) on a line the line gate refuses, because
    # it carries no signature key. The gate must win: the line stays raw and nothing is repaired.
    skipped_line = "df gk] fn"
    assert (
        repair_transposed_signs(skipped_line)["text"] == "df g]kfn"
    )  # repairable when run directly
    result = preeti_to_unicode(LINE_TITLE + "\n" + skipped_line, repair_transpositions=True)
    assert result["skipped_lines"] == [{"line": 1, "text": skipped_line}]
    assert result["text"].split("\n")[1] == skipped_line
    assert result["repairs"] == []


@pytest.mark.parametrize("source", ["k|]f;", "k|] f", "xx]l|"])
def test_a_move_that_trades_one_invalid_result_for_another_is_rejected(source):
    # Moving "]" left across "|" (the rakar, a halant + र) removes the sign-after-sign but gives
    # "े" followed by a halant, which is just as invalid: the old check logged this as a success.
    result = repair_transposed_signs(source)
    assert result["text"] == source
    assert result["repairs"] == []
    converted = preeti_to_unicode(source, assume_preeti=True, repair_transpositions=True)
    assert converted["text"] == convert(source)["text"]


def test_a_move_that_leaves_a_reph_unplaced_is_rejected():
    # "g{ f" has a sign starting a token; the only floating glyph is "{". Joining it to the left
    # gives "{gf": legal signs, but the reph now has no consonant before it ("{(unplaced)").
    # Without the "no new unmapped keys" rule this would be accepted.
    from processing.legacy_text import _convert_plain, _is_well_formed

    text, unmapped = _convert_plain("{gf")
    assert _is_well_formed(text) and unmapped == {"{(unplaced)": 1}
    result = repair_transposed_signs("g{ f")
    assert result["text"] == "g{ f"
    assert result["repairs"] == [] and result["ambiguous"] == []


def test_a_plausible_but_unprovable_reading_is_still_produced():
    # FLOOR, named on purpose: ";/sf/n] f" is सरकारले ा (ा starts a token), and moving "]" gives the
    # legal "सरकारेला". Legal is not the same as correct; nothing here can tell the two apart.
    assert repair_transposed_signs(";/sf/n] f")["text"] == ";/sf/]nf"
    assert convert(";/sf/]nf")["text"] == "सरकारेला"


def test_repair_changes_nothing_for_text_without_transposition():
    plain = preeti_to_unicode(LINE_BODY)
    with_repair = preeti_to_unicode(LINE_BODY, repair_transpositions=True)
    assert with_repair["text"] == plain["text"]
    assert with_repair["unmapped"] == plain["unmapped"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("नेपाल सरकार", []),
        ("नपे ाल", [4]),  # ा right after े, with a space between: whitespace is no consonant
        ("नपेाल", [3]),
        ("सकिन े", [5]),  # a sign that starts a token
        ("ाल", [0]),  # a sign with nothing before it
        ("। ू", [2]),
        ("किं", []),  # anusvara after a sign is legal and is not a dependent vowel sign
    ],
)
def test_find_illegal_signs(text, expected):
    assert find_illegal_signs(text) == expected
