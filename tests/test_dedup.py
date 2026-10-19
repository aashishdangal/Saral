"""Offline tests for processing/dedup.py and dedup_run.py (step 010a).

Every fixture is built here: no data/ and no government files. The CLI tests write a tiny fake
processed run (HTML pages that embed the same FAQ, a PDF with an OCR record, a quarantined Preeti
record) inside tmp_path. Each test names the rule it guards; the comments say what a broken rule
would look like, so a reader can see that the test can fail.
"""

from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path

import pytest

from processing import dedup, dedup_run
from processing.dedup import (
    DedupError,
    build_plan,
    check_blocks,
    choose_authoritative,
    group_exact_duplicates,
    jaccard,
    near_duplicate_pairs,
    plan_shared_collapse,
    shingles,
)
from processing.extract_run import ExtractionError
from processing.site_rules import DedupSettings, SiteConfigError, load_dedup_settings

DOMAIN = "example.gov.test"
RUN = "2026-01-01T000000Z"


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def block(text: str) -> dict:
    return {"sha256": sha(text), "page_share": 0.64, "kept_pages": 3, "text": text}


# The shared body: one line per block, as 007a produces them (a block never contains a newline).
FAQ = [
    block("Q1 राहदानी कति दिनमा बन्छ? A1 तोकिएको समयमा"),
    block("Q2 how to renew? A2 apply online"),
    block("Q3 fee? A3 see the schedule"),
]
SHARED_TEXTS = [b["text"] for b in FAQ]


def html(url: str, own: str, carries=(0, 1, 2), title: str | None = None) -> dict:
    """An index row plus the page text 007a would have produced: own text, then the FAQ blocks."""
    lines = ([own] if own else []) + [SHARED_TEXTS[i] for i in carries]
    return {
        "url": url,
        "title_hint": title or url,
        "body_sha256": sha(url),
        "kind": "html",
        "text": "\n".join(lines),
    }


def document(url: str, text: str) -> dict:
    return {
        "url": url,
        "title_hint": url,
        "body_sha256": sha(url),
        "kind": "document",
        "text": text,
    }


def words(prefix: str, count: int) -> str:
    return " ".join(f"{prefix}{i}" for i in range(count))


def build(records, ocr=None, preeti=None, routes=None, **overrides):
    """build_plan with 008c routes inferred from the sidecars, unless a test passes its own.

    HTML pages get "usable" here the way dedup_run.load_routes gives them (008c does not route them).
    """
    ocr, preeti = ocr or {}, preeti or {}
    if routes is None:
        routes = {
            r["body_sha256"]: "ocr"
            if r["body_sha256"] in ocr
            else "preeti_convert"
            if r["body_sha256"] in preeti
            else "usable"
            for r in records
        }
    args = {"shingle_words": 3, "near_duplicate_jaccard": 0.5, "min_shingles": 5}
    args.update(overrides)
    return build_plan(records, FAQ, ocr, preeti, routes, **args)


# ------------------------------------------------------------------ exact duplicates ----------


def test_exact_duplicates_are_grouped_by_hash_with_every_url_kept_and_sorted():
    rows = [
        {"url": "https://x.test/b", "body_sha256": "h1"},
        {"url": "https://x.test/a", "body_sha256": "h1"},
        {"url": "https://x.test/a", "body_sha256": "h1"},  # the same URL twice is one URL
        {"url": "https://x.test/c", "body_sha256": "h2"},
    ]
    groups = group_exact_duplicates(rows)
    assert groups == {"h1": ["https://x.test/a", "https://x.test/b"], "h2": ["https://x.test/c"]}


def test_an_exact_duplicate_becomes_one_entry_whose_aliases_hold_the_other_urls():
    first = html("https://x.test/a", "same body")
    # Several copies, so a result in set order would almost surely differ from sorted order.
    copies = [{**first, "url": f"https://x.test/{name}"} for name in "hbfdgce"]
    plan = build(copies + [first])
    assert list(plan["records"]) == [first["body_sha256"]]
    entry = plan["records"][first["body_sha256"]]
    assert entry["url"] == "https://x.test/a"  # lowest URL is canonical, whatever the input order
    assert entry["duplicate_urls"] == [f"https://x.test/{name}" for name in "bcdefgh"]
    assert plan["counts"]["exact_duplicate_groups"] == 1


