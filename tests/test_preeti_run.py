"""Offline tests for processing/preeti_apply.py and preeti_run.py (step 008d).

Every fixture is a literal string below: no data/ and no government files. The 007b records are
synthetic, shaped like the real ones (`pages` with `page`, `text`, `fonts`).
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from processing import preeti_apply, preeti_run
from processing.extract_run import ExtractionError
from processing.legacy_text import preeti_to_unicode
from processing.preeti_apply import (
    build_record,
    convert_page,
    is_empty_page,
    misplaced_matras,
    quarantine,
    reviewable_skipped_lines,
)

# Real Preeti lines (the same keys as tests/test_legacy_text.py).
PREETI_PAGE = (
    "/fxbfgL -klxnf] ;+zf]wg_ lgb]{lzsf, @)&!\n"
    "/fxbfgL lgb]{lzsf, @)^& df ;fdoLs ;+zf]wg ug'{ k/]sf]n] g]kfn ;/sf/n] ]\n"
    "!= ;+lIfKt gfd / k|f/De M -!_ o"
)
ENGLISH_PAGE = (
    "The applicant must submit the form to the office and pay the fee for the service. "
    "This list is for your information and the details are given in the notice."
)
# Long, healthy Devanagari: 008b rates it `clean` and it has no misplaced matra.
HEALTHY = "नेपाल सरकारले राहदानी निर्देशिका बनाएको छ । " * 30
DAMAGED = HEALTHY + "नपे ाल सरकारले े"
SHA = "a" * 64
FONTS = {"EYMCQG+Preeti": 100}


def page(number: int, text: str, fonts: dict | None = FONTS) -> dict:
    return {"page": number, "text": text, "fonts": fonts, "images": 0, "flags": []}


def record_of(*pages: dict) -> dict:
    return build_record(
        body_sha256=SHA, url="u", title_hint="t", kind="pdf", reasons=["preeti_font"],
        source_pages=list(pages),
    )  # fmt: skip


# --------------------------------------------------------------------------- page --------------


def test_preeti_page_converts_and_keeps_its_honesty_fields():
    result = convert_page(page(1, PREETI_PAGE))
    assert result["converted"] is True
    assert (result["status"], result["error"]) == ("ok", None)
    assert result["text_source"] == "preeti_conversion"
    assert result["text"].startswith("राहदानी (पहिलो संशोधन) निर्देशिका, २०७१")
    assert "निर्देशिका" in result["text"] and "संशोधन" in result["text"]
    assert result["char_count"] == len(result["text"])
    assert result["source_char_count"] == len(PREETI_PAGE)
    # The signals exist so a human can check them; none may be dropped from the record.
    for field in (
        "skipped_lines",
        "skipped_tokens",
        "unmapped",
        "ambiguous_digit_tokens",
        "digit_bearing_tokens",
    ):
        assert field in result


def test_unmapped_and_ambiguous_signals_survive():
    # '>' has no Devanagari we are sure of; a bare '5' (Preeti: छ) is a number-or-letter.
    text = PREETI_PAGE + "\n/fxbfgL g> 5 lgb]{lzsf"
    result = convert_page(page(1, text))
    assert result["unmapped"] == {">": 1}
    assert result["ambiguous_digit_tokens"] == ["5"]


def test_english_page_is_refused_blanked_and_never_turned_into_gibberish():
    # The gated call: with assume_preeti=True this would become Devanagari nonsense.
    result = convert_page(page(2, ENGLISH_PAGE, fonts={"TimesNewRomanPSMT": 150}))
    assert result["converted"] is False
    assert result["status"] == "failed" and result["error"]
    assert result["text"] == "" and result["char_count"] == 0  # nothing raw can reach an embedding
    assert result["source_char_count"] == len(ENGLISH_PAGE)
    assert result["unmapped"] == {}


@pytest.mark.parametrize("text", ["", " \n\t", "4", "४", "...", "- 4 -", "1\n2"])
def test_pages_without_letters_are_empty(text):
    assert is_empty_page(text)
    result = convert_page(page(4, text, fonts={"SYKIEE+Calibri": 1}))
    assert (result["status"], result["converted"], result["text"]) == ("ok", False, "")


@pytest.mark.parametrize("text", ["a", "g]kfn", "k|df0f", "नेपाल", "Page 4"])
def test_any_letter_means_not_empty(text):
    # A short real heading (008a's own minimum is 8 characters) must fail loudly, not vanish.
    assert not is_empty_page(text)


def test_short_preeti_heading_is_failed_not_silently_empty():
    record = record_of(page(1, PREETI_PAGE), page(2, "g]kfn"))
    assert record["empty_pages"] == []
    assert record["failed_pages"] == [2]
    assert record["complete"] is False


def test_empty_and_converted_pages_land_correctly():
    record = record_of(page(1, PREETI_PAGE), page(2, "4"), page(3, "", fonts=None))
    assert [p["converted"] for p in record["pages"]] == [True, False, False]
    assert [p["status"] for p in record["pages"]] == ["ok", "ok", "ok"]
    assert record["empty_pages"] == [2, 3]
    assert record["failed_pages"] == []
    assert record["complete"] is True
    assert record["page_count"] == 3
    assert record["char_count"] == sum(p["char_count"] for p in record["pages"])


def test_refused_page_with_real_content_makes_the_record_incomplete():
    record = record_of(page(1, PREETI_PAGE), page(2, ENGLISH_PAGE))
    assert record["failed_pages"] == [2]
    assert record["empty_pages"] == []
    assert record["complete"] is False
    assert record["safe_to_chunk"] is False


# ------------------------------------------------------------ the double-conversion guard ------


def test_assume_preeti_is_never_passed_to_the_converter(monkeypatch):
    calls = []

    def spy(text, **kwargs):
        calls.append(kwargs)
        return preeti_to_unicode(text, **kwargs)

    monkeypatch.setattr(preeti_apply, "preeti_to_unicode", spy)
    record = record_of(page(1, PREETI_PAGE), page(2, ENGLISH_PAGE), page(3, "4"))
    assert len(calls) == 3
    assert all(not call.get("assume_preeti") for call in calls)
    assert record["provenance"]["assume_preeti"] is False
    assert record["provenance"]["mode"] == "default_gated"


def test_provenance_reports_what_the_converter_actually_did(monkeypatch):
    # Not a hardcoded constant: if a forced conversion ever happened the record must say so.
    def forced(text, **kwargs):
        return {**preeti_to_unicode(text, **kwargs), "forced": True}

    monkeypatch.setattr(preeti_apply, "preeti_to_unicode", forced)
    provenance = record_of(page(1, PREETI_PAGE))["provenance"]
    assert provenance["assume_preeti"] is True
    assert provenance["mode"] == "forced"


def test_converting_our_own_output_again_changes_nothing():
    first = convert_page(page(1, PREETI_PAGE))["text"]
    # Default mode is safe to repeat: the Devanagari output is no longer detected as Preeti.
    assert preeti_to_unicode(first)["text"] == first
    again = convert_page(page(1, first))
    assert again["converted"] is False
    assert "९१०" not in again["text"]  # what a forced second pass does to "(१)"


# ------------------------------------------------------------------ quarantine ----------------


def test_record_is_unverified_and_quarantined_with_evidence():
    record = record_of(page(1, PREETI_PAGE))
    assert record["verified"] is False
    assert record["safe_to_chunk"] is False  # short text: 008b cannot rate it clean
    assert "NOT verified" in record["known_defects"]
    check = record["damage_check"]
    assert check["severity"] == "insufficient_text"
    assert check["detector"].endswith("(step 008b)")
    assert record["reference_measurement"]["measured_on"] == "2026-10-12"
    assert record["reference_measurement"]["known_bad_forms"] == {"नपे ाल": 2}


def test_damaged_text_is_flagged_by_008b_and_the_matra_count():
    result = quarantine([{"text": DAMAGED}], complete=True)
    assert result["safe_to_chunk"] is False
    check = result["damage_check"]
    assert check["severity"] == "partial"
    assert check["reasons"] == ["known_bad_forms_found"]
    assert check["known_bad_forms_found"] == {"नपे ाल": 1}
    assert check["misplaced_matra_words"] == 2


def test_only_complete_clean_text_is_safe_to_chunk():
    assert quarantine([{"text": HEALTHY}], complete=True)["safe_to_chunk"] is True
    assert quarantine([{"text": HEALTHY}], complete=False)["safe_to_chunk"] is False
    # Even clean by 008b, a misplaced matra (a bare े after a word) blocks it.
    stray = HEALTHY.replace("सरकारले", "सरकारले े", 1)
    assert quarantine([{"text": stray}], complete=True)["safe_to_chunk"] is False
    assert quarantine([{"text": stray}], complete=True)["verified"] is False


def test_misplaced_matras_counts_torn_and_doubled_signs():
    found = misplaced_matras("नपे ाल सरकारले े निर्देशिकाकोे नेपाल")
    assert found["count"] == 3
    assert found["examples"] == ["नपे ाल", "सरकारले े", "निर्देशिकाकोे"]
    assert misplaced_matras("नेपाल सरकार राहदानी")["count"] == 0
    assert misplaced_matras("ाल")["count"] == 0  # first token has no word to be torn from


def test_one_character_skipped_lines_are_not_findings():
    footer = {"line": 3, "text": "1"}
    real = {"line": 31, "text": ";lsg ] 5 ."}
    assert reviewable_skipped_lines({"skipped_lines": [footer, real]}) == [real]


def test_skipped_line_count_is_aggregated_in_the_record():
    # "df gf]" is real Preeti the line gate declined (see test_legacy_text.py).
    record = record_of(page(1, PREETI_PAGE + "\ndf gf]\n1"), page(2, PREETI_PAGE))
    assert record["skipped_line_count"] == 1


def test_record_fields_match_the_ocr_record_shape():
    record = record_of(page(1, PREETI_PAGE))
    assert record["text_source"] == "preeti_conversion"
    assert record["supersedes_text_layer"] is True
    assert record["tables_recovered"] is False
    assert "unconverted" in record["tables_recovered_reason"]
    assert record["routed_because"] == ["preeti_font"]


def test_preeti_run_does_not_import_the_ocr_stack():
    # A pure text step must not drag in pypdfium2 / dotenv through ocr_run.
    code = (
        "import sys, processing.preeti_run; "
        "assert 'processing.ocr_run' not in sys.modules and 'pypdfium2' not in sys.modules"
    )
    subprocess.run(
        [sys.executable, "-c", code], cwd=Path(__file__).resolve().parents[1], check=True
    )


# --------------------------------------------------------------------------- the CLI -----------


def make_tree(tmp_path: Path, routes: dict | None, source: dict | str | None = None) -> Path:
    """tmp/raw/dom/run (the run dir) and tmp/processed/dom/run with the 008c / 007b files."""
    run_dir = tmp_path / "raw" / "dom" / "run"
    run_dir.mkdir(parents=True)
    out = tmp_path / "processed" / "dom" / "run"
    (out / "quality").mkdir(parents=True)
    (out / "text").mkdir(parents=True)
    if routes is not None:
        (out / "quality" / "routes.json").write_text(json.dumps(routes), encoding="utf-8")
    if source is not None:
        body = source if isinstance(source, str) else json.dumps(source, ensure_ascii=False)
        (out / "text" / f"{SHA}.json").write_text(body, encoding="utf-8")
    return run_dir


def route(kind: str) -> dict:
    return {"url": f"https://x/{kind}.pdf", "title_hint": kind, "route": kind, "reasons": ["r"]}


SOURCE = {"kind": "pdf", "pages": [page(1, PREETI_PAGE), page(2, "x")]}


def run_cli(tmp_path: Path, run_dir: Path) -> list[dict]:
    return preeti_run.run(run_dir, out_root=tmp_path / "processed", raw_root_dir=tmp_path / "raw")


def test_work_list_is_only_preeti_convert_routes(tmp_path):
    routes = {SHA: route("preeti_convert"), "b" * 64: route("ocr"), "c" * 64: route("usable")}
    run_dir = make_tree(tmp_path, routes, SOURCE)
    records = run_cli(tmp_path, run_dir)  # the ocr/usable documents have no 007b record: not read
    assert [r["body_sha256"] for r in records] == [SHA]
    out = tmp_path / "processed" / "dom" / "run" / "preeti"
    assert {p.name for p in out.iterdir()} == {"index.jsonl", f"{SHA}.json"}
    index = [json.loads(line) for line in (out / "index.jsonl").read_text("utf-8").splitlines()]
    assert len(index) == 1 and "pages" not in index[0]


def test_missing_routes_json_names_step_008c(tmp_path):
    run_dir = make_tree(tmp_path, None)
    with pytest.raises(ExtractionError, match="008c"):
        run_cli(tmp_path, run_dir)


def test_second_run_is_byte_identical(tmp_path):
    run_dir = make_tree(tmp_path, {SHA: route("preeti_convert")}, SOURCE)
    run_cli(tmp_path, run_dir)
    out = tmp_path / "processed" / "dom" / "run" / "preeti"
    first = {p.name: p.read_bytes() for p in out.iterdir()}
    run_cli(tmp_path, run_dir)
    assert {p.name: p.read_bytes() for p in out.iterdir()} == first


def test_corrupt_007b_record_names_the_file(tmp_path):
    run_dir = make_tree(tmp_path, {SHA: route("preeti_convert")}, "{not json")
    with pytest.raises(ExtractionError, match=f"{SHA}.json"):
        run_cli(tmp_path, run_dir)


def test_007b_record_without_pages_names_the_file(tmp_path):
    run_dir = make_tree(tmp_path, {SHA: route("preeti_convert")}, {"kind": "pdf"})
    with pytest.raises(ExtractionError, match=f"{SHA}.json"):
        run_cli(tmp_path, run_dir)


def test_refuses_to_write_inside_the_raw_run_dir(tmp_path):
    run_dir = make_tree(tmp_path, {SHA: route("preeti_convert")}, SOURCE)
    with pytest.raises(ExtractionError, match="raw run directory"):
        # out_root = tmp/raw makes the output dir (out_root/dom/run) the raw run dir itself.
        preeti_run.run(run_dir, out_root=tmp_path / "raw", raw_root_dir=tmp_path / "raw")


def test_emptied_routes_does_not_delete_existing_records(tmp_path):
    run_dir = make_tree(tmp_path, {SHA: route("preeti_convert")}, SOURCE)
    run_cli(tmp_path, run_dir)
    (tmp_path / "processed" / "dom" / "run" / "quality" / "routes.json").write_text("{}", "utf-8")
    with pytest.raises(ExtractionError, match="refusing to delete"):
        run_cli(tmp_path, run_dir)


# ----------------------------------------------------- step 008e: transposed-glyph repair ------

SCRAMBLED_PAGE = PREETI_PAGE + "\nbx] fosf ;+zf]wg gk] fn ug{ ;lsg ] 5 ."


def test_page_record_counts_the_transposition_repairs():
    result = convert_page(page(1, SCRAMBLED_PAGE))
    assert result["repairs_applied"] == 3
    assert [r["line"] for r in result["repairs"]] == [3, 3, 3]
    assert result["ambiguous_repairs"] == []
    # PREETI_PAGE itself ends a line "...;/sf/n] ]" (a doubled े): not repairable, so still counted.
    assert result["illegal_signs_remaining"] == 1
    assert "देहायका" in result["text"] and "नेपाल" in result["text"] and "सकिने छ" in result["text"]
    assert "नपे ाल" not in result["text"]


def test_a_page_without_transpositions_reports_zero_repairs():
    result = convert_page(page(1, PREETI_PAGE))
    assert result["repairs_applied"] == 0 and result["repairs"] == []


def test_repair_counts_are_summed_into_the_record_and_assume_preeti_stays_unused(monkeypatch):
    calls = []

    def spy(text, **kwargs):
        calls.append(kwargs)
        return preeti_to_unicode(text, **kwargs)

    monkeypatch.setattr(preeti_apply, "preeti_to_unicode", spy)
    record = record_of(page(1, SCRAMBLED_PAGE), page(2, PREETI_PAGE))
    assert record["repairs_applied"] == 3
    assert [p["repairs_applied"] for p in record["pages"]] == [3, 0]
    assert all(call.get("repair_transpositions") is True for call in calls)
    assert all(not call.get("assume_preeti") for call in calls)


def test_unrepaired_damage_keeps_the_record_quarantined():
    # The doubled े is not a transposition: it is reported, not repaired, and blocks chunking.
    result = convert_page(page(1, PREETI_PAGE))
    assert result["illegal_signs_remaining"] == 1
    assert result["repairs_applied"] == 0
    assert result["text"].splitlines()[1].endswith("सरकारले े")
    assert quarantine([{"text": DAMAGED}], complete=True)["safe_to_chunk"] is False
