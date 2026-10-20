"""Tests for rag/normalise.py (step 015a). Pure functions: no database, no model.

Devanagari is written with \\u escapes where an invisible character matters, so the test file
itself cannot lose a ZWNJ to an editor.
"""

import unicodedata

import pytest

from rag.normalise import STOP_WORDS, extract_terms, normalise_for_search

ZWNJ, ZWJ = "‌", "‍"


def test_devanagari_digits_fold_to_ascii():
    assert normalise_for_search("०१२३४५६७८९") == "0123456789"
    assert normalise_for_search("आ.व. २०८१/८२") == "आ.व. 2081/82"


def test_ascii_digits_are_left_alone_in_mixed_strings():
    # Both directions of a query/document pair land on the same string.
    assert normalise_for_search("२०८१ and 2081") == "2081 and 2081"


def test_joiners_are_stripped():
    assert normalise_for_search(f"क{ZWNJ}ष{ZWJ}") == "कष"
    assert ZWNJ not in normalise_for_search(f"a{ZWNJ}b") and ZWJ not in normalise_for_search(f"a{ZWJ}b")


def test_nfc_is_applied():
    decomposed = "é"  # e + combining acute
    assert normalise_for_search(decomposed) == "é"
    assert unicodedata.is_normalized("NFC", normalise_for_search("क़"))


def test_idempotent():
    text = f"२०८१ क{ZWNJ}ष é {ZWJ} plain"
    once = normalise_for_search(text)
    assert normalise_for_search(once) == once


def test_plain_ascii_is_unchanged():
    assert normalise_for_search("Passport fee, 2081!") == "Passport fee, 2081!"


def test_empty_string_is_safe():
    assert normalise_for_search("") == ""
    assert extract_terms("") == []


def test_nul_is_not_stripped():
    # 008b: a NUL proves a character was lost upstream; it must still fail loudly there.
    assert normalise_for_search("a\x00b") == "a\x00b"


# --- term selection ------------------------------------------------------------------------
def test_stop_words_dropped_and_content_terms_kept():
    assert extract_terms("What is the passport fee?") == ["passport", "fee"]
    assert extract_terms("राष्ट्रिय परिचयपत्र बनाउन के के कागजात चाहिन्छ?") == [
        "राष्ट्रिय", "परिचयपत्र", "बनाउन", "कागजात"]


def test_terms_are_normalised_like_documents_and_deduplicated():
    assert extract_terms("आ.व. २०८१ 2081 Passport passport") == ["आ", "व", "2081", "passport"]


def test_combining_marks_do_not_split_words():
    # Python's \w would split at vowel signs; the term must stay whole.
    assert extract_terms("नागरिकताको") == ["नागरिकताको"]


def test_query_of_only_stop_words_has_no_terms():
    assert extract_terms("what is the of? के कसरी हो") == []


@pytest.mark.parametrize("word", ["के", "कसरी", "what", "the", "my"])
def test_seed_stop_words_are_present(word):
    assert word in STOP_WORDS