# ------------------------------------------------------------------ the shared body -----------


def test_check_blocks_rejects_a_hash_that_does_not_match_its_text():
    bad = {**FAQ[0], "sha256": sha("something else")}
    with pytest.raises(DedupError, match="does not match"):
        check_blocks([bad, FAQ[1]])


def test_check_blocks_rejects_a_block_with_a_newline():
    text = "line one\nline two"
    with pytest.raises(DedupError, match="newline"):
        check_blocks([block(text)])


def test_canonical_is_the_carrier_with_the_most_unique_text():
    carriers = {
        "aaa": "\n".join(["short"] + SHARED_TEXTS),
        "bbb": "\n".join(["a much longer page-specific text"] + SHARED_TEXTS),
        "ccc": "\n".join(["medium text"] + SHARED_TEXTS),
    }
    result = plan_shared_collapse(carriers, FAQ)
    # "aaa" has the lowest hash, so picking by hash alone would choose it: the length rule decides.
    assert result["canonical_sha256"] == "bbb"


def test_a_tie_in_unique_text_goes_to_the_lowest_hash_in_any_input_order():
    text = "\n".join(["same length"] + SHARED_TEXTS)
    shas = ["ddd", "bbb", "ccc", "aaa"]
    picks = set()
    for _ in range(10):
        random.shuffle(shas)
        picks.add(plan_shared_collapse({s: text for s in shas}, FAQ)["canonical_sha256"])
    assert picks == {"aaa"}


def test_strip_lists_name_every_block_for_every_non_canonical_carrier():
    carriers = {
        "aaa": "\n".join(["tiny"] + SHARED_TEXTS),
        "bbb": "\n".join(["the longest own text"] + SHARED_TEXTS),
    }
    result = plan_shared_collapse(carriers, FAQ)
    assert result["canonical_sha256"] == "bbb"
    assert result["strip"] == {"aaa": sorted(b["sha256"] for b in FAQ)}
    assert result["alias_shas"] == ["aaa"]


def test_a_block_the_canonical_record_lacks_is_never_stripped_from_the_others():
    # "big" is canonical but does not carry block 2; "small" does. Stripping block 2 from "small"
    # would delete the only copy of that text.
    carriers = {
        "big": "\n".join(["lots of own text here"] + SHARED_TEXTS[:2]),
        "small": "\n".join(["x"] + SHARED_TEXTS),
    }
    result = plan_shared_collapse(carriers, FAQ)
    assert result["canonical_sha256"] == "big"
    assert result["strip"]["small"] == sorted(b["sha256"] for b in FAQ[:2])
    assert FAQ[2]["sha256"] not in result["strip"]["small"]


def test_no_carriers_means_no_canonical_and_nothing_stripped():
    result = plan_shared_collapse({"aaa": "own text only"}, FAQ)
    assert result == {"canonical_sha256": None, "strip": {}, "alias_shas": []}


def test_the_shared_body_is_kept_once_and_every_carrier_url_is_listed_on_the_owner():
    pages = [
        html("https://x.test/p1", "short"),
        html("https://x.test/p2", "the page with the most text of its own"),
        html("https://x.test/p3", "medium text"),
        html("https://x.test/other", "no faq here", carries=()),
    ]
    plan = build(pages)
    entries = plan["records"]
    canonical = entries[sha("https://x.test/p2")]
    assert canonical["holds_shared_body"] is True
    assert canonical["strip_block_shas"] == []
    assert canonical["reason"] == dedup.REASON_CANONICAL_SHARED
    # Different pages that embed the same body: NOT duplicates, so not in `duplicate_urls`.
    assert canonical["shared_body_carrier_urls"] == ["https://x.test/p1", "https://x.test/p3"]
    assert canonical["duplicate_urls"] == []
    for url in ("https://x.test/p1", "https://x.test/p3"):
        carrier = entries[sha(url)]
        assert carrier["holds_shared_body"] is False
        assert carrier["strip_block_shas"] == sorted(b["sha256"] for b in FAQ)
        assert carrier["include_in_chunking"] is True  # it still has its own text to chunk
    outsider = entries[sha("https://x.test/other")]
    assert outsider["strip_block_shas"] == [] and outsider["shared_body_carrier_urls"] == []
    assert outsider["holds_shared_body"] is False  # "not stripped" is not "owns the shared body"
    assert plan["shared_body"]["canonical_url"] == "https://x.test/p2"


