"""Offline tests for processing/extract_html.py and extract_run.py.

No data/ and no network: pages are small HTML strings built here, and the CLI tests build a
tiny fake crawl run inside tmp_path.
"""

from __future__ import annotations

import json
import unicodedata
from pathlib import Path

import pytest

from processing import extract_run
from processing.extract_html import (
    DOM,
    PAYLOAD,
    Block,
    chrome_blocks,
    document_frequency,
    dom_blocks,
    embedded_document_url,
    is_human_text,
    normalize_text,
    page_blocks,
    payload_blocks,
    remove_chrome,
    threshold_gap_violations,
    to_segments,
)
from processing.site_rules import SiteConfigError, load_extraction_settings

PDF = "https://verification1.example.test/uploads/act_1234.pdf"


def flight_page(stream: str, body: str = "", split_at: int | None = None) -> str:
    """An HTML page whose flight payload is `stream`, optionally cut into two push() calls at
    a character offset (Next.js cuts at arbitrary points, even inside a string)."""
    parts = [stream] if split_at is None else [stream[:split_at], stream[split_at:]]
    scripts = "".join(
        f"<script>self.__next_f.push([1,{json.dumps(part)}])</script>" for part in parts
    )
    return f"<html><body>{body}{scripts}</body></html>"


# ----------------------------------------------------------------------------- DOM -----------


def test_dom_blocks_split_on_block_elements_and_keep_inline_text_together():
    html = "<body><div><p>Fee is <b>Rs 100</b> only</p><p>Second</p></div>loose<br>text</body>"
    assert dom_blocks(html) == ["Fee is Rs 100 only", "Second", "loose", "text"]


def test_dom_blocks_ignore_script_style_svg_and_comments():
    html = (
        "<body><script>var a=1</script><style>p{x:y}</style><svg><title>icon</title></svg>"
        "<!-- hidden --><p>Visible</p></body>"
    )
    assert dom_blocks(html) == ["Visible"]


def test_text_is_nfc_and_whitespace_collapsed():
    decomposed = unicodedata.normalize("NFD", "é")
    assert normalize_text(f"  caf{decomposed}\n  au  ") == "café au"


# --------------------------------------------------------------------- is_human_text --------


@pytest.mark.parametrize(
    "value",
    [
        "9851227777 (Chief District Officer), 01-5435129 (Assistant)",
        "01-5365908",
        "(01) 5970330",
        "+968 24696883",
        "eonmuscat@mofa.gov.np",
        "https://daolalitpur.moha.gov.np",
        "राहदानी बनाउनका लागि आवश्यक कागजात",
        "e-passport application form",
        # Fees, durations, hours, dates: the facts a citizen acts on (review finding).
        "रु १०००",
        "रु. ५,०००",
        "शुल्क रु ५००० मात्र",
        "३५ दिन",
        "कार्यालय समय: १०:०० - ५:००",
        "२०८१/०५/१२",
        "2081/05/12",
        "Rs 100",
        "NPR 5000",
        "Rs. 5,000",
        "Fee: 1,000",
        "Rs.1000",
        "10:00 AM",
        "Kathmandu",
        "www.nepalpassport.gov.np",
        "१०००",
    ],
)
def test_human_text_kept(value):
    assert is_human_text(value, 3)


@pytest.mark.parametrize(
    "value",
    [
        "$undefined",
        "$L15",
        "flex items-center gap-2 py-2",
        "w-full [&_table]:border hover:bg-gray-200",
        "M12 2L2 7l10 5 10-5-10-5z",
        "0 0 24 24",
        "2024-08-30T11:22:13.748Z",
        "children",
        "nscW4C5_W8jmB06UQCXsb",
        "/ne",
        "static/chunks/app/layout-655ea.js",
        "https://verification1.example.test/_next/image.png",
        "https://verification1.nepalpassport.gov.npundefined/",
        "body{color:#000;margin:0}",
        "ne",
        "1 2 3",
        "3 5 7 9",
    ],
)
def test_non_text_rejected(value):
    assert not is_human_text(value, 3)


# ------------------------------------------------------------------------ payload ----------

STREAM = (
    '1:HL["/_next/static/css/a.css","style"]\n'
    '2:I[5751,["static/chunks/app/layout.js"],"Toaster"]\n'
    '7:["$","div",null,{"className":"flex items-center","children":"Hotline",'
    '"locations":[{"name":"District Office Lalitpur","contact":"9851227777 (Chief District '
    'Officer)","email":"dao@example.test","image":"$undefined","phone":"01-5435129"}]}]\n'
)


