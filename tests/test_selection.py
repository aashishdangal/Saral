"""Tests for rag/selection.py. Chunks are minimal dicts; no real government data is used."""

from __future__ import annotations

from urllib.parse import quote

import pytest

from rag.selection import (
    RULE_CLASS,
    RULE_CROSS_SITE,
    SKIP_CLASS_PATTERNS,
    classify_skip,
    dedup_cross_site,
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
