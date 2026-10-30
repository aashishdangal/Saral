"""Offline tests for the 017m-1 audit detector (English typed in a Preeti font)."""

from processing.legacy_english import build_vocabulary, candidates, find_tokens
from processing.legacy_text import preeti_to_unicode
from processing.preeti_map import CHAR_MAP

# Vocabulary is injected: the real one is built from the corpus.
VOCAB = {"personal", "business", "pan", "print", "out", "submission", "number", "submit"}

# Literal junk copied from https://ird.gov.np/faq/ chunk 246 (and neighbours).
CHUNK_246 = (
    "एभचकयलब ितथा द्यगकष्लभकक एब्ल् को लागि धधध।ष्चम।नयख।लउ मा गई "
    "एचष्लत इगत वा क्गदmष्ककष्यल ल्गmदभच लिएर"
)


def recovered(text, vocab=VOCAB):
    return {junk: word for junk, word in find_tokens(text, vocab)}


def test_chunk_246_fragments_recover_to_the_english_words():
    got = set(recovered(CHUNK_246).values())
    assert {
        "personal", "business", "pan", "www.ird.gov.np", "print", "out", "submission", "number",
    } <= got


def test_drifted_short_i_is_put_back_on_the_previous_word():
    # "Personal" ends in `l` (ि); the converter left it at the front of the next word.
    assert "personal" in recovered("एभचकयलब ितथा").values()


def test_common_nepali_words_are_not_recovered_as_english():
    nepali = "राहदानी नागरिकता कार्यालय दरखास्त स्थायी लेखा नम्बर विभाग"
    # even with a generous vocabulary: no ordinary Nepali word spells one of these
    assert find_tokens(nepali, VOCAB) == []


def test_sentence_final_danda_is_not_read_as_a_domain_dot():
    assert find_tokens("यो कार्यालय। नागरिकता।", VOCAB) == []


def test_unknown_words_are_not_recovered():
    # Devanagari that inverts to letters outside the vocabulary stays unflagged
    assert find_tokens("एभचकयलब", {"business"}) == []


def test_inverse_round_trips_through_the_forward_converter():
    # lower-case letters without `l` or `{`: those two keys are reordered by the converter.
    for word in ["pan", "out", "number", "bank", "web"]:
        forward = "".join(CHAR_MAP.get(ch, ch) for ch in word)
        assert word in candidates(forward)


def test_round_trip_uses_the_real_converter_where_it_applies():
    # preeti_to_unicode gates on Preeti evidence, so force it; "pan" has no reordering keys.
    out = preeti_to_unicode("pan", assume_preeti=True)["text"]
    assert "pan" in candidates(out)


def test_known_collision_short_nepali_word_recovers_as_english():
    # Documents the precision limit: with a 3-letter word like "art" in the vocabulary (corpus
    # junk), the ordinary Nepali word बचत ("savings") is wrongly flagged. This is why the audit
    # defaults to --min-len 5.
    assert recovered("बचत", {"art"}) == {"बचत": "art"}


def test_vocabulary_needs_count_vowel_and_optionally_documents():
    texts = [("d1", "Personal PERSONAL personal pqr pqr pqr"), ("d2", "personal Personal")]
    assert build_vocabulary(texts, min_count=3) == {"personal"}  # pqr has no vowel
    assert build_vocabulary(texts, min_count=3, min_docs=2) == {"personal"}
    assert build_vocabulary([("d1", "personal personal personal")], min_docs=2) == set()
    assert build_vocabulary(["person person"], min_count=3) == set()