def test_payload_keeps_text_and_drops_keys_classes_imports_and_refs():
    blocks = payload_blocks(flight_page(STREAM), 3)
    assert blocks == [
        "Hotline",  # a Capitalised word is kept ("Kathmandu"); chrome removal deals with menus
        "District Office Lalitpur",
        "9851227777 (Chief District Officer)",
        "dao@example.test",
        "01-5435129",
    ]


def test_payload_string_cut_across_two_chunks_is_reassembled():
    cut = STREAM.index("9851227777") + 4  # in the middle of the phone number
    blocks = payload_blocks(flight_page(STREAM, split_at=cut), 3)
    assert "9851227777 (Chief District Officer)" in blocks


def test_payload_text_row_is_read_by_byte_length_and_split_into_blocks():
    fragment = "<p>राहदानी शुल्क</p><p>दस्तुर बुझाउनु पर्छ</p>"
    length = format(len(fragment.encode("utf-8")), "x")  # bytes, not characters
    stream = f'1c:T{length},{fragment}\n7:["$","p",null,{{"children":"Next row"}}]\n'
    assert payload_blocks(flight_page(stream), 3) == [
        "राहदानी शुल्क",
        "दस्तुर बुझाउनु पर्छ",
        "Next row",
    ]


def test_payload_html_string_goes_through_the_dom_splitter():
    stream = (
        '7:["$","div",null,{"dangerouslySetInnerHTML":'
        '{"__html":"<p>One <b>two</b></p><p>Three</p>"}}]\n'
    )
    assert payload_blocks(flight_page(stream), 3) == ["One two", "Three"]


def test_page_blocks_label_source_and_prefer_dom_copy():
    stream = '7:["$","p",null,{"children":"Shown text","note":"Only in payload text"}]\n'
    page = flight_page(stream, body="<p>Shown text</p>")
    assert page_blocks(page, 3) == [
        Block(DOM, "Shown text"),
        Block(PAYLOAD, "Only in payload text"),
    ]


# ----------------------------------------------------------------- embedded document --------


def test_document_url_from_dom_iframe_is_resolved_against_the_page():
    html = '<body><iframe src="/files/act.pdf"></iframe></body>'
    assert embedded_document_url(html, "https://x.test/pages/Act") == "https://x.test/files/act.pdf"


def test_document_url_from_payload_rich_text():
    fragment = f'<div class="raw-html-embed"><iframe src="{PDF}" width="100%"></iframe></div>'
    stream = "7:" + json.dumps({"dangerouslySetInnerHTML": {"__html": fragment}}) + "\n"
    assert embedded_document_url(flight_page(stream), "https://x.test/p") == PDF


def test_youtube_iframe_is_not_a_document():
    html = '<body><iframe src="https://www.youtube.com/embed/abc"></iframe></body>'
    assert embedded_document_url(html, "https://x.test/") is None


# --------------------------------------------------------------------------- chrome ---------


def _pages(n_total, chrome_on, shared_on=0):
    pages = []
    for i in range(n_total):
        blocks = [Block(DOM, f"unique {i}")]
        if i < chrome_on:
            blocks.append(Block(DOM, "menu"))
        if i < shared_on:
            blocks.append(Block(DOM, "faq"))
        pages.append(blocks)
    return pages


def test_chrome_is_detected_by_document_frequency():
    pages = _pages(10, chrome_on=9, shared_on=6)
    assert chrome_blocks(pages, 0.75) == {"menu"}
    assert chrome_blocks(pages, 0.5) == {"menu", "faq"}
    assert chrome_blocks([], 0.5) == set()


def test_text_repeated_inside_one_page_counts_once():
    pages = [[Block(DOM, "x"), Block(DOM, "x")], [Block(DOM, "y")]]
    assert chrome_blocks(pages, 1.0) == set()


def test_remove_chrome_counts_removed_and_segments_merge_by_source():
    blocks = [Block(DOM, "menu"), Block(DOM, "a"), Block(DOM, "b"), Block(PAYLOAD, "c")]
    kept, removed = remove_chrome(blocks, {"menu"})
    assert removed == 1
    assert to_segments(kept) == [
        {"source": DOM, "text": "a\nb"},
        {"source": PAYLOAD, "text": "c"},
    ]