def test_no_url_is_lost_and_the_character_accounts_add_up():
    pages = [html(f"https://x.test/p{i}", words("own", i + 3)) for i in range(4)]
    plan = build(pages + [document("https://x.test/d.pdf", words("doc", 30))])
    listed = {e["url"] for e in plan["records"].values()}
    listed |= {
        u
        for e in plan["records"].values()
        for u in e["duplicate_urls"] + e["shared_body_carrier_urls"]
    }
    assert listed == {r["url"] for r in pages} | {"https://x.test/d.pdf"}
    c = plan["counts"]
    assert c["chars_before"] == c["chars_after"] + c["chars_stripped"] + c["chars_excluded"]
    # 3 carriers each lose the whole FAQ (the 4th keeps it): exactly 3 copies of it are stripped,
    # together with the newline that joined each block to the text before it.
    faq_chars = sum(len(t) for t in SHARED_TEXTS)
    assert c["chars_stripped"] == 3 * (faq_chars + len(SHARED_TEXTS))


def test_a_pdf_line_equal_to_an_faq_block_is_not_stripped():
    # The shared body is HTML payload text. A PDF that happens to contain the same line keeps it.
    # The page has more own text, so it is the canonical carrier; if the PDF were scanned too it
    # would count as a second carrier and lose that line.
    pdf = document("https://x.test/d.pdf", SHARED_TEXTS[0] + "\nrest of the pdf")
    plan = build([html("https://x.test/p1", words("own", 30)), pdf])
    entry = plan["records"][pdf["body_sha256"]]
    assert entry["strip_block_shas"] == []
    assert entry["holds_shared_body"] is False  # the page owns it; the PDF just kept its own line
    assert plan["shared_body"]["canonical_url"] == "https://x.test/p1"


# ------------------------------------------------------------- which text is authoritative -----


def test_ocr_beats_a_damaged_text_layer():
    damaged = document("https://x.test/scan.pdf", "ilqrf,ffirfirRrfr hgqflthfhqfhq " * 20)
    ocr = {damaged["body_sha256"]: {"text": "नेपाल सरकार गृह मन्त्रालय", "complete": True}}
    plan = build([damaged], ocr=ocr)
    entry = plan["records"][damaged["body_sha256"]]
    assert entry["authoritative_text"] == "ocr"
    assert entry["include_in_chunking"] is True
    assert entry["reason"] == dedup.REASON_OCR
    # The accounting is done on the OCR text, not on the junk layer it replaces.
    assert plan["counts"]["chars_before"] == len("नेपाल सरकार गृह मन्त्रालय")


def test_an_ocr_run_that_missed_pages_does_not_replace_the_text_layer():
    scan = document("https://x.test/scan.pdf", "text layer")
    ocr = {scan["body_sha256"]: {"text": "partial", "complete": False}}
    entry = build([scan], ocr=ocr)["records"][scan["body_sha256"]]
    assert (entry["authoritative_text"], entry["include_in_chunking"]) == ("ocr", False)
    assert entry["reason"] == dedup.REASON_OCR_INCOMPLETE


def test_a_preeti_record_that_is_not_safe_is_quarantined_and_excluded():
    legacy = document("https://x.test/preeti.pdf", "g]kfn ;/sf/")
    preeti = {legacy["body_sha256"]: {"text": "नेपाल सरकार", "safe_to_chunk": False}}
    plan = build([legacy], preeti=preeti)
    entry = plan["records"][legacy["body_sha256"]]
    assert entry["authoritative_text"] == "preeti"
    assert entry["include_in_chunking"] is False
    assert entry["reason"] == "quarantined"
    assert plan["counts"]["excluded_from_chunking"] == 1
    assert plan["counts"]["chars_excluded"] == len("नेपाल सरकार")
    assert plan["counts"]["chars_after"] == 0


def test_a_missing_safe_to_chunk_is_treated_as_unsafe():
    # Fail closed: an unknown is not a yes.
    unsafe = choose_authoritative("preeti_convert", None, {"text": "x"})
    assert unsafe["include_in_chunking"] is False


def test_a_safe_preeti_conversion_is_included_and_plain_text_is_the_default():
    assert choose_authoritative("preeti_convert", None, {"safe_to_chunk": True}) == {
        "authoritative_text": "preeti",
        "include_in_chunking": True,
        "reason": dedup.REASON_PREETI,
    }
    assert choose_authoritative("usable", None, None)["authoritative_text"] == "text"


