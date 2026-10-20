"""Tests for rag/aliases.py (step 015c-1). Pure logic except the final corpus check, which is
read-only and skips exactly like tests/test_search.py's database tests."""

import os

import pytest
from dotenv import load_dotenv

from rag.aliases import AliasTable, expand_query, load_aliases
from tests.conftest import _fail_or_skip

load_dotenv()

Q08 = "nagarikta pramanpatra kasari banaune"


def _table(**concepts) -> AliasTable:
    return AliasTable.from_dict(concepts)


def test_original_is_always_first_and_byte_identical():
    for q in [Q08, "passport  kasari", "राहदानी बनाउन", "xyz", "  PAN number  "]:
        assert expand_query(q)[0] == q


def test_romanized_query_gets_a_devanagari_variant():
    out = expand_query(Q08)
    assert out[0] == Q08
    assert any("नागरिकता" in v and "प्रमाणपत्र" in v for v in out[1:])


def test_english_variant_uses_english_canonical():
    out = expand_query("rahadani fee")
    assert out == ["rahadani fee", "राहदानी शुल्क", "passport fee"]


def test_devanagari_query_yields_exactly_one_element():
    assert expand_query("नागरिकता प्रमाणपत्र कसरी बनाउने") == ["नागरिकता प्रमाणपत्र कसरी बनाउने"]


def test_no_alias_match_passes_through():
    assert expand_query("hello world") == ["hello world"]


def test_empty_query_passes_through():
    assert expand_query("") == [""]


def test_max_variants_is_respected():
    assert len(expand_query("rahadani fee", max_variants=2)) == 2
    assert expand_query("rahadani fee", max_variants=1) == ["rahadani fee"]
    with pytest.raises(ValueError):
        expand_query("x", max_variants=0)


def test_english_only_variant_collapse():
    # "passport" is already the English canonical, so only the Devanagari variant is new.
    assert expand_query("passport kasari banaune") == [
        "passport kasari banaune", "राहदानी kasari banaune"]


def test_expanding_a_variant_does_not_grow():
    for q in [Q08, "PAN number online kasari banaune", "rahdani fee"]:
        for variant in expand_query(q)[1:]:
            again = expand_query(variant)
            assert again[0] == variant
            assert len(again) <= 3
        dev = expand_query(q)[1]
        assert expand_query(dev) == [dev]


def test_deterministic_across_calls_and_table_order():
    data = {
        "a": {"ne": ["क"], "en": ["alpha"], "rn": ["ka"]},
        "b": {"ne": ["ख"], "en": ["beta", "bee"], "rn": ["kha"]},
    }
    forward = AliasTable.from_dict(data)
    backward = AliasTable.from_dict(dict(reversed(list(data.items()))))
    for q in ["ka kha", "alpha bee", "kha ka alpha"]:
        assert forward.expand(q) == forward.expand(q) == backward.expand(q)
    assert expand_query(Q08) == expand_query(Q08)


def test_longest_alias_wins_over_shorter_overlap():
    t = _table(
        permit={"ne": ["अनुमति"], "en": ["permit"], "rn": ["labour"]},
        labour_permit={"ne": ["श्रम स्वीकृति"], "en": ["labour permit"], "rn": ["shram"]},
    )
    out = t.expand("labour permit")
    assert "श्रम स्वीकृति" in out[1]
    assert "अनुमति" not in out[1]
    # A longer alias that starts later still beats a shorter one that overlaps it.
    t2 = _table(
        ab={"ne": ["अब"], "en": ["xa xb"]},
        bcd={"ne": ["बकद"], "en": ["xb xc xd"]},
    )
    assert t2.expand("xa xb xc xd")[1] == "xa बकद"


def test_variant_preserves_the_sentence_and_only_swaps_aliases():
    q = "rastriya parichaypatra ko lagi kun office jane parchha"
    out = expand_query(q)
    assert out[1] == "राष्ट्रिय परिचयपत्र ko lagi kun कार्यालय jane parchha"
    assert "ko lagi kun" in out[1] and "jane parchha" in out[1]
    # Undo the substitutions and the original comes back: nothing else changed.
    assert out[1].replace("राष्ट्रिय परिचयपत्र", "rastriya parichaypatra").replace(
        "कार्यालय", "office") == q


def test_unmatched_words_keep_their_typed_casing_and_punctuation():
    out = expand_query("PAN number Online KASARI Banaune?")
    assert out[1] == "स्थायी लेखा नम्बर अनलाइन KASARI Banaune?"
    assert expand_query("What documents are required for a Nepali passport?")[1] == (
        "What कागजात are required for a Nepali राहदानी?")


def test_multi_word_alias_matches_as_phrase():
    out = expand_query("PAN number online kasari banaune")
    assert "स्थायी लेखा नम्बर" in out[1]
    assert "अनलाइन" in out[1]


