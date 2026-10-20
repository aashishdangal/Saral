"""Tests for rag/selection.py. Chunks are minimal dicts; no real government data is used."""

from __future__ import annotations

from urllib.parse import quote

import pytest

from processing.unicode_damage import mark_initial_counts
from rag.selection import (
    RULE_CLASS,
    RULE_CROSS_SITE,
    RULE_DAMAGE,
    SKIP_CLASS_PATTERNS,
    classify_skip,
    dedup_cross_site,
    document_damage,
    has_service_signal,
    held_for_review,
    select,
)


def chunk(site="a.gov.np", url="https://a.gov.np/x", h="h1", idx=0, title=None, **extra):
    return {
        "site": site,
        "source_url": url,
        "content_hash": h,
        "chunk_index": idx,
        "title": title,
        "citation_urls": [url],
        "text": "t",
        **extra,
    }


def test_cross_site_keeps_lowest_url_and_merges_citations():
    a = chunk("donidcr", "https://cdn.gov.np/b_zzz.pdf", office_name_en="Office A")
    b = chunk("mowcsc", "https://cdn.gov.np/b_aaa.pdf", office_name_en="Office B")
    kept, dropped = dedup_cross_site([a, b])
    assert [c["source_url"] for c in kept] == ["https://cdn.gov.np/b_aaa.pdf"]
    assert dropped == [a]
    assert kept[0]["citation_urls"] == [
        "https://cdn.gov.np/b_aaa.pdf",
        "https://cdn.gov.np/b_zzz.pdf",
    ]
    assert kept[0]["office_name_en"] == "Office B"  # the known cost: one office is named


def test_cross_site_three_sites_and_input_not_mutated():
    cs = [chunk(f"s{i}", f"https://h/{u}") for i, u in enumerate("cab")]
    kept, dropped = dedup_cross_site(cs)
    assert kept[0]["source_url"] == "https://h/a" and len(dropped) == 2
    assert kept[0]["citation_urls"] == ["https://h/a", "https://h/b", "https://h/c"]
    assert all(c["citation_urls"] == [c["source_url"]] for c in cs)


def test_cross_site_groups_by_chunk_index_not_hash_alone():
    # Two chunks of ONE document share a content_hash; they must not collapse into each other.
    cs = [chunk(idx=0), chunk(idx=1), chunk("b", "https://b/x", idx=0)]
    kept, dropped = dedup_cross_site(cs)
    assert len(kept) == 2 and len(dropped) == 1
    assert sorted(c["chunk_index"] for c in kept) == [0, 1]


def test_cross_site_leaves_unique_and_same_site_chunks_alone():
    cs = [chunk(h="x"), chunk(h="y"), chunk(h="y", url="https://a.gov.np/other")]
    kept, dropped = dedup_cross_site(cs)
    assert len(kept) == 3 and dropped == []


@pytest.mark.parametrize("name", sorted(SKIP_CLASS_PATTERNS))
def test_every_class_has_a_pattern(name):
    assert SKIP_CLASS_PATTERNS[name]


def test_classes_match_decoded_devanagari_slug():
    url = "https://cdn.gov.np/media/" + quote("बोलपत्र सम्बन्धी सूचना") + ".pdf"
    assert "बोलपत्र" not in url  # the raw URL hides it ...
    assert classify_skip(chunk(url=url)) == "tender"  # ... decoding finds it


@pytest.mark.parametrize(
    "title, expected",
    [
        ("राष्ट्रिय तथ्यांक २०८०", "statistics"),
        ("Annual Report 2080", "annual_report"),
        ("Audit summary", "audit_report"),
        ("Customs Bulletin", "journal_publication"),
        ("goods AUCTION notice", "tender"),
        ("कर्मचारी सरुवा", "staff_notice"),
        ("लोकसेवा परीक्षा नतिजा", "exam_result"),
        ("पञ्चवर्षीय योजना", "plan_policy_doc"),
        ("How to apply for a passport", None),
        (None, None),
    ],
)
def test_title_classification(title, expected):
    assert classify_skip(chunk(title=title, url="https://a.gov.np/page")) == expected


def test_host_and_query_string_do_not_trigger_a_class():
    assert classify_skip(chunk(url="https://tender.gov.np/page?q=audit")) is None


