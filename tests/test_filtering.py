"""Offline tests for processing/filtering.py, classify_run.py and measure_filter.py.

No data/ dependency and no network: pages are small HTML strings built here. The numbers in the
synthetic pages mimic what was measured on nepalpassport.gov.np (chrome ~960 DOM chars and
~24,300 payload chars on every page).
"""

from __future__ import annotations

import json

import pytest

from processing import classify_run, measure_filter
from processing.filtering import (
    KEEP_CONTEXT,
    KEEP_SERVICE,
    SKIP,
    Decision,
    Signals,
    apply_context_budget,
    classify,
    classify_all,
    content_kind,
    dom_text_length,
    has_broken_source_link,
    has_content,
    has_embedded_document,
    html_signals,
    payload_text_length,
)
from processing.site_rules import (
    DEFAULT_CONTENT_SHARE_BOUNDS,
    SiteConfigError,
    load_site_rules,
    site_rules_from_dict,
)

DOMAIN = "nepalpassport.gov.np"
BASE = f"https://{DOMAIN}"
PDF = "https://verification1.nepalpassport.gov.np/uploads/x_1234.pdf"

SITE = site_rules_from_dict(
    "example.test",
    {
        "chrome_dom_chars": 960,
        "chrome_payload_chars": 24300,
        "content_dom_margin": 200,
        "content_payload_margin": 3000,
        "rules": [
            {"label": "skip", "reason": "staff_paperwork", "title_regex": "ka\\.sa\\.mu"},
            {"label": "keep_context", "reason": "department_background",
             "title_regex": "सङ्गठनात्मक चित्रपट"},
            {"label": "skip", "reason": "skip_section", "path_regex": "^/news"},
            {"label": "skip", "reason": "skip_section", "path_regex": "^/notices",
             "except_title_regex": "fee|शुल्क"},
        ],
    },
)


# ------------------------------------------------------------------ HTML builders -----------


def page(dom_chars: int = 960, payload_chars: int = 24300, body_extra: str = "",
         head_extra: str = "") -> str:
    """A page whose visible text is `dom_chars` long and whose flight payload is `payload_chars`.
    The text sits inside a <p>; the script/style contents must NOT be counted as visible."""
    text = "क" * dom_chars
    chunk = json.dumps("x" * payload_chars, ensure_ascii=False)  # a JS string literal
    return (
        f"<html><head>{head_extra}<style>.a{{color:red}}</style></head><body>"
        f"<p>{text}</p>{body_extra}"
        f"<script>self.__next_f.push([1,{chunk}])</script>"
        "</body></html>"
    )


def iframe(src: str = PDF) -> str:
    return f'<iframe src="{src}" width="100%"></iframe>'


def row(url: str, title: str | None = None, status: int = 200,
        content_type: str = "text/html; charset=utf-8", soft_200: bool = False) -> dict:
    return {"url": url, "title_hint": title, "status": status,
            "content_type": content_type, "soft_200": soft_200}


def decide(url, html, title=None, site=SITE, **kw):
    return classify(row(url, title, **kw), html_signals(html), site)


# ------------------------------------------------------------------- signals ----------------


def test_dom_text_ignores_script_and_style_and_collapses_whitespace():
    html = ("<body><p>नेपाल   सरकार</p>\n\n<p>\tabc</p><script>var long = 'zzzzzzzz';</script>"
            "<style>.x{}</style><noscript>enable js</noscript></body>")
    assert dom_text_length(html) == len("नेपाल सरकार abc")


def test_payload_text_counts_decoded_chunks():
    assert payload_text_length(page(payload_chars=5000)) == 5000
    assert payload_text_length("<html><body>no flight data</body></html>") == 0


def test_embedded_document_only_counts_document_files():
    assert has_embedded_document(iframe(PDF))
    assert not has_embedded_document('<a href="/uploads/form.docx">Form</a>')  # anchors do not count
    assert not has_embedded_document(iframe("https://www.youtube.com/embed/abc"))
    assert not has_embedded_document("<p>nothing</p>")


def test_broken_source_link_detects_the_npundefined_bug():
    bug = '<meta property="og:image" content="https://verification1.nepalpassport.gov.npundefined/"/>'
    assert has_broken_source_link(bug)
    assert not has_broken_source_link('<meta content="https://x.gov.np/ok.png"/>')