# ----------------------------------------------------------------------------- CLI ----------

DOMAIN = "example.test"
RUN = "2026-01-01T000000Z"
SETTINGS_TOML = """
[sites."example.test".extraction]
chrome_df_share = 0.75
shared_df_share = 0.5
shared_flag = "shared_content"
chrome_min_pages = 10
df_gap_margin = 0.05
expected_chrome_blocks = 1
chrome_blocks_tolerance = 0.0
payload_min_chars = 3
short_text_chars = 40
short_text_flag = "short_text"
document_flag = "text_in_document"
"""
MENU = "Useful links: Ministry of Foreign Affairs"
LONG_ANSWER = "Bring your citizenship certificate and the receipt of the fee to the office."


def build_run(tmp_path, pages):
    """pages: list of (path, html, label). Returns (raw_run_dir, out_root, rules_path)."""
    raw = tmp_path / "raw" / DOMAIN / RUN
    raw.mkdir(parents=True)
    out_root = tmp_path / "processed"
    out_dir = out_root / DOMAIN / RUN
    out_dir.mkdir(parents=True)
    manifest, classification = [], []
    for i, (path, html, label) in enumerate(pages):
        sha = f"{i:064x}"
        (raw / f"{sha}.html").write_text(html, encoding="utf-8")
        url = f"https://{DOMAIN}{path}"
        manifest.append(
            {
                "url": url,
                "final_url": url,
                "status": 200,
                "content_type": "text/html; charset=utf-8",
                "body_sha256": sha,
                "stored_file": f"{sha}.html",
                "title_hint": None,
            }
        )
        classification.append({"url": url, "label": label, "reason": "has_content"})
    for target, rows in (
        (raw / "manifest.jsonl", manifest),
        (out_dir / "classification.jsonl", classification),
    ):
        target.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    rules = tmp_path / "rules.toml"
    rules.write_text(SETTINGS_TOML, encoding="utf-8")
    return raw, out_root, rules


def synthetic_pages():
    pages = []
    for i in range(12):
        body = f"<nav>{MENU}</nav><p>{LONG_ANSWER} Variant {i}.</p>"
        pages.append((f"/service/{i}", f"<html><body>{body}</body></html>", "keep_service"))
    news = f"<html><body><nav>{MENU}</nav><p>News</p></body></html>"
    pages.append(("/news/1", news, "skip"))
    tiny = f"<html><body><nav>{MENU}</nav><p>Hi</p></body></html>"
    pages.append(("/tiny", tiny, "keep_service"))
    shell = f'<html><body><nav>{MENU}</nav><iframe src="{PDF}"></iframe></body></html>'
    pages.append(("/pages/Act", shell, "keep_service"))
    return pages


def load_index(out_root):
    path = out_root / DOMAIN / RUN / "text" / "index.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_cli_removes_chrome_reconciles_flags_and_is_idempotent(tmp_path):
    raw, out_root, rules = build_run(tmp_path, synthetic_pages())
    extract_run.run(raw, rules, out_root, raw_root_dir=raw.parent.parent)
    index = load_index(out_root)

    assert len(index) == 14  # 12 services + tiny + shell; the skipped news page is not extracted
    text_dir = out_root / DOMAIN / RUN / "text"
    assert len([p for p in text_dir.glob("*.json") if len(p.stem) == 64]) == 14
    assert (text_dir / "shared_blocks.json").is_file()

    # The menu is in no record, and no block is on more than the chrome share of records.
    seen_in = {}
    for record in index:
        full = json.loads((text_dir / f"{record['body_sha256']}.json").read_text(encoding="utf-8"))
        assert MENU not in "".join(s["text"] for s in full["segments"])
        for segment in full["segments"]:
            for block in segment["text"].split("\n"):
                seen_in.setdefault(block, set()).add(record["url"])
    assert max(len(urls) for urls in seen_in.values()) / len(index) < 0.75

    by_url = {r["url"].rsplit("/", 1)[-1]: r for r in index}
    assert by_url["Act"]["document_url"] == PDF
    assert by_url["Act"]["flags"] == ["text_in_document"]  # empty on purpose, not short_text
    assert by_url["tiny"]["flags"] == ["short_text"]
    assert by_url["0"]["flags"] == [] and by_url["0"]["blocks_removed"] == 1
    assert by_url["0"]["char_count"] == len(f"{LONG_ANSWER} Variant 0.")

    before = {p.name: p.read_bytes() for p in text_dir.iterdir()}
    extract_run.run(raw, rules, out_root, raw_root_dir=raw.parent.parent)
    assert {p.name: p.read_bytes() for p in text_dir.iterdir()} == before