def test_duplicate_spelling_across_concepts_raises_naming_both():
    with pytest.raises(ValueError) as exc:
        _table(one={"ne": ["क"], "en": ["same"]}, two={"ne": ["ख"], "en": ["Same"]})
    assert "one" in str(exc.value) and "two" in str(exc.value)


def test_concept_without_ne_raises():
    with pytest.raises(ValueError):
        _table(bad={"ne": [], "en": ["x"]})
    with pytest.raises(ValueError):
        _table(bad={"en": ["x"]})


def test_concept_without_en_or_rn_raises():
    with pytest.raises(ValueError):
        _table(bad={"ne": ["क"]})


def test_nul_character_raises():
    with pytest.raises(ValueError):
        _table(bad={"ne": ["क\x00"], "en": ["x"]})
    with pytest.raises(ValueError):
        _table(bad={"ne": ["क"], "en": ["x\x00y"]})


def test_unknown_key_and_stopword_only_spelling_raise():
    with pytest.raises(ValueError):
        _table(bad={"ne": ["क"], "en": ["x"], "rm": ["y"]})
    with pytest.raises(ValueError):
        _table(bad={"ne": ["क"], "en": ["the"]})


def test_non_table_concept_raises_type_error():
    with pytest.raises(TypeError):
        _table(bad=["क"])


def test_empty_table_raises():
    with pytest.raises(ValueError):
        AliasTable.from_dict({})


def test_misspelled_section_name_raises(tmp_path):
    f = tmp_path / "typo.toml"
    f.write_text('[concept.passport]\nne = ["राहदानी"]\nen = ["passport"]\n', encoding="utf-8")
    with pytest.raises(ValueError):
        load_aliases(f)


def test_file_with_no_concepts_raises(tmp_path):
    f = tmp_path / "empty.toml"
    f.write_text("# nothing here\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_aliases(f)


def test_stop_word_inside_a_phrase_blocks_the_match():
    # Documented limitation: phrases match adjacent words only.
    out = expand_query("labour ko permit")
    assert all("श्रम स्वीकृति" not in v for v in out)
    assert any("श्रम स्वीकृति" in v for v in expand_query("labour permit"))


def test_possessive_citizens_charter_does_not_match_but_plain_does():
    # "citizen's charter" has the possessive "s" as its own word, so it cannot match.
    assert all("बडापत्र" not in v for v in expand_query("citizen's charter"))
    assert any("नागरिक बडापत्र" in v for v in expand_query("citizen charter"))


def test_shipped_table_loads_and_has_no_conflicts():
    assert len(load_aliases()._concepts) > 0


# --- DB-backed, read-only ---------------------------------------------------------------
def test_every_shipped_ne_spelling_occurs_in_the_corpus():
    psycopg = pytest.importorskip("psycopg")
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        pytest.skip("DATABASE_URL is not set; skipping database tests.")
    try:
        conn = psycopg.connect(url, connect_timeout=5)
    except psycopg.Error as exc:
        _fail_or_skip(exc, "Cannot connect to PostgreSQL")
    conn.read_only = True
    try:
        if not conn.execute("SELECT EXISTS (SELECT 1 FROM chunks)").fetchone()[0]:
            pytest.skip("chunks table is empty; load it (step 013b) to run these tests.")
        missing = []
        for concept in load_aliases()._concepts.values():
            for spelling in concept.ne:
                n = conn.execute(
                    "SELECT count(*) FROM chunks "
                    "WHERE text_search_tsv @@ plainto_tsquery('simple', %s)",
                    (spelling,),
                ).fetchone()[0]
                if n == 0:
                    missing.append(f"{concept.name}: {spelling}")
        assert not missing, f"ne spellings with 0 corpus matches: {missing}"
    finally:
        conn.rollback()
        conn.close()


def test_matched_concepts_agrees_with_expansion():
    from rag.aliases import matched_concepts

    table = _table(
        alpha={"ne": ["राहदानी"], "en": ["passport"], "rn": ["rahadani"]},
        beta={"ne": ["शुल्क"], "en": ["fee"], "rn": ["shulka"]},
        gamma={"ne": ["भन्सार"], "en": ["customs"]},
    )
    query = "shulka and rahadani kasari"  # beta appears first in the sentence
    assert table.matched_concepts(query) == ["beta", "alpha"]  # first-match order, no duplicates
    # exactly those concepts' Devanagari canonicals appear in the Devanagari variant
    deva = table.expand(query)[1]
    assert "शुल्क" in deva and "राहदानी" in deva and "भन्सार" not in deva
    # a repeated alias is listed once; a no-match query yields an empty list
    assert table.matched_concepts("rahadani rahadani") == ["alpha"]
    assert table.matched_concepts("xyz nothing here") == []
    assert table.matched_concepts("") == []
    # the module-level convenience uses the default table, like expand_query
    assert matched_concepts("xyz nothing here") == []
    assert matched_concepts(Q08) == ["citizenship", "certificate"]
