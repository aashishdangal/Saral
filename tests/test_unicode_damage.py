"""Offline tests for processing/unicode_damage.py and unicode_damage_run.py (step 008b).

Every fixture is a literal string below: no data/ and no government files. The "damaged" strings
imitate the corruption OBSERVED in our corpus (ि replaced by a copy of the preceding consonant).
"""

from __future__ import annotations

import json
import unicodedata
from pathlib import Path

import pytest

from processing import unicode_damage, unicode_damage_run
from processing.extract_run import ExtractionError
from processing.unicode_damage import (
    I_TO_E_RATIO_THRESHOLD,
    MIN_DEVANAGARI_CHARS,
    detect_unicode_damage,
    doubled_consonant_rate,
    i_matra_evidence,
    known_bad_forms_found,
)

# Healthy: 4 x ि and 4 x े per sentence, ratio 1.0. Repeated until it passes the 500-character floor.
HEALTHY_SENTENCE = "नेपाल सरकारले नागरिकलाई पहिलो पटक राहदानी बनाउन निर्देशिका जारी गरेको छ। "
HEALTHY = HEALTHY_SENTENCE * 12

# Same sentence with every ि dropped: ratio 0, and none of the lexicon forms appear, so the ratio
# signal is tested on its own.
NO_I_SENTENCE = "नेपाल सरकारले नागरकलाई पटक राहदानी बनाउन नर्देशका जारी गरेको छ। "
SEVERE = NO_I_SENTENCE * 12

# Healthy bulk text plus ONE observed corruption: the lexicon alone must catch it (charter 2083's case).
PARTIAL = HEALTHY + "नागररक"

SHORT_HEALTHY = "नेपाल सरकारले नागरिकलाई राहदानी दिन्छ।"
SHORT_WITH_BAD_FORM = "नागररक बडापत्र"


def test_the_fixtures_are_what_the_comments_claim():
    assert HEALTHY.count("ि") == HEALTHY.count("े")
    assert SEVERE.count("ि") == 0 < SEVERE.count("े")
    assert len(SHORT_HEALTHY) < MIN_DEVANAGARI_CHARS


# ------------------------------------------------------------------ signal 1: ratio -----------


def test_ratio_counts_i_and_e_and_fires_below_threshold():
    evidence = i_matra_evidence(SEVERE, 600)
    assert (evidence["i_count"], evidence["e_count"], evidence["ratio"]) == (0, 48, 0.0)
    assert evidence["fired"] is True


def test_ratio_does_not_fire_on_healthy_text():
    evidence = i_matra_evidence(HEALTHY, 600)
    assert evidence["ratio"] == 1.0 and evidence["fired"] is False


def test_ratio_threshold_sits_in_the_measured_gap():
    # Measured: damaged documents 0.08..0.42, healthy 1.0..2.28.
    assert 0.42 < I_TO_E_RATIO_THRESHOLD < 1.0


def test_ratio_is_unknown_below_the_minimum_or_without_e():
    short = i_matra_evidence("ि" * 3 + "े" * 30, MIN_DEVANAGARI_CHARS - 1)
    assert short["ratio"] is None and short["fired"] is False
    no_e = i_matra_evidence("ि" * 30, MIN_DEVANAGARI_CHARS)
    assert no_e["ratio"] is None and no_e["fired"] is False  # no division by zero
    assert no_e["no_e_matra"] is True  # ... but it is NOT silent: the absence is itself evidence
    assert short["no_e_matra"] is False  # a short text may have no े by chance


def test_ratio_exactly_at_the_threshold_does_not_fire():
    # 9 / 15 == 0.6 exactly; the comparison is strictly `<`.
    evidence = i_matra_evidence("ि" * 9 + "े" * 15, MIN_DEVANAGARI_CHARS)
    assert evidence["ratio"] == I_TO_E_RATIO_THRESHOLD == 0.6
    assert evidence["fired"] is False
    # One ि fewer (8 / 15 = 0.533) fires.
    assert i_matra_evidence("ि" * 8 + "े" * 15, MIN_DEVANAGARI_CHARS)["fired"] is True


