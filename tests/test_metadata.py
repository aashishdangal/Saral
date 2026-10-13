"""Offline tests for processing/metadata.py and metadata_run.py (step 010b).

Every fixture is built here: no data/ and no government files. The CLI tests write a tiny fake
crawl (raw manifest) and a tiny fake processed run (plan, text, OCR) inside tmp_path. Each test names
the rule it guards; the comments say what a broken rule would look like, so a reader can see that
the test can fail.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from processing import metadata_run
from processing.extract_run import ExtractionError
from processing.metadata import (
    MetadataError,
    build_tags,
    check_crawl_date,
    check_plan,
    count_scripts,
    decide_language,
    language_from_text,
    match_document_type,
)
from processing.site_rules import (
    DEFAULT_RULES_PATH,
    DocumentTypeRule,
    MetadataSettings,
    SiteConfigError,
    load_metadata_settings,
)

DOMAIN = "example.gov.test"
RUN = "2026-01-01T000000Z"
NEPALI = "नेपाल सरकारको राहदानी सेवा "  # 26 Devanagari characters per repetition
ENGLISH = "How to apply for a passport at the office. "  # 33 ASCII letters per repetition

SETTINGS = MetadataSettings(
    office_name_ne="कार्यालय",
    office_name_en="The Office",
    government_level="federal",
    province=None,
    district=None,
    local_level=None,
    language_ne_min_share=0.9,
    language_en_max_share=0.1,
    language_min_letters=50,
    language_title_min_letters=5,
    language_site_default="ne",
)


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def settings(**overrides) -> MetadataSettings:
    return MetadataSettings(**{**SETTINGS.__dict__, **overrides})


# ------------------------------------------------------------------------ language ------------


def test_count_scripts_counts_letters_not_digits_or_punctuation():
    # "2025" and "(!)" are not evidence of any language; Devanagari digits ARE Nepali script.
    assert count_scripts("abc 2025 (!)") == (0, 3)
    assert count_scripts("नेपाल १२ ।") == (len("नेपाल") + 2 + 1, 0)


def test_language_cut_offs_are_inclusive_at_both_ends():
    # 9 Devanagari + 1 Latin = exactly 0.9 -> ne; 1 + 9 = exactly 0.1 -> en. If the comparisons
    # were `>` / `<` these two would both come out "mixed".
    args = (10, 0.9, 0.1)
    assert language_from_text("न" * 9 + "a", *args) == "ne"
    assert language_from_text("न" * 1 + "a" * 9, *args) == "en"
    assert language_from_text("न" * 5 + "a" * 5, *args) == "mixed"


def test_language_needs_min_letters_exactly():
    assert language_from_text("a" * 49, 50, 0.9, 0.1) is None
    assert language_from_text("a" * 50, 50, 0.9, 0.1) == "en"
    assert language_from_text(None, 50, 0.9, 0.1) is None
    assert language_from_text("", 1, 0.9, 0.1) is None


def test_body_decides_when_it_is_long_enough_even_if_the_title_disagrees():
    language, source, share = decide_language(NEPALI * 3, "How to apply for a passport", SETTINGS)
    assert (language, source, share) == ("ne", "body", 1.0)


def test_a_short_body_falls_back_to_the_title():
    language, source, share = decide_language(
        "No contents found.", "How to apply for a passport", SETTINGS
    )
    # A too-short body has no share, even though the title decided: the stored number is the body's.
    assert (language, source, share) == ("en", "title", None)
    language, source, share = decide_language("Updated: Sat", "नागरिक बडापत्र", SETTINGS)
    assert (language, source, share) == ("ne", "title", None)


def test_no_usable_body_or_title_falls_back_to_the_site_default_and_says_so():
    for title in (None, "", "2082", "ab"):  # no title, digits only, too few letters
        assert decide_language("short", title, SETTINGS) == ("ne", "site_default", None)
    # The default is the configured one, not a hardcoded "ne".
    assert decide_language("short", None, settings(language_site_default="en")) == (
        "en",
        "site_default",
        None,
    )


def test_a_title_has_its_own_lower_bar_than_a_body():
    # 13 letters would fail the 50-letter body bar; as a title it is enough.
    assert decide_language("", "नागरिक बडापत्र", SETTINGS)[1] == "title"
    assert decide_language("", "नागरिक बडापत्र", settings(language_title_min_letters=50))[1] == (
        "site_default"
    )


def test_the_body_share_is_stored_rounded_to_3_places_but_decided_unrounded():
    # 2 Devanagari + 1 Latin = 0.666...; stored as 0.667. With the ne cut-off at 0.6667 the exact
    # share (0.66666...) is BELOW it, so the label is "mixed" although the stored 0.667 is above:
    # the label must come from the exact value, the stored number is only for the reader.
    loose = settings(language_min_letters=3, language_ne_min_share=0.6667)
    assert decide_language("नेa", None, loose) == ("mixed", "body", 0.667)


# ---------------------------------------------------------------------- document_type ---------


def rule(kind, title=None, path=None):
    import re

    return DocumentTypeRule(
        kind, re.compile(title) if title else None, re.compile(path) if path else None
    )


def test_first_matching_rule_wins():
    rules = (rule("act", title="^राहदानी"), rule("rules", title="^राहदानी नियमावली"))
    # The second rule matches too; a "last match wins" bug would return "rules".
    assert match_document_type("https://x.test/a", "राहदानी नियमावली, २०७७", rules) == "act"


def test_no_match_is_none_not_a_guess():
    rules = (rule("act", title="^ऐन"),)
    assert match_document_type("https://x.test/a", "something else", rules) is None
    assert match_document_type("https://x.test/a", None, rules) is None
    assert match_document_type("https://x.test/a", "anything", ()) is None


def test_a_rule_with_title_and_path_needs_both():
    rules = (rule("form", title="Form", path="^/uploads/"),)
    assert match_document_type("https://x.test/uploads/a.pdf", "Some Form", rules) == "form"
    assert match_document_type("https://x.test/other/a.pdf", "Some Form", rules) is None
    assert match_document_type("https://x.test/uploads/a.pdf", "Other", rules) is None
    assert match_document_type("https://x.test/uploads/a.pdf", None, rules) is None


def test_path_rule_looks_at_the_path_not_the_host_or_query():
    rules = (rule("service_page", path="^/process/"),)
    assert match_document_type("https://process.x.test/other?q=/process/", None, rules) is None
    assert match_document_type("https://x.test/process/3?x=1", None, rules) == "service_page"


# The real titles of the 2026-10-12 run and the type each must get (the brief's table). Loaded from
# the real site_rules.toml, so an edit to a pattern that breaks one of them turns this red.
REAL_TITLES = [
    ("https://h/ne/pages/PassportAct2076", "राहदानी ऐन, २०७६", "act"),
    ("https://h/uploads/a.pdf", "राहदानी नियमावली, २०७७", "rules"),
    ("https://h/uploads/a.pdf", "राहदानी नियमावली, २०७७-१", "rules"),
    ("https://h/uploads/a.pdf", "राहदानी नियमावली, २०८१", "rules"),
    ("https://h/uploads/a.pdf", "राहदानी कार्यविधि, २०७८", "procedure"),
    ("https://h/uploads/a.pdf", "राहदानी निर्देशिका (पहिलो संशोधन), २०७१", "directive"),
    ("https://h/uploads/a.pdf", "नागरिक बडापत्र", "citizen_charter"),
    ("https://h/uploads/a.pdf", "MRP Offline Application Form", "form"),
    ("https://h/uploads/a.pdf", "Sample of Application for Enlistment", "form"),
    ("https://h/uploads/a.pdf", "DISTRICT VERIFICATION SAMPLE", "form"),
    ("https://h/uploads/a.pdf", "Passport Brochure", "brochure"),
    ("https://h/uploads/a.pdf", "Important information on ePassports", "brochure"),
    ("https://h/uploads/a.pdf", "सङ्गठनात्मक चित्रपट", "org_chart"),
    (
        "https://h/uploads/a.pdf",
        "ISO 3166-1-alpha-3 for Personalization of Place of Birth",
        "reference",
    ),
    ("https://h/uploads/a.pdf", "Proactive Disclosure", "disclosure"),
    (
        "https://h/uploads/a.docx",
        "Documents required for Official, service and Diplomatic Passport",
        "requirements",
    ),
    ("https://h/process/process-7", "How to apply for an Ordinary Passport?", "service_page"),
    ("https://h/en/process/process-7", "How to apply", "service_page"),
    (
        "https://h/pages/Official-Service-Diplomatic-App-Process",
        "Official, Service तथा Diplomatic",
        "service_page",
    ),
    # Known department background (developer decision, 2026-10-13): the same five pages the
    # filtering rules keep as `department_background`.
    ("https://h/pages/ISO-9001-2015", "ISO 9001:2015", "department_background"),
    ("https://h/pages/privacy-policy", "गोपनीयता नीति", "department_background"),
    ("https://h/ne/pages/introduction-of-dop", "विभागको परिचय", "department_background"),
    ("https://h/staffs", "Staff-list", "department_background"),
    ("https://h/former-director-generals", "Former Director Generals", "department_background"),
    ("https://h/en/staffs/", "Staff-list", "department_background"),
    # Online-payment terms and conditions: typed `fees`, but see the caveat in site_rules.toml.
    ("https://h/online-payment", "अनलाइन भुक्तानी", "fees"),
    # Unclear -> null (the review queue), not "other" and not "service_page". `contact` was
    # considered and NOT added, so the contact page stays null.
    ("https://h/concurrent-locations", "नियोगमा सम्पर्क", None),
    ("https://h/uploads/a.pdf", "A title nobody planned for", None),
    ("https://h/uploads/a.pdf", None, None),
]


@pytest.mark.parametrize(("url", "title", "expected"), REAL_TITLES)
def test_real_titles_get_the_expected_type(url, title, expected):
    real = load_metadata_settings("nepalpassport.gov.np", DEFAULT_RULES_PATH)
    assert match_document_type(url, title, real.document_types) == expected


# --------------------------------------------------------------------------- settings ---------


def test_real_site_settings_load_with_the_verified_office_names():
    real = load_metadata_settings("nepalpassport.gov.np", DEFAULT_RULES_PATH)
    assert real.office_name_ne == "राहदानी विभाग"
    assert real.office_name_en == "Department of Passports"
    assert real.government_level == "federal"
    assert (real.province, real.district, real.local_level) == (None, None, None)
    assert (real.language_ne_min_share, real.language_en_max_share) == (0.6, 0.1)
    assert (real.language_min_letters, real.language_site_default) == (50, "ne")


def write_rules(tmp_path: Path, metadata_body: str, extra: str = "") -> Path:
    path = tmp_path / "rules.toml"
    path.write_text(
        f'[sites."{DOMAIN}".metadata]\n{metadata_body}\n{extra}', encoding="utf-8", newline="\n"
    )
    return path


GOOD_BODY = """
office_name_ne = "कार्यालय"
office_name_en = "The Office"
government_level = "federal"
language_ne_min_share = 0.9
language_en_max_share = 0.1
language_min_letters = 50
language_title_min_letters = 5
language_site_default = "ne"
"""


def test_settings_load_from_a_small_rules_file(tmp_path):
    extra = f'[[sites."{DOMAIN}".metadata.document_types]]\ndocument_type = "act"\ntitle_regex = "^Act"\n'
    loaded = load_metadata_settings(DOMAIN, write_rules(tmp_path, GOOD_BODY, extra))
    assert loaded.document_types[0].document_type == "act"
    assert loaded.office_name_ne == "कार्यालय"


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ('office_name_en = "The Office"', 'office_name_en = " "', "must not be empty"),
        ('government_level = "federal"', 'government_level = "national"', "government_level"),
        ('government_level = "federal"', 'government_level = "provincial"', "must set province"),
        (
            'government_level = "federal"',
            'government_level = "federal"\nprovince = "Bagmati"',
            "no province",
        ),
        ("language_ne_min_share = 0.9", "language_ne_min_share = 0.05", "language_en_max_share"),
        ("language_min_letters = 50", "language_min_letters = 0", "language_min_letters"),
        (
            'language_site_default = "ne"',
            'language_site_default = "unknown"',
            "language_site_default",
        ),
        ('language_site_default = "ne"\n', "", "missing: language_site_default"),
    ],
)
def test_bad_settings_are_refused(tmp_path, old, new, message):
    # Each case would load silently if the matching validation line were deleted.
    assert old in GOOD_BODY
    with pytest.raises(SiteConfigError, match=message):
        load_metadata_settings(DOMAIN, write_rules(tmp_path, GOOD_BODY.replace(old, new)))


def test_document_type_rules_are_validated(tmp_path):
    header = f'[[sites."{DOMAIN}".metadata.document_types]]\n'
    for extra, message in (
        (header + 'document_type = "act"\n', "no title_regex or path_regex"),
        (header + 'title_regex = "x"\n', "no document_type"),
        (header + 'document_type = "act"\ntitle_regex = "("\n', "bad regex"),
    ):
        with pytest.raises(SiteConfigError, match=message):
            load_metadata_settings(DOMAIN, write_rules(tmp_path, GOOD_BODY, extra))


def test_a_site_without_a_metadata_table_is_an_error(tmp_path):
    with pytest.raises(SiteConfigError, match="No"):
        load_metadata_settings("other.gov.test", write_rules(tmp_path, GOOD_BODY))


# ------------------------------------------------------------------------- crawl_date ---------


def test_crawl_date_must_be_a_timestamp_with_a_timezone():
    good = "2026-10-12T03:22:39.801204+00:00"
    assert check_crawl_date(good, "u") == good  # returned unchanged, microseconds and all
    for bad in ("2026-10-12T03:22:39", "yesterday", "", None):
        with pytest.raises(MetadataError):
            check_crawl_date(bad, "https://x.test/a")


# ----------------------------------------------------------------------------- the plan --------


def entry(url, title="A title", authoritative="text", include=True, reason="unique_text"):
    return {
        "url": url,
        "title_hint": title,
        "authoritative_text": authoritative,
        "include_in_chunking": include,
        "strip_block_shas": [],
        "reason": reason,
    }


def plan_of(entries: dict) -> dict:
    reasons: dict[str, int] = {}
    for e in entries.values():
        reasons[e["reason"]] = reasons.get(e["reason"], 0) + 1
    return {"record_version": 1, "counts": {"reasons": reasons}, "records": entries}


WHEN = "2026-10-12T03:22:39.801204+00:00"


@pytest.mark.parametrize("reason", ["ocr_missing", "preeti_missing", "route_unknown"])
def test_a_plan_with_pipeline_gaps_is_refused(reason):
    plan = plan_of({"a": entry("https://x.test/a", include=False, reason=reason)})
    with pytest.raises(MetadataError, match=reason):
        check_plan(plan)
    with pytest.raises(MetadataError):
        build_tags(plan, {}, {}, SETTINGS)


def test_the_gap_check_also_reads_the_records_not_only_the_counts():
    # counts.reasons says all is well, but a record carries a gap reason: still refused.
    plan = plan_of({"a": entry("https://x.test/a", include=False, reason="route_unknown")})
    plan["counts"]["reasons"] = {"unique_text": 1}
    with pytest.raises(MetadataError, match="route_unknown"):
        check_plan(plan)


def test_expected_exclusions_do_not_block_the_run():
    # quarantined / ocr_incomplete are normal exclusions, not pipeline gaps.
    plan = plan_of({"a": entry("https://x.test/a", include=False, reason="quarantined")})
    assert build_tags(plan, {}, {}, SETTINGS)["counts"]["excluded"] == 1


def test_build_tags_tags_included_records_and_lists_excluded_ones():
    plan = plan_of(
        {
            "h1": entry("https://x.test/process/1", "सेवा कसरी लिने", include=True),
            "h2": entry(
                "https://x.test/f.pdf",
                "Passport Brochure",
                "ocr",
                reason="ocr_supersedes_text_layer",
            ),
            "h3": entry(
                "https://x.test/g.pdf",
                "नागरिक बडापत्र",
                "preeti",
                include=False,
                reason="quarantined",
            ),
        }
    )
    tags = build_tags(
        plan, {"h1": NEPALI * 3, "h2": ENGLISH * 3}, {"h1": WHEN, "h2": WHEN}, SETTINGS
    )
    assert tags["records"].keys() == {"h1", "h2"}
    assert tags["excluded"] == {
        "h3": {"source_url": "https://x.test/g.pdf", "reason": "quarantined"}
    }
    first = tags["records"]["h1"]
    assert first == {
        "content_hash": "h1",
        "source_url": "https://x.test/process/1",
        "title": "सेवा कसरी लिने",
        "crawl_date": WHEN,
        "office_name_ne": "कार्यालय",
        "office_name_en": "The Office",
        "government_level": "federal",
        "province": None,
        "district": None,
        "local_level": None,
        "language": "ne",
        "language_source": "body",
        "language_share": 1.0,
        "document_type": None,  # SETTINGS holds no document_types rules, so nothing can match
        "is_ocr": False,
    }
    second = tags["records"]["h2"]
    assert (second["language"], second["is_ocr"]) == ("en", True)  # is_ocr follows the plan


def test_build_tags_counts_every_axis():
    rules = (rule("brochure", title="Brochure"),)
    plan = plan_of(
        {
            "a": entry("https://x.test/a", "Passport Brochure"),
            "b": entry("https://x.test/b", "Unmatched title"),
            "c": entry("https://x.test/c", "नागरिक बडापत्र"),
        }
    )
    texts = {"a": ENGLISH * 3, "b": NEPALI * 3 + ENGLISH * 3, "c": "short"}
    counts = build_tags(plan, texts, dict.fromkeys("abc", WHEN), settings(document_types=rules))[
        "counts"
    ]
    assert counts["records"] == 3 and counts["excluded"] == 0
    assert counts["language"] == {"ne": 1, "en": 1, "mixed": 1}
    assert counts["language_source"] == {"body": 2, "title": 1, "site_default": 0}
    assert counts["document_type"] == {"brochure": 1}
    assert counts["document_type_null"] == 2


def test_a_record_without_a_manifest_date_is_an_error_not_a_made_up_date():
    plan = plan_of({"a": entry("https://x.test/a")})
    with pytest.raises(MetadataError, match="https://x.test/a") as caught:
        build_tags(plan, {"a": NEPALI * 3}, {}, SETTINGS)
    # The message names the missing DATE, not the missing entry (a row can exist without one).
    assert "no manifest entry" not in str(caught.value)
    assert "fetched_at date" in str(caught.value)


def test_a_record_without_text_is_an_error():
    plan = plan_of({"a": entry("https://x.test/a")})
    with pytest.raises(MetadataError, match="no authoritative text"):
        build_tags(plan, {}, {"a": WHEN}, SETTINGS)


def test_an_empty_title_becomes_null():
    plan = plan_of({"a": entry("https://x.test/a", title="")})
    tags = build_tags(plan, {"a": NEPALI * 3}, {"a": WHEN}, SETTINGS)
    assert tags["records"]["a"]["title"] is None


# --------------------------------------------------------------------------- the CLI ----------

RULES_EXTRA = (
    f'[[sites."{DOMAIN}".metadata.document_types]]\n'
    'document_type = "form"\ntitle_regex = "Application Form"\n\n'
    f'[[sites."{DOMAIN}".metadata.document_types]]\n'
    'document_type = "service_page"\npath_regex = "^/process/"\n'
)


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8", newline="\n")


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
        encoding="utf-8",
        newline="\n",
    )


URL_NE = f"https://{DOMAIN}/process/ne"
URL_NE_ALIAS = f"https://{DOMAIN}/process/ne-alias"
URL_EN = f"https://{DOMAIN}/process/en"
URL_STUB = f"https://{DOMAIN}/pages/stub"
URL_FORM = f"https://{DOMAIN}/uploads/form.pdf"
URL_LEGACY = f"https://{DOMAIN}/uploads/legacy.pdf"
PAGES = {
    URL_NE: ("सेवा कसरी लिने", NEPALI * 3),
    URL_EN: ("How to apply", ENGLISH * 3),
    URL_STUB: ("Where to apply for a passport?", "No contents found."),
}
FORM_OCR_TEXT = ENGLISH * 3
FORM_TEXT_LAYER = NEPALI * 3  # the damaged layer the plan does NOT call authoritative
DATE_NE, DATE_NE_ALIAS = "2026-01-01T02:00:00+00:00", "2026-01-01T01:00:00+00:00"


def make_run(tmp_path: Path, *, with_manifest_row_for: set[str] | None = None) -> Path:
    """A processed run, a raw manifest and a plan; returns the processed run directory."""
    out = tmp_path / "processed" / DOMAIN / RUN
    text_dir = out / "text"
    html_rows, entries, manifest = [], {}, []
    for url, (title, body) in PAGES.items():
        key = sha(url)
        html_rows.append({"url": url, "title_hint": title, "body_sha256": key})
        write_json(text_dir / f"{key}.json", {"segments": [{"source": "dom", "text": body}]})
        entries[key] = entry(url, title)
        manifest.append(
            # The crawler's own fields, deliberately WRONG: every row claims Nepali. Metadata must
            # measure the text instead (this is the trap the 010b brief describes).
            {
                "url": url,
                "body_sha256": key,
                "fetched_at": "2026-01-01T03:00:00+00:00",
                "language": "ne",
                "discovered_language": "ne",
            }
        )
    # One body fetched under a second, EARLIER URL: the plan's URL decides which date is used.
    manifest.append(
        {
            "url": URL_NE_ALIAS,
            "body_sha256": sha(URL_NE),
            "fetched_at": DATE_NE_ALIAS,
            "language": "ne",
        }
    )
    manifest[0]["fetched_at"] = DATE_NE
    write_jsonl(text_dir / "index.jsonl", html_rows)

    form, legacy = sha(URL_FORM), sha(URL_LEGACY)
    write_jsonl(
        text_dir / "index_documents.jsonl",
        [
            {"url": URL_FORM, "title_hint": "MRP Offline Application Form", "body_sha256": form},
            {"url": URL_LEGACY, "title_hint": "नागरिक बडापत्र", "body_sha256": legacy},
        ],
    )
    for key, layer in ((form, FORM_TEXT_LAYER), (legacy, "g]kfn ;/sf/")):
        write_json(text_dir / f"{key}.json", {"kind": "pdf", "pages": [{"text": layer}]})
    write_jsonl(out / "ocr" / "index.jsonl", [{"body_sha256": form}])
    write_json(out / "ocr" / f"{form}.json", {"complete": True, "pages": [{"text": FORM_OCR_TEXT}]})
    entries[form] = entry(
        URL_FORM, "MRP Offline Application Form", "ocr", reason="ocr_supersedes_text_layer"
    )
    entries[legacy] = entry(
        URL_LEGACY, "नागरिक बडापत्र", "preeti", include=False, reason="quarantined"
    )
    for url in (URL_FORM, URL_LEGACY):
        manifest.append(
            {
                "url": url,
                "body_sha256": sha(url),
                "fetched_at": "2026-01-01T04:00:00+00:00",
                "language": "ne",
            }
        )

    skip = with_manifest_row_for
    if skip is not None:
        manifest = [m for m in manifest if m["url"] in skip]
    write_jsonl(tmp_path / "raw" / DOMAIN / RUN / "manifest.jsonl", manifest)
    write_json(out / "dedup" / "plan.json", plan_of(entries))
    return out


def run_cli(tmp_path: Path, settings: MetadataSettings = SETTINGS) -> Path:
    path, _ = run_cli_with_tags(tmp_path, settings)
    return path


def run_cli_with_tags(tmp_path: Path, settings: MetadataSettings = SETTINGS):
    return metadata_run.run(
        tmp_path / "processed" / DOMAIN / RUN,
        settings=settings,
        raw_root_dir=tmp_path / "raw",
        out_root=tmp_path / "processed",
    )


def tree_hash(root: Path, skip: str = "metadata") -> dict[str, str]:
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file() and skip not in p.relative_to(root).parts
    }


def read_tags(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def test_cli_measures_language_from_the_text_not_from_the_crawlers_field(tmp_path):
    make_run(tmp_path)
    records = read_tags(run_cli(tmp_path))["records"]
    # Every manifest row says language "ne". The English page must still be "en".
    assert records[sha(URL_EN)]["language"] == "en"
    assert records[sha(URL_NE)]["language"] == "ne"


def test_cli_reads_the_authoritative_text_not_the_text_layer(tmp_path):
    make_run(tmp_path)
    rules = (rule("form", title="Application Form"),)
    form = read_tags(run_cli(tmp_path, settings(document_types=rules)))["records"][sha(URL_FORM)]
    # The text layer is Nepali, the OCR text English; the plan says "ocr", so "en", and is_ocr.
    assert (form["language"], form["language_source"], form["is_ocr"]) == ("en", "body", True)
    assert form["document_type"] == "form"


def test_cli_stub_page_falls_back_to_its_title(tmp_path):
    make_run(tmp_path)
    stub = read_tags(run_cli(tmp_path))["records"][sha(URL_STUB)]
    assert (stub["language"], stub["language_source"]) == ("en", "title")


def test_cli_crawl_date_is_the_manifest_row_of_the_plans_url(tmp_path):
    make_run(tmp_path)
    records = read_tags(run_cli(tmp_path))["records"]
    # The same body was also fetched earlier under another URL; that date must not leak in.
    assert records[sha(URL_NE)]["crawl_date"] == DATE_NE
    assert records[sha(URL_EN)]["crawl_date"] == "2026-01-01T03:00:00+00:00"


def test_cli_excluded_record_is_listed_not_tagged(tmp_path):
    make_run(tmp_path)
    tags = read_tags(run_cli(tmp_path))
    assert sha(URL_LEGACY) not in tags["records"]
    assert tags["excluded"][sha(URL_LEGACY)]["reason"] == "quarantined"
    assert tags["counts"]["records"] == 4 and tags["counts"]["excluded"] == 1


def test_cli_second_run_is_byte_identical(tmp_path):
    make_run(tmp_path)
    first = run_cli(tmp_path).read_bytes()
    second = run_cli(tmp_path).read_bytes()
    assert first == second


def test_cli_writes_only_inside_metadata(tmp_path):
    out = make_run(tmp_path)
    raw = tmp_path / "raw"
    before, raw_before = tree_hash(out), tree_hash(raw)
    path = run_cli(tmp_path)
    assert path == out / "metadata" / "tags.json"
    assert tree_hash(out) == before
    assert tree_hash(raw) == raw_before
    assert [p.name for p in (out / "metadata").iterdir()] == ["tags.json"]  # no .tmp left behind


def test_cli_without_a_plan_fails_and_writes_no_metadata_folder(tmp_path):
    out = make_run(tmp_path)
    (out / "dedup" / "plan.json").unlink()
    with pytest.raises(ExtractionError, match="010a"):
        run_cli(tmp_path)
    assert not (out / "metadata").exists()


def test_cli_without_a_manifest_fails_and_writes_no_metadata_folder(tmp_path):
    out = make_run(tmp_path)
    (tmp_path / "raw" / DOMAIN / RUN / "manifest.jsonl").unlink()
    with pytest.raises(ExtractionError, match=r"manifest\.jsonl"):
        run_cli(tmp_path)
    assert not (out / "metadata").exists()


def test_cli_without_the_text_index_fails_and_writes_no_metadata_folder(tmp_path):
    out = make_run(tmp_path)
    (out / "text" / "index.jsonl").unlink()
    with pytest.raises(ExtractionError, match="007a"):
        run_cli(tmp_path)
    assert not (out / "metadata").exists()


def test_cli_record_missing_from_the_manifest_fails_loudly(tmp_path):
    out = make_run(tmp_path, with_manifest_row_for={URL_NE, URL_EN, URL_FORM})  # URL_STUB lacks one
    with pytest.raises(ExtractionError, match=URL_STUB):
        run_cli(tmp_path)
    assert not (out / "metadata").exists()


def test_cli_manifest_row_for_a_different_url_does_not_stand_in(tmp_path):
    # URL_NE_ALIAS has the same body as URL_NE but is not the plan's URL. Only that row exists for
    # the NE body here, so the record has no date of its own and the run must stop.
    out = make_run(tmp_path, with_manifest_row_for={URL_NE_ALIAS, URL_EN, URL_STUB, URL_FORM})
    with pytest.raises(ExtractionError, match=URL_NE):
        run_cli(tmp_path)
    assert not (out / "metadata").exists()


def test_cli_a_manifest_row_without_a_date_does_not_count(tmp_path):
    out = make_run(tmp_path)
    path = tmp_path / "raw" / DOMAIN / RUN / "manifest.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    for row in rows:
        if row["url"] == URL_EN:
            row["fetched_at"] = None
    write_jsonl(path, rows)
    with pytest.raises(ExtractionError, match=URL_EN):
        run_cli(tmp_path)
    assert not (out / "metadata").exists()


@pytest.mark.parametrize("reason", ["ocr_missing", "preeti_missing", "route_unknown"])
def test_cli_refuses_a_plan_with_pipeline_gaps(tmp_path, reason):
    out = make_run(tmp_path)
    plan_path = out / "dedup" / "plan.json"
    plan = read_tags(plan_path)
    plan["records"][sha(URL_LEGACY)]["reason"] = reason
    plan["counts"]["reasons"] = {reason: 1}
    write_json(plan_path, plan)
    with pytest.raises(ExtractionError, match=reason):
        run_cli(tmp_path)
    assert not (out / "metadata").exists()


def test_cli_a_manifest_line_that_is_not_json_names_its_line(tmp_path):
    make_run(tmp_path)
    path = tmp_path / "raw" / DOMAIN / RUN / "manifest.jsonl"
    path.write_text(
        path.read_text(encoding="utf-8") + "{not json\n", encoding="utf-8", newline="\n"
    )
    with pytest.raises(ExtractionError, match="line"):
        run_cli(tmp_path)


def test_cli_returns_the_tags_it_wrote(tmp_path):
    make_run(tmp_path)
    path, tags = run_cli_with_tags(tmp_path)
    assert tags == read_tags(path)


def test_cli_stores_the_body_share_and_null_when_the_body_was_too_short(tmp_path):
    make_run(tmp_path)
    records = read_tags(run_cli(tmp_path))["records"]
    assert records[sha(URL_NE)]["language_share"] == 1.0
    assert records[sha(URL_EN)]["language_share"] == 0.0
    assert records[sha(URL_STUB)]["language_share"] is None  # decided by the title


def test_cli_measures_language_on_the_text_after_the_shared_blocks_are_stripped(tmp_path):
    out = make_run(tmp_path)
    key = sha(URL_NE)
    faq = NEPALI * 10  # a long shared Nepali block this page carries but 010a strips from it
    own = ENGLISH * 2  # the page's own text: English
    write_json(
        out / "text" / f"{key}.json", {"segments": [{"source": "dom", "text": f"{own}\n{faq}"}]}
    )
    write_json(out / "text" / "shared_blocks.json", {"blocks": [{"sha256": "blk1", "text": faq}]})
    plan_path = out / "dedup" / "plan.json"
    plan = read_tags(plan_path)
    plan["records"][key]["strip_block_shas"] = ["blk1"]
    write_json(plan_path, plan)
    record = read_tags(run_cli(tmp_path))["records"][key]
    # Measured on the unstripped text this would be "ne" (the FAQ dominates), not the page's own.
    assert (record["language"], record["language_source"], record["language_share"]) == (
        "en",
        "body",
        0.0,
    )


def test_cli_a_stripped_page_left_with_too_little_text_falls_back_to_its_title(tmp_path):
    out = make_run(tmp_path)
    key = sha(URL_NE)
    faq = ENGLISH * 10
    write_json(
        out / "text" / f"{key}.json", {"segments": [{"source": "dom", "text": f"Hi.\n{faq}"}]}
    )
    write_json(out / "text" / "shared_blocks.json", {"blocks": [{"sha256": "blk1", "text": faq}]})
    plan_path = out / "dedup" / "plan.json"
    plan = read_tags(plan_path)
    plan["records"][key]["strip_block_shas"] = ["blk1"]
    write_json(plan_path, plan)
    record = read_tags(run_cli(tmp_path))["records"][key]
    assert (record["language"], record["language_source"]) == ("ne", "title")  # title: सेवा कसरी लिने


def test_cli_a_stripped_block_missing_from_shared_blocks_is_an_error(tmp_path):
    out = make_run(tmp_path)
    plan_path = out / "dedup" / "plan.json"
    plan = read_tags(plan_path)
    plan["records"][sha(URL_NE)]["strip_block_shas"] = ["no-such-block"]
    write_json(plan_path, plan)
    write_json(out / "text" / "shared_blocks.json", {"blocks": []})
    with pytest.raises(ExtractionError, match="no-such-block"):
        run_cli(tmp_path)
    assert not (out / "metadata").exists()


def test_cli_refuses_a_run_dir_that_is_not_under_the_processed_root(tmp_path):
    out = make_run(tmp_path)
    # A scratch copy somewhere else: before this guard the CLI silently used the real one instead.
    elsewhere = tmp_path / "scratch" / DOMAIN / RUN
    elsewhere.mkdir(parents=True)
    with pytest.raises(ExtractionError) as caught:
        metadata_run.run(
            elsewhere,
            settings=SETTINGS,
            raw_root_dir=tmp_path / "raw",
            out_root=tmp_path / "processed",
        )
    assert str(elsewhere.resolve()) in str(caught.value)  # names both paths
    assert str(out.resolve()) in str(caught.value)
    assert not (out / "metadata").exists()


def test_the_cli_reports_records_close_to_a_cut_off_without_failing(tmp_path, monkeypatch, capsys):
    make_run(tmp_path)
    rules = write_rules(tmp_path, GOOD_BODY, RULES_EXTRA)
    assert main_with(tmp_path, monkeypatch, rules) == 0  # a near-cut-off record never fails the run
    # The shares are 1.0 and 0.0 (the stub has none); 0.0 is 0.1 from the en cut-off, so none count.
    assert "0 records within 0.02 of a cut-off" in capsys.readouterr().out


def test_near_cut_off_counts_both_cut_offs_and_ignores_missing_shares():
    def record(share):
        return {"language_share": share}

    tags = {
        "settings": {"language_ne_min_share": 0.6, "language_en_max_share": 0.1},
        "records": {
            "a": record(0.58),  # 0.02 below the ne cut-off: counts (inclusive)
            "b": record(0.62),  # 0.02 above: counts
            "c": record(0.11),  # near the en cut-off: counts
            "d": record(0.5),  # clear of both
            "e": record(None),  # no body share: cannot be near anything
        },
    }
    assert sorted(r["language_share"] for r in metadata_run.near_cut_off(tags)) == [
        0.11,
        0.58,
        0.62,
    ]


# ------------------------------------------------------------------------- exit codes ---------


def main_with(tmp_path, monkeypatch, rules: Path) -> int:
    monkeypatch.setenv("SARAL_PROCESSED_DIR", str(tmp_path / "processed"))
    monkeypatch.setenv("SARAL_RAW_DIR", str(tmp_path / "raw"))
    return metadata_run.main([str(tmp_path / "processed" / DOMAIN / RUN), "--rules", str(rules)])


def test_exit_0_when_every_language_is_measured(tmp_path, monkeypatch, capsys):
    make_run(tmp_path)
    rules = write_rules(tmp_path, GOOD_BODY, RULES_EXTRA)
    assert main_with(tmp_path, monkeypatch, rules) == 0
    out = capsys.readouterr().out
    assert "4 records tagged, 1 excluded" in out
    assert "decided by: 3 body, 1 title, 0 site_default" in out
    assert (tmp_path / "processed" / DOMAIN / RUN / "metadata" / "tags.json").is_file()


def test_exit_1_when_an_input_is_missing_and_nothing_is_written(tmp_path, monkeypatch, capsys):
    out = make_run(tmp_path)
    (out / "dedup" / "plan.json").unlink()
    rules = write_rules(tmp_path, GOOD_BODY, RULES_EXTRA)
    assert main_with(tmp_path, monkeypatch, rules) == 1
    assert "010a" in capsys.readouterr().err
    assert not (out / "metadata").exists()


def test_exit_1_for_a_site_without_metadata_settings(tmp_path, monkeypatch, capsys):
    make_run(tmp_path)
    rules = tmp_path / "other.toml"
    rules.write_text('[sites."other.gov.test".metadata]\nx = 1\n', encoding="utf-8")
    assert main_with(tmp_path, monkeypatch, rules) == 1
    assert "ERROR" in capsys.readouterr().err


def test_exit_2_when_a_language_is_only_the_site_default(tmp_path, monkeypatch, capsys):
    out = make_run(tmp_path)
    # Blank the stub's title: its body is too short AND it now has no title, so it is a pure guess.
    plan_path = out / "dedup" / "plan.json"
    plan = read_tags(plan_path)
    plan["records"][sha(URL_STUB)]["title_hint"] = None
    write_json(plan_path, plan)
    rules = write_rules(tmp_path, GOOD_BODY, RULES_EXTRA)
    assert main_with(tmp_path, monkeypatch, rules) == 2
    assert "WARNING" in capsys.readouterr().out
    tags = read_tags(out / "metadata" / "tags.json")  # the file is still written
    assert tags["records"][sha(URL_STUB)]["language_source"] == "site_default"
    assert tags["counts"]["language_source"]["site_default"] == 1


def test_load_fetched_at_keeps_the_latest_fetch_of_the_same_url_in_any_file_order(tmp_path):
    # The offsets differ on purpose. As STRINGS, "...01T23:00:00-05:00" sorts before "...02T01:00:00
    # +00:00", but as instants it is LATER (Jan 2, 04:00 UTC vs 01:00 UTC). A string comparison would
    # keep the wrong one; so would keeping the earliest.
    later = "2026-01-01T23:00:00-05:00"
    earlier = "2026-01-02T01:00:00+00:00"
    rows = [
        {"url": "https://x.test/a", "body_sha256": "h", "fetched_at": earlier},
        {"url": "https://x.test/a", "body_sha256": "h", "fetched_at": later},
    ]
    for order in (rows, rows[::-1]):
        write_jsonl(tmp_path / "manifest.jsonl", order)
        fetched = metadata_run.load_fetched_at(tmp_path / "manifest.jsonl")
        assert fetched == {("h", "https://x.test/a"): later}  # the original string, unchanged


def test_load_fetched_at_skips_a_row_without_a_date_but_keeps_the_dated_one(tmp_path):
    # An empty date must not error and must not hide another fetch of the same URL that has one.
    when = "2026-01-02T00:00:00+00:00"
    base = {"url": "https://x.test/a", "body_sha256": "h"}
    rows = [{**base, "fetched_at": None}, {**base, "fetched_at": when}, {**base, "fetched_at": ""}]
    write_jsonl(tmp_path / "manifest.jsonl", rows)
    assert metadata_run.load_fetched_at(tmp_path / "manifest.jsonl") == {
        ("h", "https://x.test/a"): when
    }


def test_load_fetched_at_refuses_dates_it_cannot_order(tmp_path):
    aware = "2026-01-02T00:00:00+00:00"
    for bad in ("2026-01-03T00:00:00", "not a date"):  # naive vs aware; not a timestamp
        rows = [
            {"url": "https://x.test/a", "body_sha256": "h", "fetched_at": aware},
            {"url": "https://x.test/a", "body_sha256": "h", "fetched_at": bad},
        ]
        write_jsonl(tmp_path / "manifest.jsonl", rows)
        with pytest.raises(ExtractionError, match="line 2"):
            metadata_run.load_fetched_at(tmp_path / "manifest.jsonl")