def test_select_reports_rule_and_class_and_counts_after_dedup():
    cs = [
        chunk("a", "https://x/1", h="d"),
        chunk("b", "https://x/2", h="d"),
        chunk("a", "https://x/tender-notice", h="t"),
        chunk("a", "https://x/ok", h="ok"),
    ]
    decisions = select(cs)
    by_rule = [(d.kept, d.rule, d.skip_class) for d in decisions]
    assert by_rule.count((False, RULE_CROSS_SITE, None)) == 1
    assert by_rule.count((False, RULE_CLASS, "tender")) == 1
    assert sum(d.kept for d in decisions) == 2


# --- Rule 3: Preeti damage (017a) ---------------------------------------------------------
# Words are built from code points in the helpers below: CLEAN is an ordinary Nepali word, BROKEN
# opens on a matra, which no valid Devanagari word can do.
CLEAN_WORD = "नेपाल"
BROKEN_WORD = "िनम"


def damaged_text(bad: int, good: int) -> str:
    """A chunk body with `bad` broken words and `good` clean ones."""
    return " ".join([BROKEN_WORD] * bad + [CLEAN_WORD] * good)


def test_mark_initial_counts_counts_words_not_characters():
    words, bad = mark_initial_counts(damaged_text(2, 8))
    assert (words, bad) == (10, 2)


def test_mark_initial_counts_ignores_punctuation_attached_words():
    """A token starting with "(" is not a word starting with a matra.

    This is the definition 014b's 4,426 figure used. Splitting on punctuation instead inflates
    the count by about 10%, and the two numbers would then disagree for no visible reason.
    """
    words, bad = mark_initial_counts("(" + BROKEN_WORD + " " + CLEAN_WORD)
    assert (words, bad) == (2, 0)


def test_mark_initial_counts_empty_text_is_not_an_error():
    assert mark_initial_counts(None) == (0, 0)
    assert mark_initial_counts("") == (0, 0)


def test_document_damage_is_a_share_per_document():
    chunks = [
        chunk(url="https://a.gov.np/doc", idx=0, text=damaged_text(10, 40)),
        chunk(url="https://a.gov.np/doc", idx=1, text=damaged_text(0, 50)),
    ]
    # 10 broken words out of 100 across both chunks, so the DOCUMENT reads 10%, not 20% and 0%.
    assert document_damage(chunks) == pytest.approx({"https://a.gov.np/doc": 0.10})


def test_document_damage_omits_documents_too_short_to_judge():
    """Absent, not zero: "not judged" and "judged clean" must stay different things."""
    short = [chunk(url="https://a.gov.np/tiny", text=damaged_text(1, 7))]
    assert document_damage(short) == {}


def test_damaged_document_is_dropped_whole():
    chunks = [
        chunk(url="https://a.gov.np/bad", idx=i, text=damaged_text(15, 35)) for i in range(3)
    ]
    decisions = select(chunks)
    assert [d.kept for d in decisions] == [False, False, False]
    assert {d.rule for d in decisions} == {RULE_DAMAGE}


def test_damage_just_below_the_cut_is_kept():
    """Pins DAMAGE_THRESHOLD from below: 9 broken words in 100 is 9%, under the 10% cut."""
    chunks = [chunk(url="https://a.gov.np/ok", idx=i, text=damaged_text(9, 91)) for i in range(2)]
    assert all(d.kept for d in select(chunks))


def test_damage_at_the_cut_is_dropped():
    """And from above: 10 in 100 is exactly 10%, and the comparison is >=, not >."""
    chunks = [chunk(url="https://a.gov.np/no", idx=i, text=damaged_text(10, 90)) for i in range(2)]
    assert not any(d.kept for d in select(chunks))


def test_damaged_service_document_is_held_for_review_not_dropped():
    """The developer's decision, pinned: service content above the cut is kept and flagged.

    Without this the rule would silently delete a form a citizen is looking for.
    """
    chunks = [
        chunk(url="https://a.gov.np/form", idx=i, title="सापटी माग फारम",
              text=damaged_text(20, 30))
        for i in range(2)
    ]
    decisions = select(chunks)
    assert all(d.kept for d in decisions)
    assert all(d.held_for_review for d in decisions)
    assert held_for_review(decisions) == [
        {"source_url": "https://a.gov.np/form", "title": "सापटी माग फारम", "chunks": 2}
    ]