# ------------------------------------------------------------------ signal 2: lexicon ---------


def test_lexicon_reports_which_forms_and_how_often():
    found = known_bad_forms_found("नागररक नागररक अधधकारी और नपे ाल")
    assert found == {"नागररक": 2, "अधधकारी": 1, "नपे ाल": 1}


def test_lexicon_ignores_correct_spellings():
    assert known_bad_forms_found("नागरिक अधिकारी नियमावली पहिलो सेवाहरू नेपाल कार्यविधि नियमहरू") == {}


@pytest.mark.parametrize(
    "form", ["नागररक", "ननयमावली", "अधधकारी", "पहहलो", "सेिाहरू", "नपे ाल", "कायवयिधध", "ननयमहरू"]
)
def test_each_observed_form_is_actually_detected(form):
    assert form in unicode_damage.KNOWN_BAD_FORMS
    assert known_bad_forms_found(f"यो {form} हो") == {form: 1}
    assert detect_unicode_damage(f"यो {form} हो")["severity"] == "partial"


def test_the_lexicon_is_a_tuple_so_it_cannot_serve_as_a_repair_table():
    assert isinstance(unicode_damage.KNOWN_BAD_FORMS, tuple)
    assert len(unicode_damage.KNOWN_BAD_FORMS) == 8


# Correct spellings of the very words the lexicon targets, plus legitimate doubled consonants
# (ननद = sister-in-law): plausible healthy Nepali, which must never be quarantined.
HEALTHY_NEIGHBOURS = (
    "नागरिक अधिकारी नियमावली पहिलो सेवाहरू नेपाल कार्यविधि नियमहरू नागरिकता निर्देशिका "
    "जिल्ला प्रशासन कार्यालय ननद नागर नियम "
) * 10


def test_healthy_near_neighbours_stay_clean():
    assert len(HEALTHY_NEIGHBOURS) > MIN_DEVANAGARI_CHARS
    result = detect_unicode_damage(HEALTHY_NEIGHBOURS)
    assert result["severity"] == "clean" and result["reasons"] == []
    assert result["evidence"]["known_bad_forms"] == {}


def test_nfd_input_is_normalised_before_matching():
    # "ऩ" (U+0929) decomposes to न + nukta in NFD. The bad form must still match and the
    # counts must be identical, because the detector normalises to NFC first.
    composed = PARTIAL + " ऩ"
    decomposed = unicodedata.normalize("NFD", composed)
    assert decomposed != composed  # the fixture really is different text
    assert detect_unicode_damage(decomposed) == detect_unicode_damage(composed)
    assert detect_unicode_damage(decomposed)["evidence"]["known_bad_forms"] == {"नागररक": 1}


# ------------------------------------------------------------------ signal 3: doubled ----------


def test_doubled_consonant_rate_is_per_thousand_devanagari_chars():
    # "ननयम": one doubled pair in 4 Devanagari characters = 250 per 1000.
    assert doubled_consonant_rate("ननयम", 4) == 250.0
    assert doubled_consonant_rate("", 0) == 0.0


def test_a_halant_cluster_is_not_a_doubled_consonant():
    assert doubled_consonant_rate("पक्का", 4) == 0.0  # क + halant + क


def test_doubled_consonants_alone_never_decide_the_verdict():
    # Plenty of doubled consonants, but a healthy ratio and no lexicon form: still clean.
    text = ("ननद " + HEALTHY_SENTENCE) * 12
    result = detect_unicode_damage(text)
    assert result["evidence"]["doubled_consonants_per_1000"] > 0
    assert result["severity"] == "clean" and result["reasons"] == []


# ------------------------------------------------------------------ the severity ladder --------


def test_healthy_text_is_clean():
    result = detect_unicode_damage(HEALTHY)
    assert result["severity"] == "clean" and result["reasons"] == []


