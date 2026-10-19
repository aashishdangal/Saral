"""Offline tests for processing/routing.py and routing_run.py (step 008c).

Every fixture is a literal string below: no data/ and no government files. The page records are
synthetic and shaped like 007b's (`text`, `fonts`, `images`). The fixtures are modelled on the
situations that 008b left as `insufficient_text` in our one real corpus.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from processing import routing_run
from processing.extract_run import ExtractionError
from processing.legacy_text import detect_preeti
from processing.routing import (
    MAX_DEVANAGARI_SHARE,
    MAX_ENGLISH_LIKE_SHARE,
    MIN_IMAGE_PAGE_SHARE,
    MIN_LATIN_CHARS,
    looks_like_junk_text_layer,
    route_document,
    scan_evidence,
)

# --------------------------------------------------------------------------- fixtures -----------

# Genuine Preeti: the Latin keys of Nepali words ("/fxbfgL lgb]{lzsf" = राहदानी निर्देशिका).
PREETI = '/fxbfgL lgb]{lzsf k|df0f;k| ;DaGwL ;]jf cfj"os g]kfn ;/sf/ ' * 10

# A scan's invisible text layer: Latin gibberish, vowel-poor, none of Preeti's keys (; [ ] { } |).
JUNK = "ilqrf,ffirfirRrfr hgqflthfhqfhq kqfrtqnlhn " * 12

# Real English prose, as on a born-digital English form: stopwords, normal vowel share.
ENGLISH = (
    "The applicant must submit the form to the office and pay the fee for the service. "
    "This list is for your information and the details are given in the notice. "
) * 4

# Real Devanagari that 008b would call clean.
DEVANAGARI = "नेपाल सरकारले नागरिकलाई पहिलो पटक राहदानी बनाउन निर्देशिका जारी गरेको छ। " * 12


def page(text: str, *, fonts=("Helvetica",), images: int = 0) -> dict:
    return {"text": text, "fonts": list(fonts), "images": images}


def route_of(text: str, pages: list[dict], severity: str = "insufficient_text") -> dict:
    return route_document(text, pages, severity)


def test_the_fixtures_are_what_the_comments_claim():
    assert detect_preeti(PREETI)["is_preeti"] is True
    assert detect_preeti(JUNK)["is_preeti"] is False
    assert detect_preeti(ENGLISH)["is_preeti"] is False
    assert detect_preeti(DEVANAGARI)["is_preeti"] is False
    assert detect_preeti(JUNK)["english_like_share"] < MAX_ENGLISH_LIKE_SHARE
    assert detect_preeti(ENGLISH)["english_like_share"] > MAX_ENGLISH_LIKE_SHARE
    assert scan_evidence(JUNK, [page(JUNK)])["latin_chars"] >= MIN_LATIN_CHARS


# --------------------------------------------------------------------- the four real cases ------


def test_preeti_shaped_text_routes_to_preeti_convert():
    result = route_of(PREETI, [page(PREETI, fonts=["ABCEEE+Preeti"])])
    assert result["route"] == "preeti_convert"
    assert "preeti_text_shape" in result["reasons"]


def test_junk_latin_text_layer_over_images_routes_to_ocr():
    result = route_of(JUNK, [page(JUNK, images=1)])
    assert (result["route"], result["reasons"]) == ("ocr", ["junk_text_layer"])


def test_a_page_with_no_text_layer_at_all_routes_to_ocr():
    result = route_of("", [page("", images=1)])
    assert (result["route"], result["reasons"]) == ("ocr", ["no_text_layer"])


def test_english_prose_without_images_is_usable():
    result = route_of(ENGLISH, [page(ENGLISH)])
    assert (result["route"], result["reasons"]) == ("usable", ["no_evidence_of_a_problem"])


# ------------------------------------------------ the guard against mangling real Devanagari -----


def test_a_preeti_font_name_with_real_devanagari_text_is_not_converted():
    # THE most important test here. This is the real राहदानी नियमावली case: the PDF carries a font
    # named "ABCEEE+Preeti" yet its text is genuine Unicode Devanagari. Converting it would turn
    # good text into gibberish. Only 008a's rule "a font name alone is not enough" protects it.
    pages = [page(DEVANAGARI, fonts=["ABCEEE+Preeti", "ABCDEE+Kalimati"])]
    result = route_of(DEVANAGARI, pages, severity="clean")
    assert result["evidence"]["preeti"]["reasons"] == ["preeti_font"]  # the font WAS seen ...
    assert result["evidence"]["preeti"]["is_preeti"] is False  # ... and was not enough
    assert result["route"] != "preeti_convert"
    assert result["route"] == "usable"


def test_a_preeti_font_name_does_not_beat_a_damage_verdict_either():
    # Same document, but 008b found the wrong-Unicode damage: still not Preeti, goes to OCR.
    result = route_of(DEVANAGARI, [page(DEVANAGARI, fonts=["ABCEEE+Preeti"])], severity="severe")
    assert (result["route"], result["reasons"]) == ("ocr", ["unicode_damage_severe"])


def test_english_prose_does_not_fire_the_junk_detector_even_over_images():
    # Same scan-like page (images on every page) as the junk case: only english_like_share
    # separates them.
    pages = [page(ENGLISH, images=1)]
    evidence = scan_evidence(ENGLISH, pages)
    english_like = detect_preeti(ENGLISH)["english_like_share"]
    assert evidence["image_page_share"] == 1.0 and evidence["latin_chars"] >= MIN_LATIN_CHARS
    assert looks_like_junk_text_layer(evidence, english_like) is False
    assert route_of(ENGLISH, pages)["route"] == "usable"
    # ... while the identical evidence with a low english_like_share does fire.
    assert looks_like_junk_text_layer(evidence, 0.1) is True


# ------------------------------------------------------------------------ precedence ------------


@pytest.mark.parametrize("severity", ["severe", "partial"])
def test_damage_routes_to_ocr_even_when_no_scan_signal_fires(severity):
    # English-looking text, no images, plenty of Latin: every scan signal is silent.
    pages = [page(ENGLISH)]
    assert looks_like_junk_text_layer(scan_evidence(ENGLISH, pages), 0.8) is False
    result = route_of(ENGLISH, pages, severity=severity)
    assert (result["route"], result["reasons"]) == ("ocr", [f"unicode_damage_{severity}"])


@pytest.mark.parametrize("severity", ["clean", "insufficient_text"])
def test_clean_and_insufficient_damage_verdicts_do_not_force_ocr(severity):
    assert route_of(ENGLISH, [page(ENGLISH)], severity=severity)["route"] == "usable"


def test_preeti_wins_over_a_damage_verdict():
    # Preeti is Latin keys, so 008b's Devanagari checks mostly have nothing to read, and converting
    # is cheaper than OCR. The limit: a mostly-Latin Preeti document with a damaged Unicode
    # heading also lands here, with that damage unrouted. Rare, and it fails safe: the severity
    # stays in `evidence`, and 008a converts only the lines it confirms as Preeti.
    assert route_of(PREETI, [page(PREETI)], severity="severe")["route"] == "preeti_convert"


def test_whitespace_only_text_counts_as_no_text_layer():
    result = route_of("  \n ", [page("  \n ", images=1)])
    assert result["reasons"] == ["no_text_layer"]


def test_the_result_has_exactly_three_keys_and_no_text():
    result = route_of(JUNK, [page(JUNK, images=1)])
    assert set(result) == {"route", "reasons", "evidence"}
    assert set(result["evidence"]) == {"preeti", "unicode_damage_severity", "scan"}
    assert JUNK.split()[0] not in json.dumps(result, ensure_ascii=False)


# ------------------------------------------------------------- thresholds sit in the gap ---------


def test_image_share_threshold_sits_in_the_measured_gap():
    # Measured: scans 1.0; English list and Preeti document 0.0; at most 0.1143 on any other.
    assert 0.1143 < MIN_IMAGE_PAGE_SHARE < 1.0


def test_english_like_threshold_sits_in_the_measured_gap():
    # Measured: junk-Latin scans 0.15 and 0.21; the English list 0.80.
    assert 0.2147 < MAX_ENGLISH_LIKE_SHARE < 0.80


def test_devanagari_share_threshold_is_small_but_not_zero():
    # Measured exactly 0 in all three scans; not zero so one stray glyph cannot rescue a junk layer.
    assert 0.0 < MAX_DEVANAGARI_SHARE <= 0.05


def test_latin_floor_sits_below_the_smallest_junk_layer():
    # Measured: the smallest junk layer has 708 Latin letters (the pure scan has 0).
    assert 0 < MIN_LATIN_CHARS <= 708


def _evidence(**changes) -> dict:
    base = {"image_page_share": 1.0, "latin_chars": MIN_LATIN_CHARS, "devanagari_chars": 0}
    return base | changes


def test_each_junk_condition_is_what_stops_the_detector():
    assert looks_like_junk_text_layer(_evidence(), 0.1) is True  # all conditions hold
    # Images on too few pages (just under the bar; exactly at the bar fires) ...
    under = _evidence(image_page_share=MIN_IMAGE_PAGE_SHARE - 0.01)
    assert looks_like_junk_text_layer(under, 0.1) is False
    assert looks_like_junk_text_layer(_evidence(image_page_share=MIN_IMAGE_PAGE_SHARE), 0.1) is True
    # ... the text reads as English (at the bar is English: strictly below fires) ...
    assert looks_like_junk_text_layer(_evidence(), MAX_ENGLISH_LIKE_SHARE) is False
    # ... too few Latin letters to decide anything ...
    assert looks_like_junk_text_layer(_evidence(latin_chars=MIN_LATIN_CHARS - 1), 0.1) is False
    # ... or real Devanagari in the layer (3% vs the 2% bar; exactly 2% still fires).
    assert looks_like_junk_text_layer(_evidence(latin_chars=970, devanagari_chars=30), 0.1) is False
    assert looks_like_junk_text_layer(_evidence(latin_chars=980, devanagari_chars=20), 0.1) is True
    # No letters at all is no_text_layer's job, and must not divide by zero.
    assert looks_like_junk_text_layer(_evidence(latin_chars=0), 0.1) is False
    # No page images (a .docx) means no scan signal, whatever else holds.
    assert looks_like_junk_text_layer(_evidence(image_page_share=None), 0.1) is False


# ----------------------------------------------------------------------------- .docx -------------


def test_a_docx_without_pages_routes_correctly_and_its_evidence_is_honest():
    text = ENGLISH + DEVANAGARI
    result = route_of(text, [], severity="clean")
    scan = result["evidence"]["scan"]
    assert result["route"] == "usable"
    # The character counts come from the text, not from the (absent) pages: never a false 0 ...
    assert scan["latin_chars"] > 0 and scan["devanagari_chars"] > 0
    # ... while every page-based field says "not applicable" instead of claiming a measurement.
    assert scan["pages_total"] == 0
    for field in (
        "pages_with_images",
        "pages_without_text",
        "image_page_share",
        "standard_latin_fonts_only",
    ):
        assert scan[field] is None


def test_junk_looking_latin_in_a_docx_is_not_called_a_scan():
    # No pages = no page images = no scan signal. A .docx is born-digital by construction.
    assert route_of(JUNK, [], severity="insufficient_text")["route"] == "usable"


def test_an_empty_docx_has_no_text_layer():
    assert route_of("", [])["reasons"] == ["no_text_layer"]


def test_scan_evidence_counts_pages_images_and_fonts():
    pages = [
        page("abc", images=2),
        page("", fonts=["ABCDEF+Helvetica"], images=0),
        page("def", fonts=["ABCDEF+Kalimati"]),
    ]
    scan = scan_evidence("abc\n\ndef", pages)
    assert (scan["pages_total"], scan["pages_with_images"], scan["pages_without_text"]) == (3, 1, 1)
    assert scan["image_page_share"] == round(1 / 3, 4)
    assert scan["standard_latin_fonts_only"] is False  # Kalimati is not a standard Latin font
    only_standard = scan_evidence("x", [page("x", fonts=["ABCDEF+Helvetica", "Times-Roman"])])
    assert only_standard["standard_latin_fonts_only"] is True


# ------------------------------------------------------------------------------ the CLI ---------

DOMAIN = "example.gov.np"
RUN = "2026-01-01T000000Z"
SHA_PREETI, SHA_JUNK, SHA_NOTEXT, SHA_ENGLISH, SHA_DOCX, SHA_SEVERE = (c * 64 for c in "123456")
SEVERITIES = {SHA_SEVERE: "severe"}  # everything else is "insufficient_text" in the fake 008b


def _pdf(sha: str, text: str, *, fonts=("Helvetica",), images: int = 0) -> dict:
    return {
        "url": f"https://{DOMAIN}/{sha}.pdf",
        "title_hint": sha[:4],
        "body_sha256": sha,
        "kind": "pdf",
        "pages": [page(text, fonts=fonts, images=images)],
    }


def _records() -> list[dict]:
    docx = {
        "url": f"https://{DOMAIN}/d.docx",
        "title_hint": None,
        "body_sha256": SHA_DOCX,
        "kind": "docx",
        "text": ENGLISH,
    }
    return [
        _pdf(SHA_PREETI, PREETI, fonts=("ABCEEE+Preeti",)),
        _pdf(SHA_JUNK, JUNK, images=1),
        _pdf(SHA_NOTEXT, "", images=1),
        _pdf(SHA_ENGLISH, ENGLISH),
        docx,
        _pdf(SHA_SEVERE, DEVANAGARI),
    ]


def write_inputs(processed: Path, records: list[dict], *, with_damage: bool = True) -> Path:
    """Fake 007b output plus a fake 008b sidecar. Returns the text directory."""
    out = processed / DOMAIN / RUN
    text_dir = out / "text"
    text_dir.mkdir(parents=True)
    for record in records:
        (text_dir / f"{record['body_sha256']}.json").write_text(
            json.dumps(record, ensure_ascii=False), encoding="utf-8"
        )
    index = "".join(json.dumps({"body_sha256": r["body_sha256"]}) + "\n" for r in records)
    (text_dir / "index_documents.jsonl").write_text(index, encoding="utf-8")
    if with_damage:
        (out / "quality").mkdir()
        damage = {
            r["body_sha256"]: {"severity": SEVERITIES.get(r["body_sha256"], "insufficient_text")}
            for r in records
        }
        (out / "quality" / "unicode_damage.json").write_text(json.dumps(damage), encoding="utf-8")
    return text_dir


def run_cli(tmp_path: Path, processed: Path) -> Path:
    return routing_run.run(
        tmp_path / "raw" / DOMAIN / RUN, out_root=processed, raw_root_dir=tmp_path / "raw"
    )


def test_cli_writes_a_sidecar_keyed_by_hash_and_leaves_records_alone(tmp_path):
    processed = tmp_path / "processed"
    text_dir = write_inputs(processed, _records())
    record_file = text_dir / f"{SHA_JUNK}.json"
    before = record_file.read_bytes()

    sidecar = run_cli(tmp_path, processed)

    assert sidecar == (processed / DOMAIN / RUN / "quality" / "routes.json").resolve()
    data = json.loads(sidecar.read_text(encoding="utf-8"))
    assert {sha: entry["route"] for sha, entry in data.items()} == {
        SHA_PREETI: "preeti_convert",
        SHA_JUNK: "ocr",
        SHA_NOTEXT: "ocr",
        SHA_ENGLISH: "usable",
        SHA_DOCX: "usable",
        SHA_SEVERE: "ocr",
    }
    assert data[SHA_JUNK]["reasons"] == ["junk_text_layer"]
    assert data[SHA_SEVERE]["reasons"] == ["unicode_damage_severe"]
    assert data[SHA_JUNK]["url"] == f"https://{DOMAIN}/{SHA_JUNK}.pdf"
    assert data[SHA_DOCX]["evidence"]["scan"]["image_page_share"] is None
    assert record_file.read_bytes() == before  # 007b's records are never mutated
    assert not list(sidecar.parent.glob("*.tmp"))


def test_cli_second_run_is_byte_identical(tmp_path):
    processed = tmp_path / "processed"
    write_inputs(processed, _records())
    first = run_cli(tmp_path, processed).read_bytes()
    second = run_cli(tmp_path, processed).read_bytes()
    assert first == second


def test_cli_without_007b_output_fails_loudly(tmp_path):
    (tmp_path / "processed" / DOMAIN / RUN / "text").mkdir(parents=True)
    with pytest.raises(ExtractionError, match="step 007b"):
        run_cli(tmp_path, tmp_path / "processed")


def test_cli_without_the_008b_sidecar_fails_loudly_naming_the_step(tmp_path):
    processed = tmp_path / "processed"
    write_inputs(processed, _records(), with_damage=False)
    with pytest.raises(ExtractionError, match="step 008b"):
        run_cli(tmp_path, processed)
    assert not (processed / DOMAIN / RUN / "quality").exists()


def test_cli_fails_loudly_when_008b_has_no_entry_for_a_listed_hash(tmp_path):
    processed = tmp_path / "processed"
    write_inputs(processed, _records())
    damage_path = processed / DOMAIN / RUN / "quality" / "unicode_damage.json"
    damage = json.loads(damage_path.read_text(encoding="utf-8"))
    del damage[SHA_ENGLISH]
    damage_path.write_text(json.dumps(damage), encoding="utf-8")
    with pytest.raises(ExtractionError, match=SHA_ENGLISH) as caught:
        run_cli(tmp_path, processed)
    assert "008b" in str(caught.value)
    assert not (damage_path.parent / "routes.json").exists()  # nothing half-written


@pytest.mark.parametrize(
    "bad_content",
    ["{this is not json", json.dumps({"kind": "pdf", "url": "u", "title_hint": None})],
    ids=["corrupt_json", "missing_key"],
)
def test_cli_names_the_offending_record_instead_of_a_traceback(tmp_path, bad_content):
    processed = tmp_path / "processed"
    text_dir = write_inputs(processed, _records())
    (text_dir / f"{SHA_ENGLISH}.json").write_text(bad_content, encoding="utf-8")
    with pytest.raises(ExtractionError, match=SHA_ENGLISH + r"\.json"):
        run_cli(tmp_path, processed)
    assert not (processed / DOMAIN / RUN / "quality" / "routes.json").exists()


def test_cli_report_prints_the_ocr_page_total_and_the_floor(tmp_path, capsys):
    processed = tmp_path / "processed"
    write_inputs(processed, _records())
    run_cli(tmp_path, processed)
    out = capsys.readouterr().out
    assert "3 pages to OCR" in out  # junk + no-text + severe, one page each
    assert "NOT 'verified clean'" in out


def test_a_site_with_no_documents_at_all_is_a_no_op_not_an_error(tmp_path):
    """election.gov.np is 11 pages and 0 PDFs. 007b runs, finds nothing, and writes an EMPTY
    index -- and 008c used to answer "run step 007b first", which was false and stopped the
    site. An empty index means the step ran; a MISSING one still means it did not.
    """
    processed = tmp_path / "processed"
    text_dir = processed / DOMAIN / RUN / "text"
    text_dir.mkdir(parents=True)
    (text_dir / "index_documents.jsonl").write_text("", encoding="utf-8")
    (processed / DOMAIN / RUN / "quality").mkdir(parents=True, exist_ok=True)
    (processed / DOMAIN / RUN / "quality" / "unicode_damage.json").write_text(
        "{}", encoding="utf-8"
    )

    sidecar = routing_run.run(
        tmp_path / "raw" / DOMAIN / RUN,
        out_root=processed,
        raw_root_dir=tmp_path / "raw",
    )
    assert sidecar.is_file()
    assert json.loads(sidecar.read_text(encoding="utf-8")) == {}


def test_a_missing_document_index_is_still_an_error(tmp_path):
    # The guard this relaxes still has a job: 007b genuinely not having run.
    processed = tmp_path / "processed"
    (processed / DOMAIN / RUN / "text").mkdir(parents=True)
    with pytest.raises(ExtractionError, match="run step 007b first"):
        routing_run.run(
            tmp_path / "raw" / DOMAIN / RUN,
            out_root=processed,
            raw_root_dir=tmp_path / "raw",
        )