def test_cli_writes_shared_blocks_file_for_dedup(tmp_path):
    pages = []
    for i in range(12):
        faq = "<p>Whole FAQ answer text repeated on most pages.</p>" if i < 7 else ""
        html = f"<html><body><nav>{MENU}</nav>{faq}<p>Own {i}</p></body></html>"
        pages.append((f"/p/{i}", html, "keep_service"))
    raw, out_root, rules = build_run(tmp_path, pages)
    extract_run.run(raw, rules, out_root, raw_root_dir=raw.parent.parent)
    doc = json.loads((out_root / DOMAIN / RUN / "text" / "shared_blocks.json").read_text("utf-8"))
    assert [b["text"] for b in doc["blocks"]] == ["Whole FAQ answer text repeated on most pages."]
    block = doc["blocks"][0]
    assert block["kept_pages"] == 7 and len(block["sha256"]) == 64
    assert doc["pool_pages"] == 12


def test_cli_fails_when_a_block_sits_near_the_chrome_threshold(tmp_path):
    # FAQ on 9 of 12 pages = 0.75 = exactly the threshold: the 0.05 margin must fire.
    pages = []
    for i in range(12):
        faq = "<p>Borderline FAQ text on three quarters of pages.</p>" if i < 9 else ""
        html = f"<html><body><nav>{MENU}</nav>{faq}<p>Own {i}</p></body></html>"
        pages.append((f"/p/{i}", html, "keep_service"))
    raw, out_root, rules = build_run(tmp_path, pages)
    with pytest.raises(extract_run.ExtractionError, match="within 0.05"):
        extract_run.run(raw, rules, out_root, raw_root_dir=raw.parent.parent)


def test_cli_fails_when_chrome_block_count_deviates(tmp_path):
    raw, out_root, rules = build_run(tmp_path, synthetic_pages())
    rules.write_text(SETTINGS_TOML.replace("expected_chrome_blocks = 1", "expected_chrome_blocks = 50"))
    with pytest.raises(extract_run.ExtractionError, match="chrome blocks, expected"):
        extract_run.run(raw, rules, out_root, raw_root_dir=raw.parent.parent)


def test_failed_run_keeps_previous_output_and_only_deletes_its_own_files(tmp_path):
    raw, out_root, rules = build_run(tmp_path, synthetic_pages())
    extract_run.run(raw, rules, out_root, raw_root_dir=raw.parent.parent)
    text_dir = out_root / DOMAIN / RUN / "text"
    first = {p.name: p.read_bytes() for p in text_dir.iterdir()}
    hand_placed = text_dir / "notes.json"
    hand_placed.write_text("{}", encoding="utf-8")
    stale = text_dir / ("f" * 64 + ".json")
    stale.write_text("{}", encoding="utf-8")
    # A file is "ours to delete" only if OUR previous index lists it. This one is listed (a record
    # the last run wrote that the next run no longer produces); `foreign` looks the same but is
    # not listed, like a record written by the document extractor (007b).
    foreign = text_dir / ("e" * 64 + ".json")
    foreign.write_text("{}", encoding="utf-8")
    index_line = json.dumps({"body_sha256": "f" * 64}) + "\n"
    with (text_dir / "index.jsonl").open("a", encoding="utf-8", newline="") as handle:
        handle.write(index_line)
    # A failing run (guard fires before any write) must leave everything as it was.
    rules.write_text(SETTINGS_TOML.replace("expected_chrome_blocks = 1", "expected_chrome_blocks = 50"))
    with pytest.raises(extract_run.ExtractionError):
        extract_run.run(raw, rules, out_root, raw_root_dir=raw.parent.parent)
    assert stale.exists() and {p.name for p in text_dir.iterdir()} >= set(first)
    # A good run removes the stale own-pattern file but never the hand-placed one.
    rules.write_text(SETTINGS_TOML)
    extract_run.run(raw, rules, out_root, raw_root_dir=raw.parent.parent)
    assert not stale.exists() and hand_placed.exists() and foreign.exists()