def test_low_ratio_is_severe():
    result = detect_unicode_damage(SEVERE)
    assert result["severity"] == "severe"
    assert result["reasons"] == ["i_matra_ratio_below_threshold"]


def test_lexicon_hit_with_healthy_ratio_is_partial_and_the_ratio_did_not_fire():
    result = detect_unicode_damage(PARTIAL)
    assert result["severity"] == "partial"
    assert result["reasons"] == ["known_bad_forms_found"]
    assert result["evidence"]["i_matra"]["fired"] is False  # the visible asymmetry
    assert result["evidence"]["known_bad_forms"] == {"नागररक": 1}


PAD = "कखग" * 170  # 510 Devanagari characters with no ि, े or lexicon form


def test_no_e_matra_in_long_text_is_partial_never_clean():
    result = detect_unicode_damage(PAD + "ि" * 10)
    assert result["severity"] == "partial"
    assert result["reasons"] == ["no_e_matra_to_compare"]


def test_severe_needs_a_minimum_number_of_e_matras():
    min_e = unicode_damage.MIN_E_MATRA_FOR_SEVERE
    # Same low ratio (about 0.5): with one े fewer than the minimum it is only `partial`.
    few = detect_unicode_damage(PAD + "ि" * 7 + "े" * (min_e - 1))
    enough = detect_unicode_damage(PAD + "ि" * 7 + "े" * min_e)
    assert few["severity"] == "partial"
    assert few["reasons"] == ["i_matra_ratio_below_threshold"]  # the evidence is still reported
    assert few["evidence"]["i_matra"]["fired"] is True
    assert enough["severity"] == "severe"


def test_both_signals_firing_is_still_severe_and_lists_both_reasons():
    result = detect_unicode_damage(SEVERE + "नागररक")
    assert result["severity"] == "severe"
    assert result["reasons"] == ["i_matra_ratio_below_threshold", "known_bad_forms_found"]


def test_short_text_is_insufficient_not_clean():
    result = detect_unicode_damage(SHORT_HEALTHY)
    assert result["severity"] == "insufficient_text"
    assert result["evidence"]["i_matra"]["ratio"] is None


def test_a_known_bad_form_is_flagged_even_in_short_text():
    result = detect_unicode_damage(SHORT_WITH_BAD_FORM)
    assert result["severity"] == "partial"


@pytest.mark.parametrize("empty", [None, "", "   "])
def test_empty_input_is_insufficient(empty):
    assert detect_unicode_damage(empty)["severity"] == "insufficient_text"


# ------------------------------------------------------------------ never repairs ---------------


def test_the_result_contains_no_text_and_no_repaired_form():
    text = SEVERE + "नागररक ननयमावली"
    result = detect_unicode_damage(text)
    dumped = json.dumps(result, ensure_ascii=False)
    # Only these keys exist: nothing like "text" or "repaired".
    assert set(result) == {"severity", "reasons", "evidence"}
    assert set(result["evidence"]) == {
        "i_matra",
        "nul_characters",
        "known_bad_forms",
        "doubled_consonants_per_1000",
    }
    # No intended (correct) spelling leaks out, and no input sentence is echoed back.
    for correct in [
        "नागरिक",
        "नियमावली",
        "अधिकारी",
        "पहिलो",
        "सेवाहरू",
        "नेपाल",
        "कार्यविधि",
        "नियमहरू",
    ]:
        assert correct not in dumped
    assert NO_I_SENTENCE not in dumped
    # Every string value is a fixed label or one of the observed bad forms.
    strings = {v for v in _walk(result) if isinstance(v, str)}
    assert strings <= {"severe", "i_matra_ratio_below_threshold", "known_bad_forms_found"} | set(
        unicode_damage.KNOWN_BAD_FORMS
    )


def test_the_input_is_not_modified():
    text = PARTIAL
    snapshot = str(text)
    detect_unicode_damage(text)
    assert text == snapshot