def test_service_signal_reads_the_decoded_slug_too():
    """Percent-encoded Devanagari in a URL is a service signal once decoded.

    decoded_slug exists because 17.5% of the skip signal is invisible without decoding
    (measured in an earlier step); the same is true of the service signal.
    """
    url = "https://a.gov.np/" + quote("कार्यविधि") + ".pdf"
    assert has_service_signal(chunk(url=url))


def test_held_for_review_is_never_set_on_a_dropped_chunk():
    chunks = [chunk(url="https://a.gov.np/bad", idx=i, text=damaged_text(20, 30)) for i in range(2)]
    assert not any(d.held_for_review for d in select(chunks) if not d.kept)


def test_damage_is_measured_only_on_chunks_that_survive_the_class_rule():
    """ONE document whose chunks get different class verdicts: the case that makes order matter.

    Two separate documents would not test this at all - the share is keyed on source_url, so
    neither can move the other whatever the order, and the first version of this test passed with
    the rule deliberately broken. The order is only observable when chunks of the SAME source_url
    are split by the class rule, which needs per-chunk titles. 012 does not produce those today
    (measured: 0 of 10,179 documents), so this document is built by hand as a guard for the
    chunker that eventually will.

    Counting every chunk gives 25 broken words in 130 (19%) and drops the whole document.
    Counting only the class survivors gives 0 in 80 and keeps them, which is the rule as written.
    """
    url = "https://a.gov.np/one-pdf"
    tender_titled = chunk(url=url, idx=0, h="h9",
                          title="बोलपत्र",
                          text=damaged_text(25, 25))
    siblings = [chunk(url=url, idx=i, h="h9", title="FAQ", text=damaged_text(0, 40))
                for i in (1, 2)]
    decisions = select([tender_titled, *siblings])
    by_index = {d.chunk["chunk_index"]: d for d in decisions}
    assert by_index[0].kept is False and by_index[0].rule == RULE_CLASS
    assert by_index[1].kept is True and by_index[2].kept is True


# --- the widened annual_report rule (017a) ------------------------------------------------
def test_annual_report_catches_filenames_with_a_year():
    assert classify_skip(chunk(url="https://x.gov.np/media/Annual_2078_79_abc.pdf")) == "annual_report"


def test_annual_report_requires_a_year_in_the_filename():
    r"""The collateral guard: without the year requirement this rule eats fee schedules.

    `annual[_-\s]?20\d\d` was chosen over a bare `annual` for exactly this case.
    """
    assert classify_skip(chunk(url="https://x.gov.np/media/annual_fee_schedule.pdf")) is None


@pytest.mark.parametrize(
    "title",
    [
        "Annual Progress Report",
        "F.Y. 080/081 First Trimester Progress Report",
        "त्रैमासिक प्रतिवेदन २०८१",
        "वार्षिक पुस्तिका",
    ],
)
def test_annual_report_catches_the_phrasings_the_old_rule_missed(title):
    assert classify_skip(chunk(title=title)) == "annual_report"


def test_citizen_charter_is_not_an_annual_report():
    charter = "नागरिक बडापत्र"
    assert classify_skip(chunk(title=charter)) is None


def test_annual_report_matches_both_spellings_of_pragati():
    """प्रगति and प्रगती differ by one vowel sign, and the long one is not a typo we can ignore.

    A single 560-chunk document whose slug reads "वार्षिक प्रगती प्रतिवेदन" survived the first
    widening of this rule and was still holding two of smoke question q01's five slots. Pattern
    rules over Nepali text have to allow for spelling variation that a human reads straight past.
    """
    assert classify_skip(chunk(title="वार्षिक प्रगति प्रतिवेदन")) == "annual_report"
    assert classify_skip(chunk(title="वार्षिक प्रगती प्रतिवेदन")) == "annual_report"


@pytest.mark.parametrize(
    ("mark", "name"),
    [
        ("ि", "i matra"),
        ("ी", "ii matra"),
        ("ं", "anusvara"),
        ("ः", "visarga"),
        ("्", "virama"),
    ],
)
def test_mark_initial_counts_flags_every_class_of_illegal_opening_mark(mark, name):
    """Not just matras. The earlier tests used only ि, so narrowing WORD_INITIAL_MARKS to the
    matra range alone would have passed them while missing anusvara, visarga and virama."""
    words, bad = mark_initial_counts(mark + "नम " + CLEAN_WORD)
    assert (words, bad) == (2, 1), name
