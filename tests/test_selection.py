"""Tests for rag/selection.py. Chunks are minimal dicts; no real government data is used."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import quote

import pytest

from processing.legacy_text import detect_preeti
from processing.unicode_damage import mark_initial_counts
from rag.selection import (
    DAMAGE_VERDICTS_PATH,
    MIN_PREETI_LINES,
    PERSONAL_DATA_VERDICTS_PATH,
    RAW_PREETI_DENSE_SHARE,
    RULE_CLASS,
    RULE_CROSS_SITE,
    RULE_DAMAGE,
    RULE_PERSONAL_DATA,
    RULE_RAW_PREETI,
    RULE_SUPERSEDED,
    SKIP_CLASS_PATTERNS,
    SUPERSEDED_VERDICTS_PATH,
    VERDICT_DROP,
    VERDICT_KEEP,
    VERDICT_REOCR,
    DamageVerdict,
    _parse_damage_verdicts,
    _parse_personal_data_verdicts,
    _parse_superseded_verdicts,
    classify_skip,
    dedup_cross_site,
    document_damage,
    document_raw_preeti,
    document_roster,
    has_service_signal,
    held_for_review,
    load_damage_verdicts,
    load_personal_data_verdicts,
    load_superseded_verdicts,
    reocr_queue,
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


# --- the human verdicts on damaged documents (017a-2) -------------------------------------
SERVICE_TITLE = "सापटी माग फारम"
VERDICT_URL = "https://a.gov.np/damaged-form"


def verdict(kind):
    return {VERDICT_URL: DamageVerdict(VERDICT_URL, kind, "2026-10-21", "because measured")}


def damaged_service_doc(n=2):
    return [
        chunk(url=VERDICT_URL, idx=i, title=SERVICE_TITLE, text=damaged_text(20, 30))
        for i in range(n)
    ]


def test_unreviewed_damaged_service_document_is_still_held():
    """No verdict yet: the pre-017a-2 behaviour must be unchanged."""
    decisions = select(damaged_service_doc(), verdicts={})
    assert all(d.kept and d.held_for_review for d in decisions)
    assert [e["chunks"] for e in held_for_review(decisions)] == [2]


def test_drop_verdict_drops_a_document_that_would_otherwise_be_held():
    decisions = select(damaged_service_doc(), verdicts=verdict(VERDICT_DROP))
    assert not any(d.kept for d in decisions)
    assert {d.verdict for d in decisions} == {VERDICT_DROP}
    assert held_for_review(decisions) == []


def test_reocr_verdict_drops_the_document_and_queues_it():
    """reocr means queued, not lost - and the only proof of that is the worklist."""
    decisions = select(damaged_service_doc(3), verdicts=verdict(VERDICT_REOCR))
    assert not any(d.kept for d in decisions)
    assert held_for_review(decisions) == []
    assert reocr_queue(decisions) == [
        {"source_url": VERDICT_URL, "title": SERVICE_TITLE, "chunks": 3}
    ]


def test_keep_verdict_rescues_a_damaged_document_with_no_service_signal():
    """A verdict outranks the rule, which is how a document the rule gets wrong is rescued.

    This document has no service signal, so without a verdict it would simply be dropped.
    """
    chunks = [chunk(url=VERDICT_URL, idx=i, title="plain", text=damaged_text(20, 30))
              for i in range(2)]
    decisions = select(chunks, verdicts=verdict(VERDICT_KEEP))
    assert all(d.kept for d in decisions)
    assert not any(d.held_for_review for d in decisions)
    assert {d.verdict for d in decisions} == {VERDICT_KEEP}


def test_a_verdict_cannot_resurrect_a_chunk_the_class_rule_dropped():
    """The damage rule runs last, so a tender stays a tender whatever the verdict says."""
    tender = chunk(url=VERDICT_URL, title="\u092c\u094b\u0932\u092a\u0924\u094d\u0930",
                   text=damaged_text(20, 30))
    (decision,) = select([tender], verdicts=verdict(VERDICT_KEEP))
    assert decision.kept is False and decision.rule == RULE_CLASS


def test_a_verdict_does_not_drop_a_document_under_the_cut():
    """Verdicts decide what the DAMAGE rule would act on, nothing else."""
    clean = [chunk(url=VERDICT_URL, idx=i, text=damaged_text(0, 60)) for i in range(2)]
    decisions = select(clean, verdicts=verdict(VERDICT_DROP))
    assert all(d.kept for d in decisions)
    assert {d.verdict for d in decisions} == {None}


# --- the verdict file: validate loudly ----------------------------------------------------
def good_entry(**over):
    entry = {"url": "u", "verdict": VERDICT_DROP, "reviewed": "2026-10-21", "reason": "r"}
    entry.update(over)
    return entry


def test_verdict_file_parses_a_well_formed_entry():
    parsed = _parse_damage_verdicts({"document": [good_entry()]})
    assert parsed["u"].verdict == VERDICT_DROP and parsed["u"].reason == "r"


@pytest.mark.parametrize(
    ("raw", "fragment"),
    [
        ({"documents": []}, "unexpected top-level keys"),
        ({"document": [{"url": "u", "verdict": VERDICT_DROP}]}, "missing"),
        ({"document": [good_entry(note="x")]}, "unexpected keys"),
        ({"document": [good_entry(verdict="maybe")]}, "not one of"),
        ({"document": [good_entry(reason="   ")]}, "empty reason"),
        ({"document": [good_entry(), good_entry()]}, "duplicate verdict"),
    ],
)
def test_verdict_file_refuses_anything_malformed(raw, fragment):
    """An exact key set, not a deny-list: 015c-1 shipped a test that passed on a typo'd section
    because it only checked that loading worked. A silently ignored entry here would mean a
    document nobody realises is still unreviewed."""
    with pytest.raises(ValueError, match=fragment):
        _parse_damage_verdicts(raw)


def test_missing_verdict_file_is_an_empty_mapping_not_an_error(tmp_path):
    """A fresh checkout with no reviews yet must still be able to select."""
    assert load_damage_verdicts(str(tmp_path / "nope.toml")) == {}


def test_the_shipped_verdict_file_is_valid():
    """Guard the real data file, not just the parser."""
    shipped = load_damage_verdicts()
    assert DAMAGE_VERDICTS_PATH.exists()
    assert len(shipped) == 13
    assert {v.verdict for v in shipped.values()} == {VERDICT_DROP, VERDICT_REOCR}
    assert all(v.reason.strip() and v.reviewed for v in shipped.values())
    assert all(url.startswith("https://") for url in shipped)


# --- Rule 4: raw Preeti (017c-2) -----------------------------------------------------------
# A real-looking Preeti line (Latin letters, many of Preeti's ; ] { keys, no English words).
# The same glyph soup as the converter's own fixtures; it carries no government fact.
PREETI_LINE = ";fdflhs ;'/Iff sf]if ;fdfGo k|zf;g tyf dfgj ;+;fwg Joj:yfkg"
CLEAN_LINE = "यो सफा नेपाली वाक्य हो जसमा कुनै समस्या छैन र यो पर्याप्त लामो छ"


def preeti_doc(url, *, hits, clean=3, ocr=False):
    """One chunk per line: `hits` Preeti chunks followed by `clean` Unicode chunks."""
    texts = [PREETI_LINE] * hits + [CLEAN_LINE] * clean
    return [
        chunk(url=url, h=url, idx=i, text=t, is_ocr=ocr, title="x") for i, t in enumerate(texts)
    ]


def test_the_fixture_line_really_is_preeti():
    # Guards the tests below: if the detector changes, a pass would otherwise mean nothing.
    assert detect_preeti(PREETI_LINE)["is_preeti"]
    assert not detect_preeti(CLEAN_LINE)["is_preeti"]


def test_raw_preeti_document_is_dropped_whole_including_clean_neighbours():
    decisions = select(preeti_doc("https://a.gov.np/p", hits=MIN_PREETI_LINES), verdicts={})
    assert not any(d.kept for d in decisions)
    assert {d.rule for d in decisions} == {RULE_RAW_PREETI}


def test_one_stray_preeti_looking_line_is_kept():
    decisions = select(preeti_doc("https://a.gov.np/p", hits=1, clean=40), verdicts={})
    assert all(d.kept for d in decisions)


def test_just_under_the_line_count_is_kept_and_at_it_is_dropped():
    under = select(preeti_doc("https://a.gov.np/u", hits=MIN_PREETI_LINES - 1), verdicts={})
    at = select(preeti_doc("https://a.gov.np/a", hits=MIN_PREETI_LINES), verdicts={})
    assert all(d.kept for d in under)
    assert not any(d.kept for d in at)


def test_ocr_document_with_preeti_looking_text_is_kept():
    # Constraint 1: OCR output trips the detector on English tables and noise.
    decisions = select(preeti_doc("https://a.gov.np/o", hits=50, ocr=True), verdicts={})
    assert all(d.kept for d in decisions)


def test_a_huge_document_with_a_thin_sprinkle_of_hits_is_kept():
    # Enough hits for the count, far too few for the share: not a Preeti document.
    doc = preeti_doc("https://a.gov.np/big", hits=MIN_PREETI_LINES, clean=10_000)
    assert all(d.kept for d in select(doc, verdicts={}))


def test_raw_preeti_overrides_a_keep_verdict_and_a_service_hold():
    url = "https://a.gov.np/%E0%A4%B8%E0%A5%87%E0%A4%B5%E0%A4%BE"  # slug names "service"
    decisions = select(
        preeti_doc(url, hits=MIN_PREETI_LINES),
        verdicts={url: DamageVerdict(url, VERDICT_KEEP, "2026-10-21", "test")},
    )
    assert {d.rule for d in decisions} == {RULE_RAW_PREETI}
    assert not any(d.held_for_review for d in decisions)


def test_document_raw_preeti_reports_counts_and_skips_short_lines():
    chunks = preeti_doc("https://a.gov.np/p", hits=MIN_PREETI_LINES, clean=0)
    chunks.append(chunk(url="https://a.gov.np/p", idx=99, text=";f ]k", is_ocr=False))
    assert document_raw_preeti(chunks) == {
        "https://a.gov.np/p": (MIN_PREETI_LINES, MIN_PREETI_LINES)
    }


# --- Rule 4, removal unit by density (017c-2 revision) -------------------------------------
def test_dense_document_is_dropped_whole():
    # 12 of 15 lines are Preeti (share 0.8): the document IS Preeti, its clean-looking chunks go too.
    decisions = select(preeti_doc("https://a.gov.np/d", hits=12, clean=3), verdicts={})
    assert [d.kept for d in decisions] == [False] * 15


def test_sparse_document_loses_only_its_preeti_chunks():
    # A Preeti title page in a long clean report: share ~0.09, well under the dense cut.
    decisions = select(preeti_doc("https://a.gov.np/s", hits=10, clean=100), verdicts={})
    dropped = [d for d in decisions if not d.kept]
    kept = [d for d in decisions if d.kept]
    assert len(dropped) == 10 and {d.rule for d in dropped} == {RULE_RAW_PREETI}
    assert len(kept) == 100
    assert not any(detect_preeti(d.chunk["text"])["is_preeti"] for d in kept)


def test_a_sparse_chunk_mixing_a_preeti_line_with_clean_text_is_dropped():
    doc = preeti_doc("https://a.gov.np/m", hits=9, clean=100)
    mixed = chunk(
        url="https://a.gov.np/m", h="m", idx=500, is_ocr=False,
        text=f"{CLEAN_LINE}\n{PREETI_LINE}\n{CLEAN_LINE}",
    )
    decisions = select([*doc, mixed], verdicts={})
    assert not next(d for d in decisions if d.chunk is mixed).kept


def test_density_boundary():
    assert RAW_PREETI_DENSE_SHARE == 0.20  # the fixtures below are built around this value
    # 10 of 50 lines = 0.20 exactly: dense, everything goes.
    at = select(preeti_doc("https://a.gov.np/at", hits=10, clean=40), verdicts={})
    assert not any(d.kept for d in at)
    # 10 of 51 lines = 0.196: sparse, the 41 clean chunks stay.
    under = select(preeti_doc("https://a.gov.np/under", hits=10, clean=41), verdicts={})
    assert sum(d.kept for d in under) == 41


def test_sparse_rule_never_touches_ocr_chunks():
    decisions = select(preeti_doc("https://a.gov.np/o2", hits=10, clean=100, ocr=True), verdicts={})
    assert all(d.kept for d in decisions)


def test_an_earlier_rule_keeps_its_reason_over_raw_preeti():
    # A raw-Preeti document whose title names a skip class: rule 2 sees it first, so the audit
    # must say RULE_CLASS. Per-rule counts only add up if each chunk has exactly one reason.
    doc = [{**c, "title": "Tender notice"} for c in preeti_doc("https://a.gov.np/t", hits=12)]
    decisions = select(doc, verdicts={})
    assert {d.rule for d in decisions} == {RULE_CLASS}


def test_ocr_chunks_of_a_mixed_document_are_neither_counted_nor_dropped():
    url = "https://a.gov.np/mixed"
    ocr = preeti_doc(url, hits=20, clean=0, ocr=True)
    for i, c in enumerate(ocr):
        c["chunk_index"] = 100 + i  # distinct from the non-OCR chunks' indexes
    # Only 5 non-OCR Preeti lines: below the count of 10. If the 20 OCR lines leaked into the
    # count the document would trigger, so this proves they are excluded.
    below = select([*preeti_doc(url, hits=5, clean=3), *ocr], verdicts={})
    assert all(d.kept for d in below)
    # Now enough non-OCR hits to trigger: the non-OCR chunks go, the OCR chunks survive.
    above = select([*preeti_doc(url, hits=12, clean=3), *ocr], verdicts={})
    assert all(d.kept == d.chunk["is_ocr"] for d in above)
    assert sum(d.kept for d in above) == 20


# --- Rule 5: third-party personal data (017f) ----------------------------------------------
# Fake passport-shaped tokens: the pattern is PA + 7 digits, and these belong to nobody.
ROSTER_URL = "https://a.gov.np/roster"
PA_THREE = "PA0000001 PA0000002 PA0000003"


def pd_chunk(text, idx=0, url=ROSTER_URL, **extra):
    return chunk(url=url, h=url, idx=idx, text=text, **extra)


def test_roster_chunk_with_three_distinct_tokens_is_dropped():
    (d,) = select([pd_chunk(PA_THREE)], verdicts={})
    assert d.kept is False and d.rule == RULE_PERSONAL_DATA


def test_sibling_chunk_without_any_token_is_dropped_too():
    """The by-URL point, and the test that matters most.

    A different slice of a roster carries names and parents' names with no visible passport
    number. It is the same hazard, so the unit is the document, not the matching chunk.
    """
    roster = pd_chunk(PA_THREE, idx=0)
    sibling = pd_chunk("Name of applicant and father's name, no number here", idx=1)
    other = pd_chunk("ordinary page", url="https://a.gov.np/other")
    decisions = {d.chunk["chunk_index"]: d for d in select([roster, sibling], verdicts={})}
    assert decisions[1].kept is False and decisions[1].rule == RULE_PERSONAL_DATA
    # A document with no roster chunk is untouched.
    assert select([other], verdicts={})[0].kept


def test_document_with_two_distinct_tokens_is_kept():
    """RECORDED DEVELOPER DECISION (2026-10-22), not an accident: the 8 documents carrying only
    1-2 passport-shaped tokens and no roster chunk are deliberately NOT dropped. The 3-token
    threshold is what spares them. Do not "fix" this by lowering MIN_ROSTER_TOKENS."""
    decisions = select([pd_chunk("PA0000001 and PA0000002"), pd_chunk("PA0000009", idx=1)],
                       verdicts={})
    assert all(d.kept for d in decisions)


def test_same_passport_number_three_times_is_not_a_roster():
    """Distinct tokens, not occurrences: one person mentioned thrice is not a list."""
    (d,) = select([pd_chunk("PA0000001 PA0000001 PA0000001")], verdicts={})
    assert d.kept


# --- 017g-1: candidate detectors (audit only, not wired into select) ------------------------
DOMESTIC_SANCTIONS = (
    "Name: RAM EXAMPLE\nDOB: 01/01/1970\nPlace of Birth: Nowhere\nPP. No: X0000000\n"
    "NIC: 000\nCitizenship: 000"
)


def test_labelled_sanctions_without_pob_is_now_dropped_by_rule_5():
    """017g-2: the domestic layout (DOB:, no POB:) used to slip past the DOB+POB test."""
    from rag.selection import document_sanctions, document_sanctions_labelled

    c = pd_chunk(DOMESTIC_SANCTIONS)
    assert document_sanctions_labelled([c]) == {ROSTER_URL}
    assert document_sanctions([c]) == set()  # the old strict test still misses it...
    d = select([c], verdicts={}, personal_verdicts={})[0]  # ...but select() now drops it
    assert d.kept is False and d.rule == RULE_PERSONAL_DATA


def test_regulation_form_field_is_not_caught():
    from rag.selection import document_sanctions_labelled, personal_data_signals

    c = pd_chunk("फारम: जन्म मिति ........ बाबुको नाम ........", url="https://a.gov.np/reg")
    assert document_sanctions_labelled([c]) == set()
    sig = personal_data_signals([c])["https://a.gov.np/reg"]
    assert sig["tabular_rows"] == 0
    assert sig["sanctions_labelled_chunks"] == 0
    assert sig["relative_labels_max"] == 1  # one label; the report's threshold of 2 over-flags regulations on purpose


def test_devanagari_serial_row_is_counted():
    from rag.selection import personal_data_signals

    text = "१ | 70000 | RAM EXAMPLE | HARI EXAMPLE | कैलाली, धनगढी नगरपालिका\n1 | 123 | X | Y | Z"
    sig = personal_data_signals([pd_chunk(text)])[ROSTER_URL]
    assert sig["tabular_rows"] == 2
    assert sig["local_level_words"] == 1


def test_signals_count_labels_and_title_keyword():
    from rag.selection import personal_data_signals

    c = pd_chunk("बाबुको नाम | बाजेको नाम | रोल नं", title="Shortlist of candidates")
    sig = personal_data_signals([c])[ROSTER_URL]
    assert sig["relative_labels_max"] == 3
    assert sig["title_keyword"] == 1


def test_candidate_report_lists_counts_and_never_prints_chunk_text():
    from scripts.personal_data_candidates import build_candidates, render_md

    secret = "ZZUNIQUEEXAMPLENAME"
    rows_text = "\n".join(f"{i} | {1000 + i} | {secret} | P | Q" for i in range(1, 13))
    listing = pd_chunk(rows_text, url="https://a.gov.np/list", title="Some list")
    clean = pd_chunk("how to apply for a service", url="https://a.gov.np/clean", title="Guide")
    rows = build_candidates([listing, clean])
    assert [r["source_url"] for r in rows] == ["https://a.gov.np/list"]
    assert rows[0]["signals"]["tabular_rows"] == 12 and rows[0]["chunks"] == 1
    out = render_md(rows)
    assert "tabular_rows=12" in out and "a.gov.np/clean" not in out
    assert secret not in out and "1005" not in out


def test_existing_roster_and_sanctions_behaviour_unchanged():
    from rag.selection import document_personal_data

    assert document_personal_data([pd_chunk(PA_THREE)]) == {ROSTER_URL}
    assert document_personal_data([pd_chunk("DOB: x POB: y")]) == {ROSTER_URL}
    assert document_personal_data([pd_chunk("DOB: x PP. No")]) == {ROSTER_URL}  # 017g-2
    assert document_personal_data([pd_chunk("DOB: x alone")]) == set()


def test_tokens_split_across_chunks_do_not_add_up():
    """The threshold is per chunk (a roster page holds many in one place), not per document."""
    decisions = select([pd_chunk("PA0000001 PA0000002", idx=0), pd_chunk("PA0000003", idx=1)],
                       verdicts={})
    assert all(d.kept for d in decisions)


# --- 017g-2: reviewed personal-data verdicts -------------------------------------------------
def pd_entry(**over):
    entry = {"url": "https://example.gov.np/x.pdf", "verdict": "drop",
             "reviewed": "2026-10-29", "reason": "r"}
    entry.update(over)
    return entry


def test_personal_data_verdict_parses_a_well_formed_entry():
    parsed = _parse_personal_data_verdicts({"document": [pd_entry(title="t", chunks=2)]})
    assert parsed["https://example.gov.np/x.pdf"].verdict == "drop"


@pytest.mark.parametrize(
    ("raw", "fragment"),
    [
        ({"documents": []}, "unexpected top-level keys"),
        ({"document": [{"url": "u", "verdict": "drop"}]}, "missing"),
        ({"document": [pd_entry(note="x")]}, "unexpected keys"),
        ({"document": [pd_entry(damage_share=0.1)]}, "unexpected keys"),
        ({"document": [pd_entry(verdict="reocr")]}, "not one of"),
        ({"document": [pd_entry(reason=" ")]}, "empty reason"),
        ({"document": [pd_entry(), pd_entry()]}, "duplicate verdict"),
    ],
)
def test_personal_data_verdict_file_refuses_anything_malformed(raw, fragment):
    with pytest.raises(ValueError, match=fragment):
        _parse_personal_data_verdicts(raw)


def test_missing_personal_data_file_is_an_empty_mapping(tmp_path):
    assert load_personal_data_verdicts(str(tmp_path / "nope.toml")) == {}


def test_reviewed_drop_removes_every_chunk_of_the_document():
    url = "https://example.gov.np/x.pdf"
    docs = [pd_chunk("ordinary looking text", idx=i, url=url) for i in range(3)]
    other = pd_chunk("ordinary page", url="https://example.gov.np/other.pdf")
    reviewed = _parse_personal_data_verdicts({"document": [pd_entry()]})
    decisions = select(docs + [other], verdicts={}, personal_verdicts=reviewed)
    assert [d.rule for d in decisions[:3]] == [RULE_PERSONAL_DATA] * 3
    assert decisions[3].kept


def test_a_keep_verdict_does_not_rescue_a_document_a_detector_catches():
    """Privacy has no escape hatch: a keep only documents a reviewed false positive."""
    reviewed = _parse_personal_data_verdicts(
        {"document": [pd_entry(url=ROSTER_URL, verdict="keep")]}
    )
    (d,) = select([pd_chunk(PA_THREE)], verdicts={}, personal_verdicts=reviewed)
    assert d.kept is False and d.rule == RULE_PERSONAL_DATA


def test_a_keep_verdict_alone_changes_nothing():
    reviewed = _parse_personal_data_verdicts(
        {"document": [pd_entry(url=ROSTER_URL, verdict="keep")]}
    )
    (d,) = select([pd_chunk("ordinary page")], verdicts={}, personal_verdicts=reviewed)
    assert d.kept


def test_the_shipped_personal_data_file_is_valid():
    shipped = load_personal_data_verdicts()
    assert PERSONAL_DATA_VERDICTS_PATH.exists()
    assert sum(v.verdict == "drop" for v in shipped.values()) == 50
    assert {v.verdict for v in shipped.values()} == {"drop", "keep"}
    assert all(v.reason.strip() and v.reviewed == "2026-10-29" for v in shipped.values())
    assert all(url.startswith("https://") for url in shipped)


def _unmatched_drop_urls(verdicts, processed):
    from rag.embed_run import load_chunks

    loaded = {c["source_url"] for c in load_chunks(processed)}
    return sorted(u for u, v in verdicts.items() if v.verdict == VERDICT_DROP and u not in loaded)


_PROCESSED = Path(__file__).resolve().parent.parent / "data" / "processed"
needs_data = pytest.mark.skipif(
    not _PROCESSED.exists(), reason="data/processed is absent (gitignored); crawl+process first"
)


@needs_data
def test_every_shipped_drop_url_exists_in_the_processed_chunks():
    """select() ignores a drop URL that matches nothing, so a typo would silently re-publish a
    document. This is the only guard."""
    assert _unmatched_drop_urls(load_personal_data_verdicts(), _PROCESSED) == []


@needs_data
def test_the_unmatched_drop_guard_fails_on_a_typo():
    """Proves the guard above can fail: a mangled copy of one shipped URL is reported."""
    shipped = load_personal_data_verdicts()
    url = next(u for u, v in shipped.items() if v.verdict == VERDICT_DROP)
    typo = _parse_personal_data_verdicts({"document": [pd_entry(url=url + "-typo")]})
    assert _unmatched_drop_urls(typo, _PROCESSED) == [url + "-typo"]


def test_dob_and_pob_in_one_chunk_drops_the_document():
    sanctions = pd_chunk("Name: X DOB: 1 Jan 1970 POB: Somewhere", url="https://a.gov.np/s", idx=0)
    sibling = pd_chunk("more entries without markers", url="https://a.gov.np/s", idx=1)
    decisions = select([sanctions, sibling], verdicts={})
    assert [d.rule for d in decisions] == [RULE_PERSONAL_DATA] * 2


def test_lowercase_dob_pob_does_not_match():
    """Case-sensitivity is load-bearing: the loose variant over-matched ordinary prose."""
    (d,) = select([pd_chunk("dob: 1970 pob: somewhere, a.k.a. someone")], verdicts={})
    assert d.kept


def test_dob_without_pob_does_not_match():
    (d,) = select([pd_chunk("Name: X DOB: 1 Jan 1970")], verdicts={})
    assert d.kept


def test_personal_data_overrides_a_keep_damage_verdict():
    """Like rule 4: a "keep" verdict is a ruling about damage, not about privacy."""
    url = "https://a.gov.np/damaged-roster"
    text = f"{damaged_text(20, 30)} {PA_THREE}"
    decisions = select(
        [pd_chunk(text, url=url, title="plain")],
        verdicts={url: DamageVerdict(url, VERDICT_KEEP, "2026-10-21", "test")},
    )
    assert decisions[0].kept is False and decisions[0].rule == RULE_PERSONAL_DATA


def test_personal_data_overrides_a_service_hold():
    """The rule's comment claims it beats a hold too, so pin it: above the damage cut, no
    verdict, and a service signal in the title, which rules 1-3 turn into held_for_review."""
    text = f"{damaged_text(20, 30)} {PA_THREE}"
    held_chunk = pd_chunk(text, title=SERVICE_TITLE)
    # Precondition: without the roster tokens this would really be held, not just kept.
    (before,) = select([pd_chunk(damaged_text(20, 30), title=SERVICE_TITLE)], verdicts={})
    assert before.kept and before.held_for_review
    (d,) = select([held_chunk], verdicts={})
    assert d.kept is False and d.rule == RULE_PERSONAL_DATA
    assert d.held_for_review is False


def test_a_roster_does_not_take_unrelated_documents_with_it():
    """Both documents go through ONE select() call. Selecting them separately would not catch a
    bug that drops every chunk whenever any roster exists anywhere in the input, because each
    call would see only its own document."""
    other_url = "https://a.gov.np/ordinary"
    roster = [pd_chunk(PA_THREE, idx=0), pd_chunk("names only", idx=1)]
    ordinary = [pd_chunk(f"ordinary page {i}", idx=i, url=other_url) for i in range(3)]
    decisions = select([*roster, *ordinary], verdicts={})
    by_url = {}
    for d in decisions:
        by_url.setdefault(d.chunk["source_url"], []).append(d)
    assert not any(d.kept for d in by_url[ROSTER_URL]) and len(by_url[ROSTER_URL]) == 2
    assert all(d.kept for d in by_url[other_url]) and len(by_url[other_url]) == 3


def test_a_longer_digit_run_still_matches_its_first_seven_digits():
    """Pins a considered quirk, not a goal: PA\\d{7} has no trailing boundary, so the eight-digit
    PA12345678 counts as the token PA1234567. Eight-digit numbers sharing their first seven
    digits therefore collapse into ONE distinct token and are not a roster, while ones differing
    within the first seven are distinct tokens as usual. The regex was left alone."""
    assert document_roster([pd_chunk("PA12345678 PA12345679 PA12345670")]) == set()
    assert document_roster([pd_chunk("PA11111118 PA22222228 PA33333338")]) == {ROSTER_URL}
    (d,) = select([pd_chunk("PA12345678")], verdicts={})
    assert d.kept


def test_a_chunk_dropped_by_an_earlier_rule_keeps_that_reason():
    # The title names a skip class, so rule 2 drops it first; per-rule counts only add up if
    # each chunk has exactly one reason.
    (d,) = select([pd_chunk(PA_THREE, title="Tender notice")], verdicts={})
    assert d.kept is False and d.rule == RULE_CLASS


# --- 017h: reviewed superseded verdicts (rule 6) ---------------------------------------------
OLD_URL = "https://example.gov.np/old.pdf"


def sup_entry(**over):
    entry = {"url": OLD_URL, "verdict": "drop", "reviewed": "2026-10-30", "reason": "r"}
    entry.update(over)
    return entry


def test_superseded_drop_removes_every_chunk_including_siblings():
    docs = [chunk(url=OLD_URL, h="old", idx=i) for i in range(3)]
    other = chunk(url="https://example.gov.np/new.pdf", h="new")
    reviewed = _parse_superseded_verdicts({"document": [sup_entry()]})
    decisions = select(docs + [other], verdicts={}, personal_verdicts={}, superseded_verdicts=reviewed)
    assert [d.rule for d in decisions[:3]] == [RULE_SUPERSEDED] * 3
    assert decisions[3].kept


def test_superseded_keeps_the_reason_of_an_earlier_drop():
    dropped = chunk(url=OLD_URL, h="a", title="Tender notice")
    sibling = chunk(url=OLD_URL, h="a", idx=1)
    reviewed = _parse_superseded_verdicts({"document": [sup_entry()]})
    decisions = select([dropped, sibling], verdicts={}, personal_verdicts={}, superseded_verdicts=reviewed)
    assert decisions[0].rule == RULE_CLASS  # rule 2 got there first
    assert decisions[1].rule == RULE_SUPERSEDED


def test_superseded_keep_verdict_changes_nothing():
    reviewed = _parse_superseded_verdicts({"document": [sup_entry(verdict="keep")]})
    (d,) = select([chunk(url=OLD_URL)], verdicts={}, personal_verdicts={}, superseded_verdicts=reviewed)
    assert d.kept


@pytest.mark.parametrize(
    ("raw", "fragment"),
    [
        ({"documents": []}, "unexpected top-level keys"),
        ({"document": [sup_entry(note="x")]}, "unexpected keys"),
        ({"document": [sup_entry(verdict="reocr")]}, "not one of"),
        ({"document": [sup_entry(reason=" ")]}, "empty reason"),
        ({"document": [sup_entry(), sup_entry()]}, "duplicate verdict"),
    ],
)
def test_superseded_file_refuses_anything_malformed(raw, fragment):
    with pytest.raises(ValueError, match=fragment):
        _parse_superseded_verdicts(raw)


def test_missing_superseded_file_is_an_empty_mapping(tmp_path):
    assert load_superseded_verdicts(str(tmp_path / "nope.toml")) == {}


def test_the_shipped_superseded_file_has_the_passport_brochure_as_drop():
    shipped = load_superseded_verdicts()
    assert SUPERSEDED_VERDICTS_PATH.exists()
    brochure = [v for u, v in shipped.items() if u.endswith("bf018aaf5a.pdf")]
    assert len(brochure) == 1 and brochure[0].verdict == "drop"