def _walk(value):
    """Every leaf value (dict keys are fixed field names and are checked separately)."""
    if isinstance(value, dict):
        for item in value.values():
            yield from _walk(item)
    elif isinstance(value, list):
        for item in value:
            yield from _walk(item)
    else:
        yield value


# ------------------------------------------------------------------ the CLI ---------------------

DOMAIN = "example.gov.np"
RUN = "2026-01-01T000000Z"


def write_document_records(processed: Path, records: list[dict]) -> None:
    """Fake 007b output: one <sha>.json per record plus index_documents.jsonl, and an HTML record
    that is NOT in the document index and so must be ignored."""
    text_dir = processed / DOMAIN / RUN / "text"
    text_dir.mkdir(parents=True)
    for record in records:
        (text_dir / f"{record['body_sha256']}.json").write_text(
            json.dumps(record, ensure_ascii=False), encoding="utf-8"
        )
    index = "".join(json.dumps({"body_sha256": r["body_sha256"]}) + "\n" for r in records)
    (text_dir / "index_documents.jsonl").write_text(index, encoding="utf-8")
    (text_dir / ("f" * 64 + ".json")).write_text("{not a document record", encoding="utf-8")


def document(sha: str, kind: str, text: str) -> dict:
    record = {"url": f"https://{DOMAIN}/{sha}", "title_hint": sha, "body_sha256": sha, "kind": kind}
    if kind == "pdf":
        half = len(text) // 2  # two pages, to prove the pages are joined
        record["pages"] = [{"text": text[:half]}, {"text": text[half:]}]
    else:
        record["text"] = text
    return record


def test_cli_writes_a_sidecar_keyed_by_hash_and_leaves_records_alone(tmp_path):
    processed = tmp_path / "processed"
    records = [
        document("a" * 64, "pdf", SEVERE),
        document("b" * 64, "docx", PARTIAL),
        document("c" * 64, "pdf", HEALTHY),
    ]
    write_document_records(processed, records)
    record_file = processed / DOMAIN / RUN / "text" / f"{'a' * 64}.json"
    before = record_file.read_bytes()

    sidecar = unicode_damage_run.run(
        tmp_path / "raw" / DOMAIN / RUN, out_root=processed, raw_root_dir=tmp_path / "raw"
    )

    assert sidecar == (processed / DOMAIN / RUN / "quality" / "unicode_damage.json").resolve()
    data = json.loads(sidecar.read_text(encoding="utf-8"))
    assert list(data) == ["a" * 64, "b" * 64, "c" * 64]  # the HTML-ish stray file is ignored
    assert [data[sha]["severity"] for sha in data] == ["severe", "partial", "clean"]
    assert data["a" * 64]["url"] == f"https://{DOMAIN}/{'a' * 64}"
    assert "evidence" in data["a" * 64]
    assert record_file.read_bytes() == before  # 007b's records are never mutated
    assert not list(sidecar.parent.glob("*.tmp"))


def test_cli_second_run_is_byte_identical(tmp_path):
    processed = tmp_path / "processed"
    write_document_records(processed, [document("a" * 64, "pdf", SEVERE)])
    first = unicode_damage_run.run(
        tmp_path / "raw" / DOMAIN / RUN, out_root=processed, raw_root_dir=tmp_path / "raw"
    ).read_bytes()
    second = unicode_damage_run.run(
        tmp_path / "raw" / DOMAIN / RUN, out_root=processed, raw_root_dir=tmp_path / "raw"
    ).read_bytes()
    assert first == second


def test_cli_without_007b_output_fails_loudly(tmp_path):
    (tmp_path / "processed" / DOMAIN / RUN / "text").mkdir(parents=True)
    with pytest.raises(ExtractionError, match="step 007b"):
        unicode_damage_run.run(
            tmp_path / "raw" / DOMAIN / RUN, out_root=tmp_path / "processed", raw_root_dir=tmp_path / "raw"
        )