def test_content_kind():
    assert content_kind("text/html; charset=utf-8") == "html"
    assert content_kind("application/pdf") == "document"
    assert content_kind("application/msword") == "document"
    assert content_kind("application/zip") == "other"


# ---------------------------------------------------------- the central regressions ---------

# (path, title the site's own menu gives it). Titles matter: per-site title rules run BEFORE the
# document check, so a rule that accidentally matched a legal title would swallow the Act.
LEGAL_PAGES = [
    ("CitizenCharter", "नागरिक बडापत्र"),
    ("Digital-Citizen-Charter", "डिजिटल नागरिक बडापत्र"),
    ("PassportAct2076", "राहदानी ऐन, २०७६"),
    ("PassportRegulations20771", "राहदानी नियमावली, २०७७"),
    ("PassportProcedure2078", "राहदानी कार्यविधि, २०७८"),
    ("passport-regulations-2081", "राहदानी नियमावली, २०८१"),
    ("passport-directives-2071-ne", "राहदानी निर्देशिका (पहिलो संशोधन), २०७१"),
]


@pytest.mark.parametrize("name,title", LEGAL_PAGES)
@pytest.mark.parametrize("with_title", [False, True])
def test_legal_page_shell_with_document_is_kept_despite_having_no_text(name, title, with_title):
    # Chrome only (below any text threshold) + an <iframe> PDF. Judged on text, this is empty.
    # Run against the REAL site_rules.toml so no section rule can swallow it either.
    real = load_site_rules(DOMAIN)
    html = page(dom_chars=970, payload_chars=25900, body_extra=iframe())
    assert not has_content(html_signals(html), real)  # proves the text test alone would skip it
    d = decide(f"{BASE}/pages/{name}", html, title=title if with_title else None, site=real)
    assert (d.label, d.reason) == (KEEP_SERVICE, "shell_with_document")


def test_digital_citizen_charter_with_some_text_and_a_document_is_still_shell_with_document():
    # Measured: this page has +330 DOM chars over chrome, i.e. it passes the content test, yet
    # the brief wants it recorded as shell_with_document.
    d = decide(f"{BASE}/pages/Digital-Citizen-Charter", page(1290, 27900, iframe()))
    assert (d.label, d.reason) == (KEEP_SERVICE, "shell_with_document")


def test_payload_text_is_counted_so_contacts_page_is_kept_but_empty_list_page_is_not():
    # /concurrent-locations: 917 DOM chars (all chrome) + 66,776 payload chars (phone numbers).
    contacts = decide(f"{BASE}/concurrent-locations", page(917, 66776))
    # /pages/district_list: chrome only in both places.
    empty = decide(f"{BASE}/pages/district_list", page(936, 24247))
    assert (contacts.label, contacts.reason) == (KEEP_SERVICE, "has_content")
    assert (empty.label, empty.reason) == (SKIP, "empty_shell")
    # Same DOM length on both sides: the ONLY difference is the payload.
    assert dom_text_length(page(917, 66776)) < SITE.chrome_dom_chars + SITE.content_dom_margin


def test_chrome_alone_is_not_content_even_though_it_is_not_empty():
    d = decide(f"{BASE}/pages/en-passport-regulations-2081", page(936, 24307))
    assert (d.label, d.reason) == (SKIP, "empty_shell")


def test_empty_page_with_undefined_link_is_broken_source_link_not_empty_shell():
    bug = '<meta property="og:image" content="https://verification1.nepalpassport.gov.npundefined/"/>'
    broken = decide(f"{BASE}/pages/np-public-holidays-2082", page(1001, 26502, head_extra=bug))
    plain = decide(f"{BASE}/pages/np-other", page(1001, 26502))
    assert (broken.label, broken.reason) == (SKIP, "broken_source_link")
    assert plain.reason == "empty_shell"


def test_content_page_with_the_undefined_og_image_bug_is_still_kept():
    # 14 Nepali pages carry the bug in og:image while having real content.
    bug = '<meta property="og:image" content="https://x.gov.npundefined/"/>'
    d = decide(f"{BASE}/pages/Official-Service", page(4278, 31571, head_extra=bug))
    assert (d.label, d.reason) == (KEEP_SERVICE, "has_content")