def test_cli_refuses_to_write_inside_the_raw_run(tmp_path):
    raw, _, rules = build_run(tmp_path, synthetic_pages())
    # out_root/<domain>/<run> resolves to the raw run itself.
    with pytest.raises(extract_run.ExtractionError, match="raw run directory"):
        extract_run.run(raw, rules, out_root=raw.parent.parent, raw_root_dir=raw.parent.parent)


def test_main_without_classification_says_run_step_006(tmp_path, capsys):
    raw, out_root, rules = build_run(tmp_path, synthetic_pages())
    (out_root / DOMAIN / RUN / "classification.jsonl").unlink()
    # main() has no out_root or raw_root_dir argument, so point BOTH roots at the temp dirs:
    # the run-directory guard compares the path given against the raw root as well.
    import os

    os.environ["SARAL_PROCESSED_DIR"] = str(out_root)
    os.environ["SARAL_RAW_DIR"] = str(raw.parent.parent)
    try:
        with pytest.raises(SystemExit):
            extract_run.main([str(raw), "--rules", str(rules)])
    finally:
        del os.environ["SARAL_PROCESSED_DIR"]
        del os.environ["SARAL_RAW_DIR"]
    assert "Run step 006 first" in capsys.readouterr().err


def test_cli_keeps_repeated_but_not_chrome_text_and_flags_it(tmp_path):
    pages = []
    for i in range(12):
        faq = "<p>Whole FAQ answer text repeated on most pages.</p>" if i < 7 else ""
        html = f"<html><body><nav>{MENU}</nav>{faq}<p>Own {i}</p></body></html>"
        pages.append((f"/p/{i}", html, "keep_service"))
    raw, out_root, rules = build_run(tmp_path, pages)
    extract_run.run(raw, rules, out_root, raw_root_dir=raw.parent.parent)
    index = {r["url"].rsplit("/", 1)[-1]: r for r in load_index(out_root)}
    assert "shared_content" in index["0"]["flags"] and index["0"]["shared_chars"] > 0
    assert "shared_content" not in index["11"]["flags"]


def test_cli_payload_only_text_is_recorded_with_payload_source(tmp_path):
    stream = '7:["$","div",null,{"contact":"9851227777 (Chief District Officer)"}]\n'
    pages = synthetic_pages()
    pages[0] = ("/service/0", flight_page(stream, body=f"<nav>{MENU}</nav>"), "keep_service")
    raw, out_root, rules = build_run(tmp_path, pages)
    extract_run.run(raw, rules, out_root, raw_root_dir=raw.parent.parent)
    sha = f"{0:064x}"
    path = out_root / DOMAIN / RUN / "text" / f"{sha}.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    assert record["segments"] == [
        {"source": "payload", "text": "9851227777 (Chief District Officer)"}
    ]


def test_cli_refuses_when_too_few_pages_for_document_frequency(tmp_path):
    raw, out_root, rules = build_run(tmp_path, synthetic_pages()[:5])
    with pytest.raises(extract_run.ExtractionError, match="chrome_min_pages"):
        extract_run.run(raw, rules, out_root, raw_root_dir=raw.parent.parent)


def test_cli_raises_when_classification_does_not_match_manifest(tmp_path):
    raw, out_root, rules = build_run(tmp_path, synthetic_pages())
    path = out_root / DOMAIN / RUN / "classification.jsonl"
    lines = path.read_text(encoding="utf-8").splitlines()
    path.write_text("\n".join(lines[:-1]) + "\n", encoding="utf-8")
    with pytest.raises(extract_run.ExtractionError, match="does not match"):
        extract_run.run(raw, rules, out_root, raw_root_dir=raw.parent.parent)


def _share_one_body(raw: Path) -> tuple[str, str]:
    """Make the second kept page serve the first one's body. Returns (canonical, duplicate) URL."""
    manifest = raw / "manifest.jsonl"
    rows = [json.loads(line) for line in manifest.read_text(encoding="utf-8").splitlines()]
    rows[1]["body_sha256"], rows[1]["stored_file"] = rows[0]["body_sha256"], rows[0]["stored_file"]
    manifest.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return rows[0]["url"], rows[1]["url"]