def test_cli_report_prints_the_floor_and_the_partial_asymmetry(tmp_path, capsys):
    processed = tmp_path / "processed"
    write_document_records(processed, [document("b" * 64, "docx", PARTIAL)])
    unicode_damage_run.run(
        tmp_path / "raw" / DOMAIN / RUN, out_root=processed, raw_root_dir=tmp_path / "raw"
    )
    out = capsys.readouterr().out
    assert "ratio did NOT fire" in out
    assert "NOT 'verified clean'" in out


@pytest.mark.parametrize(
    "bad_content",
    ["{this is not json", json.dumps({"kind": "pdf", "url": "u", "title_hint": None})],
    ids=["corrupt_json", "missing_key"],
)
def test_cli_names_the_offending_record_instead_of_a_traceback(tmp_path, bad_content):
    processed = tmp_path / "processed"
    write_document_records(processed, [document("a" * 64, "pdf", HEALTHY)])
    broken = processed / DOMAIN / RUN / "text" / f"{'a' * 64}.json"
    broken.write_text(bad_content, encoding="utf-8")
    with pytest.raises(ExtractionError, match=("a" * 64) + r"\.json"):
        unicode_damage_run.run(
            tmp_path / "raw" / DOMAIN / RUN, out_root=processed, raw_root_dir=tmp_path / "raw"
        )
    assert not (processed / DOMAIN / RUN / "quality").exists()  # nothing half-written


def test_cli_names_a_record_that_the_index_lists_but_is_missing(tmp_path):
    processed = tmp_path / "processed"
    write_document_records(processed, [document("a" * 64, "pdf", HEALTHY)])
    (processed / DOMAIN / RUN / "text" / f"{'a' * 64}.json").unlink()
    with pytest.raises(ExtractionError, match=("a" * 64) + r"\.json"):
        unicode_damage_run.run(
            tmp_path / "raw" / DOMAIN / RUN, out_root=processed, raw_root_dir=tmp_path / "raw"
        )


def test_a_site_with_no_documents_at_all_is_a_no_op_not_an_error(tmp_path):
    """election.gov.np is 11 pages and 0 PDFs. 007b runs, finds nothing, and writes an EMPTY
    index -- and 008b used to answer "run step 007b first", which was false and stopped the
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

    sidecar = unicode_damage_run.run(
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
        unicode_damage_run.run(
            tmp_path / "raw" / DOMAIN / RUN,
            out_root=processed,
            raw_root_dir=tmp_path / "raw",
        )


# --- NUL is proof of a lost glyph (pypdfium2 emits it for an unmapped glyph) ---------------------

NUL = chr(0)  # never a literal, so this file cannot contain a real NUL byte


def test_one_nul_outranks_an_otherwise_clean_verdict():
    assert detect_unicode_damage(HEALTHY)["severity"] == "clean"
    result = detect_unicode_damage(HEALTHY + NUL)
    assert result["severity"] == "severe"
    assert "nul_characters_in_text" in result["reasons"]


def test_a_nul_in_very_short_text_is_still_severe():
    assert detect_unicode_damage(SHORT_HEALTHY)["severity"] == "insufficient_text"
    result = detect_unicode_damage(SHORT_HEALTHY + NUL)
    assert result["severity"] == "severe"
    assert result["reasons"] == ["nul_characters_in_text"]


def test_nul_evidence_counts_every_nul():
    text = HEALTHY + NUL + "प्रयोगकता" + NUL + "हरुको" + NUL
    assert detect_unicode_damage(text)["evidence"]["nul_characters"] == 3


def test_text_without_nul_reports_zero_and_keeps_its_severity():
    for text, expected in ((HEALTHY, "clean"), (SEVERE, "severe"), (PARTIAL, "partial")):
        result = detect_unicode_damage(text)
        assert result["severity"] == expected
        assert result["evidence"]["nul_characters"] == 0
        assert "nul_characters_in_text" not in result["reasons"]