# ------------------------------------------------------------------ other decisions ---------


def test_http_error_and_soft_200_are_skipped_with_reasons():
    assert decide(f"{BASE}/x", "", status=404).reason == "http_error"
    d = classify(row(f"{BASE}/a.pdf", content_type="text/html", soft_200=True),
                 Signals(kind="html"), SITE)
    assert (d.label, d.reason) == (SKIP, "soft_200")


def test_documents():
    sig = Signals(kind="document", body_bytes=1000)
    pdf = "application/pdf"
    assert classify(row(PDF, "राहदानी ऐन", content_type=pdf), sig, SITE).reason == "official_document"
    staff = classify(row(PDF, "Annual ka.sa.mu Gazetted Second Class", content_type=pdf), sig, SITE)
    assert (staff.label, staff.reason) == (SKIP, "staff_paperwork")
    org = classify(row(PDF, "सङ्गठनात्मक चित्रपट", content_type=pdf), sig, SITE)
    assert (org.label, org.reason) == (KEEP_CONTEXT, "department_background")


def test_unknown_content_type_is_skipped_not_dropped():
    d = classify(row(f"{BASE}/a.zip", content_type="application/zip"), Signals(kind="other"), SITE)
    assert (d.label, d.reason) == (SKIP, "unsupported_content_type")


def test_section_rule_skips_news_but_title_carve_out_keeps_fee_notice():
    news = decide(f"{BASE}/news/2082-01", page(2000, 24300), title="Office closed on Friday")
    assert (news.label, news.reason) == (SKIP, "skip_section")
    # /notices is skipped as news EXCEPT titles that define a fee; those reach the content test.
    fee = decide(f"{BASE}/notices/7", page(2000, 24300), title="New visa fee schedule")
    other = decide(f"{BASE}/notices/8", page(2000, 24300), title="Staff transfer")
    assert (fee.label, fee.reason) == (KEEP_SERVICE, "has_content")
    assert other.reason == "skip_section"


def test_real_site_rules_file_loads_and_routes_known_paths():
    real = load_site_rules(DOMAIN)
    assert real.context_allowance == 0.10
    empty = page(936, 24250)
    for path, reason in [("/gallery", "skip_section"), ("/downloads", "listing_page"),
                         ("/pages/page-5", "skip_section"), ("/blogs/PrivacyPolicy", "skip_section"),
                         ("/", "homepage_navigation")]:
        assert decide(f"{BASE}{path}", empty, site=real).reason == reason, path
    assert decide(f"{BASE}/process/-44", empty, site=real).reason == "service_section"
    with pytest.raises(SiteConfigError, match="unconfigured.example"):
        load_site_rules("unconfigured.example")


# ------------------------------------------------------------------ context budget ----------


def _decision(url, label, kind="html", dom=960, payload=24300, body=0):
    return Decision(url, label, "r", Signals(kind=kind, dom_text_chars=dom,
                                             payload_text_chars=payload, body_bytes=body))


def test_context_budget_demotes_lowest_value_first():
    # 20 service -> max context = floor(20 * 0.1 / 0.9) = 2. Five context items compete.
    decisions = [_decision(f"s{i}", KEEP_SERVICE) for i in range(20)]
    decisions += [
        _decision("ctx_pdf_small", KEEP_CONTEXT, kind="document", body=10),
        _decision("ctx_page_big", KEEP_CONTEXT, dom=5000),
        _decision("ctx_page_mid", KEEP_CONTEXT, dom=2000),
        _decision("ctx_page_small", KEEP_CONTEXT, dom=1100),
        _decision("ctx_pdf_big", KEEP_CONTEXT, kind="document", body=99999),
    ]
    out = {d.url: d for d in apply_context_budget(decisions, SITE)}
    kept = {u for u, d in out.items() if d.label == KEEP_CONTEXT}
    assert kept == {"ctx_pdf_small", "ctx_pdf_big"}  # documents outrank pages
    for url in ("ctx_page_big", "ctx_page_mid", "ctx_page_small"):
        assert (out[url].label, out[url].reason) == (SKIP, "context_budget_exceeded")


