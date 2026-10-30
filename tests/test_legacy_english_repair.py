"""Tests for processing/legacy_english_repair.py (step 017m-2b). Offline, no model, no DB."""

from __future__ import annotations

import copy

import pytest

from processing import legacy_english_repair as r

URL = "https://ird.gov.np/faq/"
OTHER = "https://ird.gov.np/other/"


def make_table(extra=(), brackets=True):
    base = [
        {"junk": "एब्ल्", "english": "PAN", "evidence": "table"},
        {"junk": "भ(एब्ल्", "english": "e-PAN", "evidence": "context"},
        {"junk": "एभचकयलबि", "english": "Personal", "evidence": "table"},
        {"junk": "ीयन", "english": "Log", "evidence": "table"},
        {"junk": "इल", "english": "On", "evidence": "table", "only_after": "ीयन"},
        {"junk": "लयल", "english": "", "evidence": "table"},
        {"junk": "ख्ष्कब", "english": "Visa", "evidence": "table"},
        *extra,
    ]
    return r.parse_table(
        {"reviewed": "2026-10-30", "urls": [URL], "repair_brackets": brackets, "repair": base}
    )


def fix(text, table=None):
    return r.repair_text(text, table or make_table())[0]


def test_exact_whole_token_only():
    assert fix("यो एब्ल् हो") == "यो PAN हो"
    # junk inside a longer Devanagari word is not touched
    assert fix("कएब्ल्ख") == "कएब्ल्ख"
    assert fix("एब्ल्ख") == "एब्ल्ख"


def test_sentence_final_danda_still_a_boundary():
    assert fix("नम्बर एब्ल्।") == "नम्बर PAN।"


def test_longest_entry_wins():
    assert fix("भ(एब्ल्") == "e-PAN"


def test_drifted_short_i_is_removed_from_next_word():
    # source: the ि that belongs to the junk sits at the front of the next word
    assert fix("एभचकयलब ितथा") == "Personal तथा"
    # undrifted form works too
    assert fix("एभचकयलबि तथा") == "Personal तथा"


def test_only_after():
    assert fix("ीयन इल गर्नुहोस्") == "Log On गर्नुहोस्"
    assert fix("यो इल हो") == "यो इल हो"  # bare token elsewhere: left alone
    assert fix("इल ीयन") == "इल Log"


def test_deletion_collapses_double_space():
    assert fix("a लयल ख्ष्कब") == "a Visa"
    assert fix("पहिले लयल ख्ष्कब हो") == "पहिले Visa हो"
    assert fix("लयल ख्ष्कब") == "Visa"


def test_brackets_only_around_repaired_span():
    assert fix("नम्बर ९एब्ल् ० दिइन्छ") == "नम्बर (PAN) दिइन्छ"
    # real text has a correct opening bracket already; only the closing digit is wrong
    assert fix("नम्बर (एब्ल्० ले") == "नम्बर (PAN) ले"
    # real digits are never touched
    assert fix("९५० रुपैयाँ") == "९५० रुपैयाँ"
    assert fix("समूह १०") == "समूह १०"
    assert fix("९५० एब्ल् १०") == "९५० PAN १०"


def test_extended_bracket_closed_later_in_sentence():
    assert (
        fix("फाराम ९एब्ल् पाउनका लागि दिईने दरखास्त फाराम)")
        == "फाराम (PAN पाउनका लागि दिईने दरखास्त फाराम)"
    )
    assert fix("फाराम ९ एब्ल् पाउनका फाराम)") == "फाराम (PAN पाउनका फाराम)"
    # no closing ")" at all: left alone
    assert fix("फाराम ९एब्ल् पाउनका फाराम") == "फाराम ९PAN पाउनका फाराम"
    # sentence ends (danda, ?, newline) before the ")": a different sentence, not our bracket
    assert fix("९एब्ल् पाउनका। फाराम)") == "९PAN पाउनका। फाराम)"
    assert fix("९एब्ल् पाउनका?\nफाराम)") == "९PAN पाउनका?\nफाराम)"
    # another "(" before the ")" means that ")" belongs to something else
    assert fix("९एब्ल् क (ख) ग)") == "९PAN क (ख) ग)"