# ------------------------------- fail closed when a repair 008c asked for did not arrive --------


def test_a_document_routed_to_ocr_with_no_ocr_record_is_excluded_not_chunked():
    # The fail-open path: the text layer is junk, 009 skipped the file, and without the route the
    # junk would be chunked as plain "unique_text".
    junk = document("https://x.test/scan.pdf", "ilqrf,ffirfirRrfr hgqflthfhqfhq " * 20)
    plan = build([junk], routes={junk["body_sha256"]: "ocr"})
    entry = plan["records"][junk["body_sha256"]]
    assert entry["include_in_chunking"] is False
    assert entry["reason"] == dedup.REASON_OCR_MISSING == "ocr_missing"
    assert plan["counts"]["chars_after"] == 0
    assert plan["counts"]["reasons"] == {"ocr_missing": 1}


def test_a_document_routed_to_preeti_with_no_preeti_record_is_excluded_not_chunked():
    legacy = document("https://x.test/preeti.pdf", "g]kfn ;/sf/ " * 20)
    plan = build([legacy], routes={legacy["body_sha256"]: "preeti_convert"})
    entry = plan["records"][legacy["body_sha256"]]
    assert entry["include_in_chunking"] is False
    assert entry["reason"] == dedup.REASON_PREETI_MISSING == "preeti_missing"
    assert plan["counts"]["chars_after"] == 0


def test_a_document_that_008c_never_routed_is_excluded_without_stopping_the_plan():
    unrouted = document("https://x.test/unrouted.pdf", words("doc", 30))
    fine = document("https://x.test/fine.pdf", words("fine", 30))
    plan = build([unrouted, fine], routes={fine["body_sha256"]: "usable"})  # none for unrouted
    assert plan["records"][unrouted["body_sha256"]]["reason"] == dedup.REASON_ROUTE_UNKNOWN
    assert plan["records"][unrouted["body_sha256"]]["include_in_chunking"] is False
    assert plan["records"][fine["body_sha256"]]["include_in_chunking"] is True  # run not blocked


def test_a_route_this_code_does_not_know_is_treated_as_unrouted():
    assert choose_authoritative("something_new", None, None)["include_in_chunking"] is False


def test_build_plan_has_no_html_special_case_so_an_unrouted_page_is_excluded():
    # The "HTML is usable when 008c is silent" rule lives in dedup_run.load_routes. build_plan
    # trusts the routes it is given for every record, so a hard-coded HTML exemption (which would
    # override a real 008c verdict) cannot come back unnoticed.
    page = html("https://x.test/p", words("own", 10))
    entry = build([page], routes={})["records"][page["body_sha256"]]
    assert (entry["include_in_chunking"], entry["reason"]) == (False, dedup.REASON_ROUTE_UNKNOWN)
    routed = build([page], routes={page["body_sha256"]: "ocr"})["records"][page["body_sha256"]]
    assert routed["include_in_chunking"] is False  # 008c's verdict is honoured, not overridden


def test_a_usable_document_without_sidecars_is_still_chunked():
    doc = document("https://x.test/ok.pdf", words("ok", 30))
    entry = build([doc], routes={doc["body_sha256"]: "usable"})["records"][doc["body_sha256"]]
    assert (entry["include_in_chunking"], entry["reason"]) == (True, dedup.REASON_UNIQUE)


def test_reason_counts_summarise_the_records():
    pages = [html(f"https://x.test/p{i}", words("own", i + 3)) for i in range(3)]
    legacy = document("https://x.test/preeti.pdf", "g]kfn")
    preeti = {legacy["body_sha256"]: {"text": "नेपाल", "safe_to_chunk": False}}
    reasons = build([*pages, legacy], preeti=preeti)["counts"]["reasons"]
    assert reasons == {"canonical_shared_body": 1, "quarantined": 1, "shared_body_stripped": 2}


# ------------------------------------------------------------------- near-duplicates ----------


def test_shingles_ignore_the_danda_and_keep_devanagari_words_whole():
    assert shingles("राहदानी बनाउन कति लाग्छ।", 2) == shingles("राहदानी बनाउन कति लाग्छ", 2)
    assert ("राहदानी", "बनाउन") in shingles("राहदानी बनाउन कति लाग्छ", 2)
    assert jaccard({1, 2, 3}, {2, 3, 4}) == 0.5
    assert jaccard(set(), {1}) == 0.0