@pytest.mark.parametrize("service,context", [(0, 3), (8, 1), (9, 1), (9, 5), (89, 20), (112, 7)])
def test_context_never_exceeds_ten_percent_of_kept(service, context):
    decisions = [_decision(f"s{i}", KEEP_SERVICE) for i in range(service)]
    decisions += [_decision(f"c{i}", KEEP_CONTEXT, dom=1000 + i) for i in range(context)]
    out = apply_context_budget(decisions, SITE)
    assert len(out) == len(decisions)
    c = sum(d.label == KEEP_CONTEXT for d in out)
    kept = c + sum(d.label == KEEP_SERVICE for d in out)
    assert c <= 0.10 * kept + 1e-9


def test_budget_is_untouched_when_within_allowance():
    decisions = [_decision(f"s{i}", KEEP_SERVICE) for i in range(9)] + [_decision("c", KEEP_CONTEXT)]
    assert apply_context_budget(decisions, SITE) == decisions  # 1 of 10 is exactly 10%


def test_classify_all_keeps_length_and_order():
    items = [(row(f"{BASE}/p{i}"), html_signals(page(2000))) for i in range(4)]
    out = classify_all(items, SITE)
    assert [d.url for d in out] == [f"{BASE}/p{i}" for i in range(4)]
    assert out[0].to_record()["final_url"] == f"{BASE}/p0"  # falls back to url


# --------------------------------------------------------------------- the CLI --------------


def test_classify_run_reconciles_and_is_idempotent(tmp_path):
    run_dir = tmp_path / "raw" / "example.test" / "2026-01-01T000000Z"
    run_dir.mkdir(parents=True)
    rules = tmp_path / "rules.toml"
    rules.write_text(
        '[sites."example.test"]\nchrome_dom_chars = 960\nchrome_payload_chars = 24300\n'
        "content_dom_margin = 200\ncontent_payload_margin = 3000\n",
        encoding="utf-8",
    )
    files = {"a.html": page(3000, 24300), "b.html": page(960, 24300, iframe()),
             "c.html": page(960, 24300), "d.pdf": "%PDF-fake"}
    for name, content in files.items():
        (run_dir / name).write_text(content, encoding="utf-8")
    rows = [
        {**row("https://example.test/a", "ए"), "stored_file": "a.html"},
        {**row("https://example.test/b"), "stored_file": "b.html"},
        {**row("https://example.test/c"), "stored_file": "c.html"},
        {**row("https://example.test/d.pdf", content_type="application/pdf"), "stored_file": "d.pdf"},
        {**row("https://example.test/gone", status=404), "stored_file": "c.html"},
    ]
    (run_dir / "manifest.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")

    out = tmp_path / "processed"
    path = classify_run.run(run_dir, rules, out_root=out, raw_root_dir=tmp_path / "raw")
    first = path.read_bytes()
    records = [json.loads(line) for line in first.decode("utf-8").splitlines()]
    assert len(records) == len(rows)
    assert [(r["label"], r["reason"]) for r in records] == [
        (KEEP_SERVICE, "has_content"), (KEEP_SERVICE, "shell_with_document"),
        (SKIP, "empty_shell"), (KEEP_SERVICE, "official_document"), (SKIP, "http_error"),
    ]
    assert path == out / "example.test" / "2026-01-01T000000Z" / "classification.jsonl"
    classify_run.run(run_dir, rules, out_root=out, raw_root_dir=tmp_path / "raw")  # second run: identical bytes
    assert path.read_bytes() == first


# ------------------------------------------------------------------ measure_filter ----------


def test_measure_filter_matches_on_final_url_and_computes_precision_recall():
    pred = [
        # Crawled as /ne/pages/A, redirected to /pages/A: the label is keyed on the landing URL.
        {"url": f"{BASE}/ne/pages/A", "final_url": f"{BASE}/pages/A",
         "label": KEEP_SERVICE, "reason": "r"},
        {"url": f"{BASE}/pages/B", "label": KEEP_SERVICE, "reason": "r"},
        {"url": f"{BASE}/pages/C", "label": SKIP, "reason": "r"},
        {"url": f"{BASE}/pages/D", "label": SKIP, "reason": "r"},
    ]
    gold = [
        {"url": f"{BASE}/pages/A", "label": KEEP_SERVICE},
        {"url": f"{BASE}/pages/B", "label": KEEP_CONTEXT},
        {"url": f"{BASE}/pages/C", "label": SKIP},
        {"url": f"{BASE}/pages/D", "label": KEEP_SERVICE},
    ]
    matrix, disagreements, only_pred, only_gold = measure_filter.compare(pred, gold)
    assert not only_pred and not only_gold  # matched by final_url, no URL rewriting
    assert len(disagreements) == 2
    assert measure_filter.precision_recall(matrix, KEEP_SERVICE) == (0.5, 0.5)
    assert measure_filter.precision_recall(matrix, SKIP) == (0.5, 1.0)
    assert "disagreements" in measure_filter.report(matrix, disagreements, only_pred, only_gold)