def test_digit_guards():
    assert fix("नं ९५९ एब्ल् ०") == "नं ९५९ PAN ०"
    assert fix("९ एब्ल् ०५") == "९ PAN ०५"
    assert fix("९एब्ल् ०") == "(PAN)"
    assert fix("(एब्ल्०") == "(PAN)"
    assert fix("९५०") == "९५०"
    assert fix("समूह १०") == "समूह १०"
    # ASCII digits guard too
    assert fix("5९ एब्ल् ०") == "5९ PAN ०"
    assert fix("९ एब्ल् ०5") == "९ PAN ०5"


def test_digits_are_not_token_characters():
    # Deliberate choice: the source glues a closing bracket (a ० digit) onto the junk, so a digit
    # after the junk is a boundary and the junk is repaired.
    assert fix("एब्ल्१२") == "PAN१२"
    assert fix("एब्ल्12") == "PAN12"


def test_pass_cap_raises_when_text_keeps_changing(monkeypatch):
    calls = []

    def always_changes(text, table):
        calls.append(1)
        return text + "x", r.RepairStats()

    monkeypatch.setattr(r, "_repair_once", always_changes)
    with pytest.raises(r.RepairLoopError):
        fix("a")
    assert len(calls) == r.MAX_PASSES


def test_brackets_flag_off_changes_nothing_extra():
    assert fix("९एब्ल् ०", make_table(brackets=False)) == "९PAN ०"


def test_idempotent():
    text = "९एब्ल् ० ीयन इल एभचकयलब ितथा a लयल ख्ष्कब (एब्ल्०"
    once = fix(text)
    assert fix(once) == once


def test_url_scope():
    table = make_table()
    texts = {"a": "एब्ल् x", "b": "एब्ल् x"}
    out, stats = r.repair_documents(texts, {"a": URL, "b": OTHER}, table)
    assert out["a"] == "PAN x"
    assert out["b"] == "एब्ल् x"
    assert out["b"] is texts["b"]
    assert stats.by_entry["एब्ल्"] == 1
    assert stats.by_url == {URL: 1}


def test_stats_count_every_entry():
    _, stats = r.repair_text("एब्ल् एब्ल् ख्ष्कब", make_table())
    assert stats.by_entry["एब्ल्"] == 2
    assert stats.by_entry["ख्ष्कब"] == 1
    assert stats.by_entry["ीयन"] == 0


# --- strict validation ---------------------------------------------------------------------
def raw(**over):
    d = {
        "reviewed": "2026-10-30",
        "urls": [URL],
        "repair_brackets": True,
        "repair": [{"junk": "एब्ल्", "english": "PAN", "evidence": "table"}],
    }
    d.update(over)
    return d


@pytest.mark.parametrize(
    "bad",
    [
        raw(surprise=1),
        raw(reviewed="yesterday"),
        raw(urls=[]),
        raw(urls=["not a url"]),
        raw(urls=[URL, URL]),
        raw(repair_brackets="yes"),
        raw(repair=[]),
        raw(repair=[{"junk": "", "english": "x", "evidence": "table"}]),
        raw(repair=[{"junk": "a b", "english": "x", "evidence": "table"}]),
        raw(repair=[{"junk": "क", "english": "x", "evidence": "guess"}]),
        raw(repair=[{"junk": "क", "english": "x", "evidence": "table", "extra": 1}]),
        raw(repair=[{"junk": "क", "evidence": "table"}]),
        raw(repair=[{"junk": "क", "english": "x", "evidence": "table", "only_after": "ख"}]),
        raw(
            repair=[
                {"junk": "क", "english": "x", "evidence": "table"},
                {"junk": "क", "english": "y", "evidence": "table"},
            ]
        ),
    ],
)
def test_validation_rejects(bad):
    with pytest.raises(r.RepairTableError):
        r.parse_table(copy.deepcopy(bad))


def test_real_table_loads():
    table = r.load_table()
    assert table.reviewed == "2026-10-30"
    assert table.repair_brackets is True
    assert URL in table.urls
    assert len(table.entries) > 40
    assert len(table.sha256) == 64
    # the only_after entry is wired up
    assert {e.junk: e.only_after for e in table.entries}["इल"] == "ीयन"


def test_junk_glued_to_a_drifted_short_i_is_repaired_on_the_second_pass():
    # "Personal" drifts its ि onto the next word, which is itself junk ("PAN"): ि + एब्ल्
    assert fix("एभचकयलब िएब्ल् लिन") == "Personal PAN लिन"