def test_near_duplicates_are_reported_but_never_collapsed():
    # Two charters that differ in one word, e.g. a fee: this is the superseded-fee risk.
    old = document("https://x.test/charter-2080.pdf", words("w", 40))
    new = document("https://x.test/charter-2083.pdf", words("w", 40).replace("w10", "CHANGED"))
    other = document("https://x.test/unrelated.pdf", words("z", 40))
    plan = build([old, new, other])
    assert [(p["a_sha256"], p["b_sha256"]) for p in plan["near_duplicate_pairs"]] == [
        tuple(sorted((old["body_sha256"], new["body_sha256"])))
    ]
    assert 0.5 < plan["near_duplicate_pairs"][0]["jaccard"] < 1.0
    # Both stay: separate entries, both chunked, no alias between them.
    for record in (old, new):
        entry = plan["records"][record["body_sha256"]]
        assert (
            entry["holds_shared_body"],
            entry["include_in_chunking"],
            entry["duplicate_urls"],
            entry["shared_body_carrier_urls"],
        ) == (False, True, [], [])
        assert entry["strip_block_shas"] == []
    assert plan["counts"]["chars_after"] == plan["counts"]["chars_before"]


def test_near_duplicates_are_scored_on_text_without_the_shared_body():
    # Two pages with different own text but the same FAQ look similar only if the FAQ is counted.
    # Each page has 5 shingles of its own (enough to be compared) and shares ~12 FAQ shingles with
    # the other. Counting the FAQ would score them ~0.55, over the 0.5 bar; without it they score 0.
    a = html("https://x.test/a", words("a", 7))
    b = html("https://x.test/b", words("b", 7))
    assert build([a, b])["records"][a["body_sha256"]]["strip_block_shas"] != []  # they do share it
    assert build([a, b])["near_duplicate_pairs"] == []


def test_texts_below_the_shingle_floor_are_not_compared():
    # Identical stubs ("No contents found.") score 1.0 and mean nothing.
    texts = {"s1": "No contents found.", "s2": "No contents found."}
    assert near_duplicate_pairs(texts, 3, 0.5, min_shingles=1) != []
    assert near_duplicate_pairs(texts, 3, 0.5, min_shingles=5) == []


# ------------------------------------------------------------------------ determinism ---------


def test_an_excluded_record_is_left_out_of_the_near_duplicate_comparison():
    text = words("same", 30)
    good = document("https://x.test/good.pdf", text)
    bad = document("https://x.test/bad.pdf", text)  # identical text, but it will be excluded
    routes = {good["body_sha256"]: "usable", bad["body_sha256"]: "ocr"}  # no OCR record: excluded
    plan = build([good, bad], routes=routes)
    assert plan["records"][bad["body_sha256"]]["include_in_chunking"] is False
    assert plan["near_duplicate_pairs"] == []  # without the exclusion this would be a 1.0 pair
    assert plan["counts"]["records_compared_for_near_duplicates"] == 1


def test_the_plan_does_not_depend_on_input_order():
    records = [html(f"https://x.test/p{i}", words("own", 5 + (i % 3))) for i in range(6)]
    records.append(document("https://x.test/d.pdf", words("doc", 30)))
    shuffled = records[:]
    random.Random(7).shuffle(shuffled)
    first = json.dumps(build(records), sort_keys=True, ensure_ascii=False)
    assert json.dumps(build(shuffled), sort_keys=True, ensure_ascii=False) == first


# ----------------------------------------------------------------------------- the CLI --------

SETTINGS = DedupSettings(
    near_duplicate_jaccard=0.5,
    shingle_words=3,
    min_shingles=5,
    expected_shared_blocks=len(FAQ),
    expected_shared_chars=sum(len(t) for t in SHARED_TEXTS),
)


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )


def write_index(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
        encoding="utf-8",
        newline="\n",
    )