# ------------------------------------------------- review follow-ups (step 006 must-fixes) ---


def test_anchor_linked_document_in_the_chrome_does_not_count_as_shell_with_document():
    # A footer "<a href=x.pdf>" on every page must not turn empty pages into kept pages.
    html = page(936, 24250, body_extra='<a href="/uploads/footer-brochure.pdf">Brochure</a>')
    assert not has_embedded_document(html)
    d = decide(f"{BASE}/pages/empty", html)
    assert (d.label, d.reason) == (SKIP, "empty_shell")


@pytest.mark.parametrize(
    "dom,payload,expected",
    [
        (960 + 199, 24300, SKIP),  # one char under the DOM margin
        (960 + 200, 24300, KEEP_SERVICE),
        (960, 24300 + 2999, SKIP),  # one char under the payload margin
        (960, 24300 + 3000, KEEP_SERVICE),
    ],
)
def test_content_margin_boundaries(dom, payload, expected):
    d = decide(f"{BASE}/pages/edge", page(dom, payload))
    assert d.label == expected


def test_broken_link_plus_embedded_document_is_kept_as_shell_with_document():
    bug = '<meta property="og:image" content="https://x.gov.npundefined/"/>'
    d = decide(f"{BASE}/pages/Act", page(960, 24300, iframe(), head_extra=bug))
    assert (d.label, d.reason) == (KEEP_SERVICE, "shell_with_document")


def test_final_url_survives_context_budget_demotion():
    ctx = Decision("u", KEEP_CONTEXT, "department_background", Signals(kind="html"), "https://final/x")
    out = apply_context_budget([ctx], SITE)  # 0 service items -> max context 0 -> demoted
    assert (out[0].label, out[0].reason) == (SKIP, "context_budget_exceeded")
    assert out[0].final_url == "https://final/x"
    assert out[0].to_record()["final_url"] == "https://final/x"


def test_missing_stored_file_gets_its_own_reason(tmp_path):
    run_dir = tmp_path / "example.test" / "run"
    run_dir.mkdir(parents=True)
    r = {**row("https://example.test/a"), "stored_file": "absent.html"}
    sig = classify_run.signals_for(r, run_dir)
    assert sig.file_missing
    assert classify(r, sig, SITE).reason == "missing_file"


def _rules_dict(**over):
    base = {"chrome_dom_chars": 1, "chrome_payload_chars": 1,
            "content_dom_margin": 1, "content_payload_margin": 1}
    base.update(over)
    return base


def test_site_config_errors_name_the_site_and_the_missing_key():
    for key in ("chrome_dom_chars", "chrome_payload_chars", "content_dom_margin",
                "content_payload_margin"):
        data = _rules_dict()
        del data[key]
        with pytest.raises(SiteConfigError, match=f"new.example.*{key}"):
            site_rules_from_dict("new.example", data)


@pytest.mark.parametrize("bad", [1.0, 1.5, -0.1])
def test_context_allowance_must_be_in_zero_to_one(bad):
    with pytest.raises(SiteConfigError, match="context_allowance"):
        site_rules_from_dict("new.example", _rules_dict(context_allowance=bad))
    assert site_rules_from_dict("new.example", _rules_dict(context_allowance=0.0)).context_allowance == 0.0


