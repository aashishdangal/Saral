"""Tests for scripts/update_crawl_coverage.py.

This script writes the COMMITTED answer to "what have we actually crawled?", so the thing worth
pinning is which run it believes when a domain has several -- a wrong choice there puts a worse
crawl into the record and quietly overstates or understates coverage. Nothing here touches the
network or the real data/raw: every test builds its own run directories.
"""

import importlib.util
import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent

# scripts/ is a folder of entry points, not an importable package, so load by path.
_spec = importlib.util.spec_from_file_location(
    "update_crawl_coverage", REPO / "scripts" / "update_crawl_coverage.py"
)
ucc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ucc)


def write_run(raw: Path, domain: str, run: str, urls, coverage=None):
    """One run directory with a manifest of `urls` and an optional coverage.json."""
    run_dir = raw / domain / run
    run_dir.mkdir(parents=True)
    lines = [json.dumps({"url": u, "content_type": "text/html"}) for u in urls]
    (run_dir / "manifest.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    report = {"domain": domain, "pages_fetched": len(urls), "stopped_because": "nothing_left_to_fetch"}
    report.update(coverage or {})
    (run_dir / "coverage.json").write_text(json.dumps(report), encoding="utf-8")
    return run_dir


@pytest.fixture
def raw(tmp_path, monkeypatch):
    base = tmp_path / "raw"
    base.mkdir()
    monkeypatch.setattr(ucc, "RAW", base)
    return base


# --------------------------------------------------------------------------- which run wins


def test_the_run_with_more_distinct_urls_wins(raw):
    write_run(raw, "a.gov.np", "2026-10-16T010000Z", ["https://a.gov.np/1"])
    write_run(raw, "a.gov.np", "2026-10-16T020000Z", ["https://a.gov.np/1", "https://a.gov.np/2"])
    assert ucc.facts("a.gov.np")["rows"] == 2


def test_a_duplicate_inflated_run_does_not_beat_a_clean_one(raw):
    """The regression that matters.

    Before canonical_host() existed, nepalpolice.gov.np was crawled under both nepalpolice.gov.np
    and www.nepalpolice.gov.np, so its manifest holds roughly twice as many ROWS as it has distinct
    pages. Judging runs by row count would enshrine that run over a later, clean, strictly better
    one -- in the file that is supposed to say what we really have.
    """
    write_run(raw, "p.gov.np", "2026-10-16T010000Z", [
        "https://p.gov.np/1", "https://www.p.gov.np/1",
        "https://p.gov.np/2", "https://www.p.gov.np/2",
        "https://p.gov.np/3", "https://www.p.gov.np/3",
    ])  # 6 rows, 3 distinct pages under two hostnames
    write_run(raw, "p.gov.np", "2026-10-16T020000Z", [
        "https://p.gov.np/1", "https://p.gov.np/2",
        "https://p.gov.np/3", "https://p.gov.np/4",
    ])  # 4 rows, 4 distinct - fewer rows, better coverage
    chosen = ucc.facts("p.gov.np")
    assert chosen["rows"] == 4, "the clean run must win despite having fewer manifest rows"
    assert chosen["run"] == "2026-10-16T020000Z"


def test_a_tie_goes_to_the_most_recent_attempt(raw):
    write_run(raw, "a.gov.np", "2026-10-16T010000Z", [])
    write_run(raw, "a.gov.np", "2026-10-16T020000Z", [])
    assert ucc.facts("a.gov.np")["run"] == "2026-10-16T020000Z"


def test_repeats_of_one_url_count_once(raw):
    write_run(raw, "a.gov.np", "2026-10-16T010000Z", ["https://a.gov.np/x"] * 50)
    write_run(raw, "a.gov.np", "2026-10-16T020000Z", ["https://a.gov.np/x", "https://a.gov.np/y"])
    assert ucc.facts("a.gov.np")["rows"] == 2


def test_a_domain_with_no_runs_is_not_started(raw):
    assert ucc.facts("missing.gov.np")["state"] == "not started"


# --------------------------------------------------------------------------- distinct_pages


def test_a_row_without_a_url_is_not_counted():
    assert ucc.distinct_pages([{"content_type": "text/html"}, {"url": "https://a.gov.np/1"}]) == 1


def test_the_www_host_collapses_into_the_bare_host():
    # The whole point. Counting distinct URLs would say 2 here, and that is exactly how a
    # duplicate-inflated run beat a clean one: same page, two hostnames, one page.
    rows = [{"url": "https://a.gov.np/1"}, {"url": "https://www.a.gov.np/1"}]
    assert ucc.distinct_pages(rows) == 1


def test_different_paths_are_different_pages():
    rows = [{"url": "https://a.gov.np/1"}, {"url": "https://a.gov.np/2"}]
    assert ucc.distinct_pages(rows) == 2


def test_the_query_string_distinguishes_pages():
    # ssf.gov.np's listings are paginated purely by query string, so dropping it would undercount.
    rows = [{"url": "https://a.gov.np/list?page=2"}, {"url": "https://a.gov.np/list?page=3"}]
    assert ucc.distinct_pages(rows) == 2


def test_another_subdomain_is_still_its_own_page():
    # Only www. collapses; cid.nepalpolice.gov.np is a separate system.
    rows = [{"url": "https://a.gov.np/1"}, {"url": "https://cid.a.gov.np/1"}]
    assert ucc.distinct_pages(rows) == 2


def test_the_scheme_does_not_split_a_page():
    # upgrade_scheme() rewrites http to https mid-crawl, so both can appear for one page.
    rows = [{"url": "http://a.gov.np/1"}, {"url": "https://a.gov.np/1"}]
    assert ucc.distinct_pages(rows) == 1


def test_an_empty_manifest_has_no_pages():
    assert ucc.distinct_pages([]) == 0


# --------------------------------------------------------------------------- damaged input


def test_a_torn_manifest_line_is_counted_not_fatal(raw):
    # A real crawl wrote NUL bytes mid-manifest (donidcr, 2026-10-13) and crashed this script.
    run = raw / "a.gov.np" / "2026-10-16T010000Z"
    run.mkdir(parents=True)
    (run / "manifest.jsonl").write_bytes(
        json.dumps({"url": "https://a.gov.np/1"}).encode() + b"\n"
        + b"\x00\x00 not json \xff\xfe\n"
        + json.dumps({"url": "https://a.gov.np/2"}).encode() + b"\n"
    )
    rows, unreadable = ucc.read_manifest(run / "manifest.jsonl")
    assert len(rows) == 2
    assert unreadable == 1


def test_a_missing_manifest_is_empty_rather_than_an_error(raw):
    assert ucc.read_manifest(raw / "nope" / "manifest.jsonl") == ([], 0)


# --------------------------------------------------------------------------- the target set


def test_the_phase_1_list_matches_the_configured_sites():
    # The list in this script is hand-maintained, so it drifts from crawler/sites.toml silently.
    from crawler.site_config import known_domains

    assert {domain for domain, _service in ucc.PHASE_1} == set(known_domains())


def test_nepal_gov_np_is_no_longer_a_target():
    # Removed from the set on 2026-10-16 (developer's decision): uncrawlable without a browser, and
    # its own og:description describes content our keep/skip rule skips.
    assert "nepal.gov.np" not in {domain for domain, _service in ucc.PHASE_1}


# --------------------------------------------------------------------------- stale snapshots


def iso(seconds_ago):
    import datetime
    t = datetime.datetime.now(datetime.UTC) - datetime.timedelta(seconds=seconds_ago)
    return t.isoformat()


def test_a_fresh_running_snapshot_is_still_crawling_now(raw):
    write_run(raw, "a.gov.np", "2026-10-16T010000Z", ["https://a.gov.np/1"],
              coverage={"stopped_because": "running", "in_progress": True,
                        "written_at": iso(5)})
    assert "crawling now" in ucc.facts("a.gov.np")["state"]


def test_a_stale_running_snapshot_is_reported_as_stopped(raw):
    """The regression this pins.

    When the 2026-10-16T131102Z run was stopped by hand, five sites still said "crawling now",
    and that string was about to be committed to docs/crawl-coverage.md. A snapshot only says a
    crawl was running when it was written.
    """
    write_run(raw, "a.gov.np", "2026-10-16T010000Z", ["https://a.gov.np/1"],
              coverage={"stopped_because": "running", "in_progress": True,
                        "written_at": iso(3600)})
    state = ucc.facts("a.gov.np")["state"]
    assert "crawling now" not in state
    assert "stopped" in state and "process gone" in state
    assert "60 min old" in state


def test_a_snapshot_with_no_timestamp_is_not_guessed_about(raw):
    # Unknown is not dead: without written_at we cannot age it, so the claim is left alone.
    write_run(raw, "a.gov.np", "2026-10-16T010000Z", ["https://a.gov.np/1"],
              coverage={"stopped_because": "running", "in_progress": True, "written_at": None})
    assert "crawling now" in ucc.facts("a.gov.np")["state"]


def test_a_finished_run_is_untouched_by_the_staleness_check(raw):
    # Only "running" is aged; a real verdict from hours ago stays exactly what it said.
    write_run(raw, "a.gov.np", "2026-10-16T010000Z", ["https://a.gov.np/1"],
              coverage={"stopped_because": "budget_exhausted", "written_at": iso(9999)})
    assert "budget exhausted" in ucc.facts("a.gov.np")["state"]


@pytest.mark.parametrize("age,expected_stale", [(10, False), (239, False), (600, True)])
def test_the_staleness_threshold(raw, age, expected_stale):
    write_run(raw, "a.gov.np", "2026-10-16T010000Z", ["https://a.gov.np/1"],
              coverage={"stopped_because": "running", "in_progress": True,
                        "written_at": iso(age)})
    state = ucc.facts("a.gov.np")["state"]
    assert ("process gone" in state) is expected_stale


def test_a_naive_timestamp_is_treated_as_utc_not_crashed_on():
    # Older reports wrote written_at without a timezone.
    assert ucc.snapshot_age_seconds({"written_at": "2020-01-01T00:00:00"}) > 0


def test_an_unparseable_timestamp_is_unknown_rather_than_zero():
    assert ucc.snapshot_age_seconds({"written_at": "not a date"}) is None
    assert ucc.snapshot_age_seconds({}) is None


# --------------------------------------------------------------------------- pick_best_run


def test_more_coverage_wins_outright():
    import pathlib
    a, b = pathlib.Path("a"), pathlib.Path("b")
    # b has 300 more real pages; a few duplicates do not outweigh that.
    assert ucc.pick_best_run([(a, 1129, 0), (b, 1433, 51)]) == b


def test_a_one_page_lead_does_not_beat_a_clean_run():
    """The regression this pins.

    opmcm.gov.np's pre-fix run has 1,253 distinct pages and 677 duplicate rows, because it was
    crawled under two hostnames. The clean re-crawl has 1,252 and none. Judging on pages alone gave
    the record to the dirty run by a single page, and step 012 reads the run this file names.
    """
    import pathlib
    dirty, clean = pathlib.Path("dirty"), pathlib.Path("clean")
    assert ucc.pick_best_run([(dirty, 1253, 677), (clean, 1252, 0)]) == clean


def test_an_exact_tie_goes_to_the_later_run():
    import pathlib
    first, second = pathlib.Path("first"), pathlib.Path("second")
    assert ucc.pick_best_run([(first, 500, 0), (second, 500, 0)]) == second


def test_empty_runs_tie_to_the_most_recent_attempt():
    # A site that never answered has several 0-page runs; the newest is the one to report.
    import pathlib
    old, new = pathlib.Path("old"), pathlib.Path("new")
    assert ucc.pick_best_run([(old, 0, 0), (new, 0, 0)]) == new


def test_no_runs_is_none():
    assert ucc.pick_best_run([]) is None


def test_a_run_just_outside_the_margin_does_not_contend():
    # 2% margin: 970 against 1000 is outside it, so coverage decides and the dirty run wins.
    import pathlib
    dirty, clean = pathlib.Path("dirty"), pathlib.Path("clean")
    assert ucc.pick_best_run([(dirty, 1000, 900), (clean, 970, 0)]) == dirty


def test_the_cleanest_of_several_near_ties_wins():
    import pathlib
    a, b, c = pathlib.Path("a"), pathlib.Path("b"), pathlib.Path("c")
    assert ucc.pick_best_run([(a, 1000, 50), (b, 995, 5), (c, 990, 400)]) == b