def make_run(processed: Path) -> Path:
    """HTML pages with a shared FAQ, a scan with an OCR record, a quarantined Preeti PDF."""
    out = processed / DOMAIN / RUN
    text_dir = out / "text"
    pages = [html(f"https://{DOMAIN}/process/{i}", words("own", 5 + 3 * i)) for i in range(3)]
    write_index(
        text_dir / "index.jsonl",
        [{k: p[k] for k in ("url", "title_hint", "body_sha256")} for p in pages],
    )
    for page in pages:
        write_json(
            text_dir / f"{page['body_sha256']}.json",
            {"segments": [{"source": "dom", "text": page["text"]}]},
        )

    scan = document(f"https://{DOMAIN}/uploads/scan.pdf", "")
    legacy = document(f"https://{DOMAIN}/uploads/legacy.pdf", "")
    index = []
    for doc, junk in ((scan, "ilqrf,ffirfirRrfr " * 10), (legacy, "g]kfn ;/sf/ " * 10)):
        index.append({k: doc[k] for k in ("url", "title_hint", "body_sha256")})
        write_json(
            text_dir / f"{doc['body_sha256']}.json",
            {"kind": "pdf", "pages": [{"text": junk}]},
        )
    write_index(text_dir / "index_documents.jsonl", index)
    write_json(text_dir / "shared_blocks.json", {"pool_pages": 9, "blocks": FAQ})

    ocr_dir, preeti_dir = out / "ocr", out / "preeti"
    write_index(ocr_dir / "index.jsonl", [{"body_sha256": scan["body_sha256"]}])
    write_json(
        ocr_dir / f"{scan['body_sha256']}.json",
        {"complete": True, "pages": [{"text": "नेपाल सरकार " * 8}]},
    )
    write_index(preeti_dir / "index.jsonl", [{"body_sha256": legacy["body_sha256"]}])
    write_json(
        preeti_dir / f"{legacy['body_sha256']}.json",
        {"safe_to_chunk": False, "pages": [{"text": "नेपाल सरकार " * 8}]},
    )
    # 008c's routes.json: the scan needs OCR, the legacy PDF needs Preeti conversion.
    write_json(
        out / "quality" / "routes.json",
        {
            scan["body_sha256"]: {"url": scan["url"], "route": "ocr"},
            legacy["body_sha256"]: {"url": legacy["url"], "route": "preeti_convert"},
        },
    )
    return out


def run_cli(tmp_path: Path, settings: DedupSettings = SETTINGS) -> Path:
    # The run directory is only used for its <domain>/<run> name; the data is read from `processed`.
    return dedup_run.run(
        tmp_path / "raw" / DOMAIN / RUN,
        out_root=tmp_path / "processed",
        settings=settings,
        raw_root_dir=tmp_path / "raw",
    )


def test_cli_writes_a_plan_and_leaves_every_other_file_alone(tmp_path):
    out = make_run(tmp_path / "processed")
    before = {p: p.read_bytes() for p in out.rglob("*") if p.is_file()}
    plan_path = run_cli(tmp_path)
    assert plan_path == out / "dedup" / "plan.json"
    assert {p: p.read_bytes() for p in before} == before  # nothing existing was modified
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    assert plan["record_version"] == 1
    entries = plan["records"]
    assert len(entries) == 5
    assert (
        sum(
            e["holds_shared_body"] and e["reason"] == dedup.REASON_CANONICAL_SHARED
            for e in entries.values()
        )
        == 1
    )
    assert (
        sum(e["reason"] == "quarantined" and not e["include_in_chunking"] for e in entries.values())
        == 1
    )
    assert sum(e["authoritative_text"] == "ocr" for e in entries.values()) == 1
    assert plan["counts"]["shared_blocks"] == len(FAQ)


def test_cli_second_run_is_byte_identical(tmp_path):
    make_run(tmp_path / "processed")
    first = run_cli(tmp_path).read_bytes()
    second = run_cli(tmp_path).read_bytes()
    assert first == second
    assert first.endswith(b"\n")


def test_cli_refuses_a_shared_block_set_that_does_not_match_the_settings(tmp_path):
    make_run(tmp_path / "processed")
    run_cli(tmp_path)  # the same tree and the matching settings are fine...
    with pytest.raises(ExtractionError, match="expects"):  # ...a wrong block count is not
        run_cli(
            tmp_path, DedupSettings(**{**SETTINGS.__dict__, "expected_shared_blocks": len(FAQ) + 1})
        )
    with pytest.raises(ExtractionError, match="expects"):  # nor is a wrong character count
        run_cli(tmp_path, DedupSettings(**{**SETTINGS.__dict__, "expected_shared_chars": 1}))