def test_two_kept_items_sharing_a_body_give_one_record_carrying_both_urls(tmp_path):
    """It used to raise. 11 of 17 Phase 1 sites do this -- immigration.gov.np 173 times -- so
    refusing meant refusing most of the corpus. One record per body (two would overwrite each
    other's <sha>.json) with every URL kept, which is what dedup.group_exact_duplicates reads
    and what CLAUDE.md rule 4 asks for: one canonical copy, the other URLs recorded.
    """
    raw, out_root, rules = build_run(tmp_path, synthetic_pages())
    canonical, duplicate = _share_one_body(raw)
    extract_run.run(raw, rules, out_root, raw_root_dir=raw.parent.parent)

    records = [
        json.loads(line)
        for line in (out_root / DOMAIN / RUN / "text" / "index.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    shared = [r for r in records if r["url"] == canonical]
    assert len(shared) == 1, "one body must produce exactly one record"
    assert shared[0]["duplicate_urls"] == [duplicate]
    # The duplicate must NOT appear as a record of its own: that is the overwrite being avoided.
    assert not [r for r in records if r["url"] == duplicate]


def test_a_record_without_duplicates_has_no_duplicate_urls_key(tmp_path):
    # The field appears only when there is something to record, so an unchanged corpus produces
    # byte-identical records to before this change.
    raw, out_root, rules = build_run(tmp_path, synthetic_pages())
    extract_run.run(raw, rules, out_root, raw_root_dir=raw.parent.parent)
    records = [
        json.loads(line)
        for line in (out_root / DOMAIN / RUN / "text" / "index.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    assert records and not any("duplicate_urls" in r for r in records)


def test_three_urls_on_one_body_are_all_kept_and_sorted(tmp_path):
    raw, out_root, rules = build_run(tmp_path, synthetic_pages())
    manifest = raw / "manifest.jsonl"
    rows = [json.loads(line) for line in manifest.read_text(encoding="utf-8").splitlines()]
    for i in (1, 2):
        rows[i]["body_sha256"] = rows[0]["body_sha256"]
        rows[i]["stored_file"] = rows[0]["stored_file"]
    manifest.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    extract_run.run(raw, rules, out_root, raw_root_dir=raw.parent.parent)
    records = [
        json.loads(line)
        for line in (out_root / DOMAIN / RUN / "text" / "index.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    shared = next(r for r in records if r["url"] == rows[0]["url"])
    assert shared["duplicate_urls"] == sorted([rows[1]["url"], rows[2]["url"]])


# ---------------------------------------------------------------------------- config --------


def test_real_site_rules_define_extraction_settings():
    settings = load_extraction_settings("nepalpassport.gov.np")
    assert 0 < settings.shared_df_share < settings.chrome_df_share <= 1
    assert settings.document_flag == "text_in_document"


def test_real_config_keeps_the_faq_block_and_removes_chrome():
    """Pins the 0.75 decision against the REAL toml: a revert to 0.5 would delete every FAQ
    answer of nepalpassport.gov.np, and only this test would notice. The synthetic corpus
    mirrors the measured histogram: 100% chrome, one 88% block, the FAQ at 64%, unique text."""
    settings = load_extraction_settings("nepalpassport.gov.np")
    pages = []
    for i in range(100):
        blocks = [Block(DOM, f"unique {i}"), Block(DOM, "menu")]
        if i < 88:
            blocks.append(Block(DOM, "Department of Passports"))
        if i < 64:
            blocks.append(Block(DOM, "faq answer"))
        pages.append(blocks)
    chrome = chrome_blocks(pages, settings.chrome_df_share)
    assert chrome == {"menu", "Department of Passports"}
    assert "faq answer" not in chrome
    assert chrome_blocks(pages, settings.shared_df_share) >= {"faq answer"}
    # ...and the known-good histogram does not trip the gap guard.
    assert not threshold_gap_violations(
        document_frequency(pages), settings.chrome_df_share, settings.df_gap_margin
    )


def test_gap_guard_fires_when_the_faq_drifts_toward_the_threshold():
    pages = [[Block(DOM, "faq")] if i < 72 else [Block(DOM, f"u{i}")] for i in range(100)]
    hits = threshold_gap_violations(document_frequency(pages), 0.75, 0.05)
    assert [t for t, _ in hits] == ["faq"]


def test_extraction_settings_missing_key_is_an_error(tmp_path):
    rules = tmp_path / "r.toml"
    rules.write_text('[sites."a.test".extraction]\nchrome_df_share = 0.5\n', encoding="utf-8")
    with pytest.raises(SiteConfigError, match="missing"):
        load_extraction_settings("a.test", rules)