def _calibration_run(tmp_path, dom, payload, n=12):
    """A run of n pages whose smallest page has exactly (dom, payload) chars."""
    run_dir = tmp_path / "raw" / "example.test" / "run"
    run_dir.mkdir(parents=True)
    rules = tmp_path / "rules.toml"
    rules.write_text(
        '[sites."example.test"]\nchrome_dom_chars = 960\nchrome_payload_chars = 24300\n'
        "content_dom_margin = 200\ncontent_payload_margin = 3000\n",
        encoding="utf-8",
    )
    rows = []
    for i in range(n):
        # one half content pages, one half chrome-only, so the share check stays plausible
        (run_dir / f"{i}.html").write_text(
            page(dom + (2000 if i % 2 else 0), payload), encoding="utf-8")
        rows.append({**row(f"https://example.test/{i}"), "stored_file": f"{i}.html"})
    (run_dir / "manifest.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return run_dir, rules


def test_calibration_passes_on_the_known_good_numbers(tmp_path):
    run_dir, rules = _calibration_run(tmp_path, 917, 24211)  # real minima from the live run
    classify_run.run(run_dir, rules, out_root=tmp_path / "out", raw_root_dir=tmp_path / "raw")


@pytest.mark.parametrize("dom,payload", [(2000, 24300), (400, 24300), (960, 60000), (960, 10000)])
def test_calibration_fails_in_both_directions(tmp_path, dom, payload):
    # chrome larger than configured (2000 / 60000) or smaller (400 / 10000)
    run_dir, rules = _calibration_run(tmp_path, dom, payload)
    with pytest.raises(classify_run.CalibrationError, match="CALIBRATION"):
        classify_run.run(run_dir, rules, out_root=tmp_path / "out", raw_root_dir=tmp_path / "raw")


def test_calibration_fails_when_every_page_looks_like_content(tmp_path):
    run_dir, rules = _calibration_run(tmp_path, 960, 24300)
    # every page just over the content margin: the minimum is still within the chrome
    # tolerance (1160 vs 960 = 21%), so only the share check can catch this
    for i in range(12):
        (run_dir / f"{i}.html").write_text(page(1160, 24300), encoding="utf-8")
    with pytest.raises(classify_run.CalibrationError, match="has_content"):
        classify_run.run(run_dir, rules, out_root=tmp_path / "out", raw_root_dir=tmp_path / "raw")


# ------------------------------------------------------- calibration of the chrome baselines


class _Sig:
    """The two fields calibration_problems reads off an HTML page's signals."""

    kind = "html"
    file_missing = False
    has_embedded_document = False

    def __init__(self, dom=600, payload=0):
        self.dom_text_chars = dom
        self.payload_text_chars = payload


class _Site:
    def __init__(self, dom, payload, bounds=DEFAULT_CONTENT_SHARE_BOUNDS):
        self.chrome_dom_chars = dom
        self.chrome_payload_chars = payload
        self.content_share_bounds = bounds


def test_a_site_with_no_payload_at_all_calibrates_clean(capsys):
    """15 of 17 Phase 1 sites, and the reason this guard used to be impossible to satisfy.

    payload_text_length() measures one JS framework's flight chunks. A site not built on it has
    no payload on any page, so the observed minimum and the configured baseline are both a true
    0 -- which used to raise ZeroDivisionError, while any other configured value was 100% off a
    0 observation and failed the tolerance. Neither 0 nor anything else could be configured.
    """
    assert classify_run.calibration_problems([(None, _Sig(payload=0))], [], _Site(600, 0)) == []
    capsys.readouterr()


def test_a_configured_zero_against_a_real_payload_names_the_number_to_set(capsys):
    problems = classify_run.calibration_problems(
        [(None, _Sig(payload=5000))], [], _Site(600, 0)
    )
    assert len(problems) == 1
    # The number to set, not a ratio: there is no ratio against a configured 0.
    assert "chrome_payload_chars is 0" in problems[0]
    assert "5000" in problems[0]
    capsys.readouterr()


def test_an_exact_match_is_clean_for_both_baselines(capsys):
    assert classify_run.calibration_problems([(None, _Sig(900, 24000))], [], _Site(900, 24000)) == []
    capsys.readouterr()


def test_the_live_nepalpassport_numbers_still_pass(capsys):
    # Its real config is 960/24300 and its emptiest page measures 917/24211: 4.7% and 0.4%,
    # both inside the 25% tolerance. A change to this guard must not break the one configured site.
    assert classify_run.calibration_problems([(None, _Sig(917, 24211))], [], _Site(960, 24300)) == []
    capsys.readouterr()


def test_a_baseline_that_is_too_far_off_is_still_reported(capsys):
    problems = classify_run.calibration_problems([(None, _Sig(100, 24211))], [], _Site(960, 24300))
    assert len(problems) == 1
    assert "deviates" in problems[0] and "fix chrome_dom_chars" in problems[0]
    capsys.readouterr()


def test_measure_filter_does_not_rewrite_locale_prefixes():
    # If someone reintroduces /ne/ stripping, these two would wrongly match.
    pred = [{"url": f"{BASE}/ne/pages/A", "label": SKIP, "reason": "r"}]
    gold = [{"url": f"{BASE}/pages/A", "label": SKIP}]
    matrix, _, only_pred, only_gold = measure_filter.compare(pred, gold)
    assert not matrix and only_pred == [f"{BASE}/ne/pages/A"] and only_gold == [f"{BASE}/pages/A"]


def test_measure_filter_report_states_the_contamination_caveat():
    text = measure_filter.report({}, [], [], [])
    assert "consistency check" in text and "held-out" in text
    assert "held-out" in measure_filter.__doc__


# ------------------------------------------------- the content-share band is a per-site number


def test_the_default_band_is_unchanged():
    # Every site that does not say otherwise keeps the band the guard was written with.
    assert site_rules_from_dict("new.example", _rules_dict()).content_share_bounds == (0.05, 0.95)


def test_a_site_may_declare_its_own_band(tmp_path):
    """customs.gov.np and mowcsc.gov.np measure 98.7% and 96.0% has_content, and that is the
    SITE, not the config: their DOM lengths are unimodal (customs p0=4517, p50=4974, p90=5139)
    because the CMS wraps ~4,500 chars of chrome around ~450 of content on every page. No
    threshold separates "chrome only" from "has content" there, so the band is per-site.
    """
    run_dir, rules = _calibration_run(tmp_path, 960, 24300)
    rules.write_text(
        rules.read_text(encoding="utf-8") + "content_share_bounds = [0.05, 1.0]\n",
        encoding="utf-8",
    )
    for i in range(12):
        (run_dir / f"{i}.html").write_text(page(1160, 24300), encoding="utf-8")
    # The same corpus that raises on the default band now passes.
    classify_run.run(run_dir, rules, out_root=tmp_path / "out", raw_root_dir=tmp_path / "raw")


def test_the_lower_bound_still_fires_for_a_site_that_raised_the_upper_one(capsys):
    """Raising the ceiling must not disarm the floor: if a change ever made NOTHING look like
    content, that is still a broken config and must still stop the site.
    """
    records = [{"reason": "empty_shell"} for _ in range(20)]
    problems = classify_run.calibration_problems(
        [(None, _Sig(900, 24000))], records, _Site(900, 24000, bounds=(0.05, 1.0))
    )
    assert len(problems) == 1 and "has_content" in problems[0]
    capsys.readouterr()


def test_a_full_house_is_clean_only_when_the_site_asked_for_it(capsys):
    records = [{"reason": "has_content"} for _ in range(20)]
    assert classify_run.calibration_problems(
        [(None, _Sig(900, 24000))], records, _Site(900, 24000, bounds=(0.05, 1.0))
    ) == []
    # ... and still fails on the default band.
    assert classify_run.calibration_problems(
        [(None, _Sig(900, 24000))], records, _Site(900, 24000)
    ) != []
    capsys.readouterr()


@pytest.mark.parametrize(
    "bad", [[0.5], [0.5, 0.4], [-0.1, 0.9], [0.1, 1.5], [0.1, 0.2, 0.3], ["a", "b"]]
)
def test_a_nonsense_band_is_refused(bad):
    with pytest.raises(SiteConfigError, match="content_share_bounds"):
        site_rules_from_dict("new.example", _rules_dict(content_share_bounds=bad))


def test_the_four_live_thin_content_sites_declare_the_band():
    # These are the sites the override was measured for; a silent revert would be a regression.
    for domain in ("customs.gov.np", "mowcsc.gov.np", "dofe.gov.np", "immigration.gov.np"):
        assert load_site_rules(domain).content_share_bounds == (0.05, 1.0), domain
    # And a site outside that CMS family must NOT have been swept up in it.
    assert load_site_rules("moha.gov.np").content_share_bounds == (0.05, 0.95)