def test_cli_guard_fires_before_any_plan_is_written(tmp_path):
    out = make_run(tmp_path / "processed")
    wrong = DedupSettings(**{**SETTINGS.__dict__, "expected_shared_blocks": 1})
    with pytest.raises(ExtractionError):
        run_cli(tmp_path, wrong)
    assert not (out / "dedup").exists()


def test_cli_without_007a_output_fails_loudly(tmp_path):
    (tmp_path / "processed" / DOMAIN / RUN).mkdir(parents=True)
    with pytest.raises(ExtractionError, match="007a"):
        run_cli(tmp_path)


def test_cli_without_routes_json_fails_loudly(tmp_path):
    # Without 008c's decisions we cannot tell damaged documents from fine ones: refuse, never guess.
    out = make_run(tmp_path / "processed")
    (out / "quality" / "routes.json").unlink()
    with pytest.raises(ExtractionError, match="008c"):
        run_cli(tmp_path)
    assert not (out / "dedup").exists()


def test_cli_excludes_a_lost_ocr_record_and_a_lost_preeti_record(tmp_path):
    out = make_run(tmp_path / "processed")
    for folder in ("ocr", "preeti"):  # as if 009 and 008d had skipped both files
        (out / folder / "index.jsonl").write_text("", encoding="utf-8")
    plan = json.loads(run_cli(tmp_path).read_text(encoding="utf-8"))
    assert plan["counts"]["reasons"]["ocr_missing"] == 1
    assert plan["counts"]["reasons"]["preeti_missing"] == 1
    assert plan["counts"]["excluded_from_chunking"] == 2


def test_cli_refuses_an_html_page_that_008c_routed_for_repair(tmp_path):
    # 008c does not route HTML today. If it ever routes a page to `ocr`, this step cannot honour
    # it, and chunking the page anyway would override 008c: stop instead.
    out = make_run(tmp_path / "processed")
    page_sha = sha(f"https://{DOMAIN}/process/1")
    routes = json.loads((out / "quality" / "routes.json").read_text(encoding="utf-8"))
    routes[page_sha] = {"url": f"https://{DOMAIN}/process/1", "route": "ocr"}
    write_json(out / "quality" / "routes.json", routes)
    with pytest.raises(ExtractionError, match="008c routed an HTML page for repair") as caught:
        run_cli(tmp_path)
    assert page_sha in str(caught.value) and f"{DOMAIN}/process/1" in str(caught.value)
    assert not (out / "dedup").exists()


def test_cli_accepts_an_html_page_that_008c_explicitly_marked_usable(tmp_path):
    out = make_run(tmp_path / "processed")
    page_sha = sha(f"https://{DOMAIN}/process/1")
    routes = json.loads((out / "quality" / "routes.json").read_text(encoding="utf-8"))
    routes[page_sha] = {"url": f"https://{DOMAIN}/process/1", "route": "usable"}
    write_json(out / "quality" / "routes.json", routes)
    plan = json.loads(run_cli(tmp_path).read_text(encoding="utf-8"))
    assert plan["records"][page_sha]["include_in_chunking"] is True


def test_cli_excludes_an_unrouted_document_and_says_so_loudly(tmp_path, capsys):
    out = make_run(tmp_path / "processed")
    routes = json.loads((out / "quality" / "routes.json").read_text(encoding="utf-8"))
    routes.pop(next(iter(routes)))  # 008c has no entry for the scan
    write_json(out / "quality" / "routes.json", routes)
    plan = json.loads(run_cli(tmp_path).read_text(encoding="utf-8"))
    assert plan["counts"]["reasons"]["route_unknown"] == 1
    shown = capsys.readouterr().out
    assert "WARNING" in shown and "route_unknown" in shown and "scan.pdf" in shown


def test_group_exact_duplicates_reads_the_urls_007a_folded_onto_the_record():
    """007a/007b write ONE record per body carrying the others as duplicate_urls; this is the
    step that was promised to consume them, and 11 of 17 Phase 1 sites need it.
    """
    rows = [
        {"body_sha256": "a" * 64, "url": "https://x.test/b", "duplicate_urls": ["https://x.test/a"]},
        {"body_sha256": "b" * 64, "url": "https://x.test/c"},
    ]
    groups = group_exact_duplicates(rows)
    # Sorted, so the canonical URL is deterministic and neither URL is dropped.
    assert groups["a" * 64] == ["https://x.test/a", "https://x.test/b"]
    assert groups["b" * 64] == ["https://x.test/c"]


def test_group_exact_duplicates_is_unchanged_without_the_field():
    rows = [{"body_sha256": "a" * 64, "url": "https://x.test/a"}]
    assert group_exact_duplicates(rows) == {"a" * 64: ["https://x.test/a"]}


def test_group_exact_duplicates_tolerates_a_null_field():
    # A record written before this change, or one with the key explicitly null, must not crash.
    rows = [{"body_sha256": "a" * 64, "url": "https://x.test/a", "duplicate_urls": None}]
    assert group_exact_duplicates(rows) == {"a" * 64: ["https://x.test/a"]}


def cli_exit_code(tmp_path: Path, monkeypatch) -> int:
    """Run dedup_run.main against the fake run, with the real config lookups pointed at tmp_path."""
    monkeypatch.setattr(dedup_run, "processed_root", lambda: tmp_path / "processed")
    # main() takes no roots, and the run-directory guard checks the raw one too.
    monkeypatch.setenv("SARAL_RAW_DIR", str(tmp_path / "raw"))
    monkeypatch.setattr(dedup_run, "load_dedup_settings", lambda *args, **kwargs: SETTINGS)
    return dedup_run.main([str(tmp_path / "raw" / DOMAIN / RUN)])


def test_cli_exits_0_when_the_plan_is_clean(tmp_path, monkeypatch):
    # The fake run has a quarantined record (an expected exclusion, not a pipeline gap).
    make_run(tmp_path / "processed")
    assert cli_exit_code(tmp_path, monkeypatch) == 0


def test_cli_exits_2_but_still_writes_the_plan_when_it_has_a_gap(tmp_path, monkeypatch):
    out = make_run(tmp_path / "processed")
    (out / "ocr" / "index.jsonl").write_text("", encoding="utf-8")  # 009's record is lost
    assert cli_exit_code(tmp_path, monkeypatch) == 2
    plan = json.loads((out / "dedup" / "plan.json").read_text(encoding="utf-8"))
    assert plan["counts"]["reasons"]["ocr_missing"] == 1


def test_cli_exits_1_when_it_cannot_run(tmp_path, monkeypatch, capsys):
    make_run(tmp_path / "processed")
    (tmp_path / "processed" / DOMAIN / RUN / "quality" / "routes.json").unlink()
    assert cli_exit_code(tmp_path, monkeypatch) == 1
    assert "008c" in capsys.readouterr().err


def test_cli_without_the_documents_index_fails_loudly(tmp_path):
    # A forgotten 007b must not silently drop every PDF from the plan.
    out = make_run(tmp_path / "processed")
    (out / "text" / "index_documents.jsonl").unlink()
    with pytest.raises(ExtractionError, match="index_documents.jsonl; run steps 007a and 007b"):
        run_cli(tmp_path)


def test_cli_rejects_an_ocr_record_for_a_hash_that_is_not_a_document(tmp_path):
    out = make_run(tmp_path / "processed")
    stray = sha("stray")
    write_index(out / "ocr" / "index.jsonl", [{"body_sha256": stray}])
    write_json(out / "ocr" / f"{stray}.json", {"complete": True, "pages": [{"text": "x"}]})
    with pytest.raises(ExtractionError, match="not a 007b document"):
        run_cli(tmp_path)


# --------------------------------------------------------------------------- the settings ------


def test_the_real_site_rules_define_dedup_settings_for_the_known_site():
    settings = load_dedup_settings("nepalpassport.gov.np")
    assert (settings.expected_shared_blocks, settings.expected_shared_chars) == (549, 69999)
    assert 0 < settings.near_duplicate_jaccard <= 1


def test_dedup_settings_for_an_unconfigured_site_or_key_are_an_error(tmp_path):
    rules = tmp_path / "rules.toml"
    rules.write_text('[sites."a.test".dedup]\nshingle_words = 3\n', encoding="utf-8")
    with pytest.raises(SiteConfigError, match="missing"):
        load_dedup_settings("a.test", rules)
    with pytest.raises(SiteConfigError, match="No"):
        load_dedup_settings("b.test", rules)
