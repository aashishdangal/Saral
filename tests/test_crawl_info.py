"""Tests for scripts/crawl_info.py.

Nothing here touches the network or a running crawl: every test feeds the pure helpers a
hand-built coverage dict. The things worth pinning are the ones a person would act on -- that a
broken site is never described as fine, and that advice is attached to the failure it belongs to.
"""

import importlib.util
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent

# scripts/ is a folder of entry points, not an importable package, so load by path. Same approach
# as tests/test_run_crawls.py.
_spec = importlib.util.spec_from_file_location("crawl_info", REPO / "scripts" / "crawl_info.py")
crawl_info = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(crawl_info)


def coverage(**over):
    """A minimal finished, healthy coverage.json."""
    base = {
        "domain": "example.gov.np",
        "in_progress": False,
        "outage": False,
        "pages_fetched": 10,
        "stopped_because": "nothing_left_to_fetch",
        "close_reason": "finished",
        "failures": {"total": 0, "by_reason": {}, "sample_urls": []},
        "oversize": {"total": 0, "sample": []},
        "priority_classes": {"document": {"fetched": 2}},
        "started_at": "2026-10-16T08:00:00+00:00",
        "written_at": "2026-10-16T08:01:00+00:00",
    }
    base.update(over)
    return base


# --------------------------------------------------------------------------- duration formatting


@pytest.mark.parametrize(
    "seconds,expected",
    [(0, "0s"), (45, "45s"), (90, "1m 30s"), (3600, "1h 00m"), (43200, "12h 00m"), (-5, "0s")],
)
def test_format_duration(seconds, expected):
    assert crawl_info.format_duration(seconds) == expected


@pytest.mark.parametrize("text,expected", [("12h", 43200), ("90m", 5400), ("30s", 30), ("600", 600)])
def test_parse_duration_accepts_the_documented_forms(text, expected):
    assert crawl_info.parse_duration(text) == expected


@pytest.mark.parametrize("bad", ["", "soon", "-5m", "0h", None])
def test_parse_duration_rejects_nonsense(bad):
    with pytest.raises(ValueError):
        crawl_info.parse_duration(bad)


# --------------------------------------------------------------------------- state classification


def test_a_running_snapshot_is_never_called_complete():
    assert crawl_info.classify(coverage(in_progress=True)) == "crawling now"


def test_exhausted_frontier_is_complete():
    assert crawl_info.classify(coverage()) == "complete"


def test_an_outage_outranks_the_stop_reason():
    # outage means no seed answered at all; whatever stopped_because says, the site is a failure.
    assert "FAILED" in crawl_info.classify(coverage(outage=True))


@pytest.mark.parametrize(
    "stopped,expected",
    [
        ("no_links_discovered", "FAILED - no links found"),
        ("budget_exhausted", "partial - budget spent"),
        ("closespider_timeout", "partial - hit deadline"),
        ("nothing_left_in_reconstructed_frontier", "partial - rebuilt frontier"),
    ],
)
def test_each_stop_reason_gets_its_own_state(stopped, expected):
    assert crawl_info.classify(coverage(stopped_because=stopped)) == expected


def test_an_unknown_stop_reason_is_shown_not_swallowed():
    assert "surprising" in crawl_info.classify(coverage(stopped_because="surprising"))


# --------------------------------------------------------------------------- problem detection


def test_a_healthy_site_has_no_problems():
    assert crawl_info.problems_for("example.gov.np", coverage()) == []


def test_a_failure_reason_carries_its_advice_and_examples():
    cov = coverage(failures={
        "total": 13,
        "by_reason": {"TCPTimedOutError": 13},
        "sample_urls": ["http://example.gov.np/list?page=2"],
    })
    (domain, headline, meaning, fix, samples), = crawl_info.problems_for("example.gov.np", cov)
    assert domain == "example.gov.np"
    assert headline == "13 x TCPTimedOutError"
    assert "never answered" in meaning
    assert "http->https" in fix
    assert samples == ["http://example.gov.np/list?page=2"]


def test_an_unknown_failure_reason_still_reports_rather_than_vanishing():
    cov = coverage(failures={"total": 1, "by_reason": {"WeirdNewError": 1}, "sample_urls": []})
    (_, headline, _, fix, _), = crawl_info.problems_for("example.gov.np", cov)
    assert "WeirdNewError" in headline
    assert "DIAGNOSES" in fix  # tells the reader how to add advice for it


def test_no_links_discovered_is_a_problem_even_with_zero_failures():
    # The regression that matters: this site's failure counter is 0, but it is broken.
    cov = coverage(stopped_because="no_links_discovered", pages_fetched=1)
    problems = crawl_info.problems_for("nepal.gov.np", cov)
    assert [p[1] for p in problems] == ["no_links_discovered"]


def test_nothing_left_to_fetch_is_not_reported_as_a_problem():
    assert crawl_info.problems_for("example.gov.np", coverage()) == []


def test_oversize_responses_are_reported_as_a_known_gap():
    cov = coverage(oversize={"total": 2, "sample": [{"url": "https://example.gov.np/big.pdf"}]})
    (_, headline, _, fix, samples), = crawl_info.problems_for("example.gov.np", cov)
    assert headline == "2 oversize response(s)"
    assert "not absent content" in fix
    assert samples == ["https://example.gov.np/big.pdf"]


def test_an_outage_is_reported_with_the_do_not_misread_warning():
    (_, headline, _, fix, _), = crawl_info.problems_for("x.gov.np", coverage(outage=True))
    assert headline == "outage"
    assert "must never be read as 'no content'" in fix


def test_every_diagnosis_has_both_a_meaning_and_an_action():
    for reason, (meaning, fix) in crawl_info.DIAGNOSES.items():
        assert meaning and fix, reason
        assert not meaning.endswith("."), f"{reason}: meaning reads as a clause, not a sentence"


# --------------------------------------------------------------------------- rendering


def row(domain="example.gov.np", cov=None, **extra):
    cov = coverage(domain=domain) if cov is None else cov
    base = {"domain": domain, "cov": cov, "run": None,
            "state": crawl_info.classify(cov), "bytes": 1024 * 1024, "files": 3}
    base.update(extra)
    return base


def test_a_broken_site_is_never_listed_as_having_nothing_to_answer_for():
    # The bug this pins: judging "clean" on failures.total alone listed nepal.gov.np as clean in
    # the same file that called it FAILED.
    broken = coverage(domain="nepal.gov.np", stopped_because="no_links_discovered", pages_fetched=1)
    text = crawl_info.render([row("nepal.gov.np", broken)])
    nothing_to_answer_for = text.split("## Nothing to answer for")[1]
    assert "nepal.gov.np" not in nothing_to_answer_for
    assert "FAILED - no links found" in text


def test_a_healthy_site_is_listed_as_having_nothing_to_answer_for():
    text = crawl_info.render([row("fine.gov.np")])
    assert "fine.gov.np" in text.split("## Nothing to answer for")[1]
    assert "Nothing is wrong" in text


def test_render_counts_finished_crawling_and_not_started_separately():
    rows = [
        row("done.gov.np"),
        row("busy.gov.np", coverage(domain="busy.gov.np", in_progress=True)),
        {"domain": "waiting.gov.np", "cov": None, "run": None, "state": "not started"},
    ]
    assert "**1 finished, 1 crawling, 1 not started** (of 3 configured sites)" in crawl_info.render(rows)


def test_render_survives_a_site_with_no_snapshot_yet():
    text = crawl_info.render([{"domain": "waiting.gov.np", "cov": None, "run": None,
                               "state": "not started"}])
    assert "waiting.gov.np" in text
    assert "0 pages" in text


def test_render_warns_that_nothing_here_is_a_verified_government_fact():
    # CLAUDE.md: never let a count of fetched files read as a fact about a service.
    assert "Nothing here is a verified fact about a government service" in crawl_info.render([row()])


def test_render_says_the_file_is_generated_and_points_at_the_committed_record():
    text = crawl_info.render([row()])
    assert "MACHINE-GENERATED" in text
    assert "docs/crawl-coverage.md" in text


def test_pages_per_minute_is_blank_when_the_timestamps_cannot_be_used():
    assert crawl_info.rate_per_min(coverage(started_at=None, written_at=None)) == "-"
    assert crawl_info.rate_per_min(coverage(written_at="2026-10-16T08:00:00+00:00")) == "-"


def test_pages_per_minute_is_computed_from_the_snapshot_window():
    # 10 pages over 60 seconds.
    assert crawl_info.rate_per_min(coverage()) == "10.0"


# ------------------------------------------------- documents thrown away by the host policy


def discovery(documents=0, by_host=()):
    return {"rejected_by_host_policy": {"documents": documents, "by_host": list(by_host)}}


def test_discarded_document_links_are_reported():
    # The quietest failure there is: the run finishes "cleanly", the page count looks fine, and
    # every PDF went to a host we never request. donidcr's first crawl did exactly this.
    cov = coverage(discovery=discovery(161, [{"host": "giwmscdnone.gov.np", "documents": 161}]))
    (_, headline, meaning, fix, samples), = crawl_info.problems_for("dofe.gov.np", cov)
    assert headline == "161 document link(s) discarded by the host policy"
    assert "never" in meaning
    assert "asset_hosts" in fix
    assert samples == ["giwmscdnone.gov.np (161 documents)"]


def test_a_site_whose_documents_were_all_fetched_is_not_flagged():
    cov = coverage(discovery=discovery(0, [{"host": "giwmscdnone.gov.np", "documents": 0}]))
    assert crawl_info.problems_for("donidcr.gov.np", cov) == []


def test_discarded_documents_are_listed_worst_host_first():
    cov = coverage(discovery=discovery(8, [
        {"host": "small.gov.np", "documents": 1},
        {"host": "big.gov.np", "documents": 7},
    ]))
    (_, _, _, _, samples), = crawl_info.problems_for("x.gov.np", cov)
    assert samples[0].startswith("big.gov.np")


def test_hosts_with_no_documents_are_left_out_of_the_examples():
    # Rejecting links to facebook.com is not a coverage problem and must not pad the evidence.
    cov = coverage(discovery=discovery(2, [
        {"host": "giwmscdnone.gov.np", "documents": 2},
        {"host": "www.facebook.com", "documents": 0},
    ]))
    (_, _, _, _, samples), = crawl_info.problems_for("x.gov.np", cov)
    assert samples == ["giwmscdnone.gov.np (2 documents)"]


def test_a_reconstructed_report_with_null_discovery_does_not_crash():
    # After a hard kill, discovery is null rather than 0: unknown, not "nothing was discarded".
    cov = coverage(discovery={"rejected_by_host_policy": None})
    assert crawl_info.problems_for("x.gov.np", cov) == []


# ------------------------------------------------- reasons that carry a host inside the string


def test_an_exact_reason_still_wins():
    assert crawl_info.diagnose("TCPTimedOutError") == crawl_info.DIAGNOSES["TCPTimedOutError"]


def test_a_robots_unavailable_reason_is_matched_despite_the_host_in_it():
    # Scrapy reports the host inside the reason, so this can never match a dict key exactly.
    reason = "IgnoreRequest: robots.txt unavailable for ebulletin.election.gov.np"
    meaning, fix = crawl_info.diagnose(reason)
    assert "could not be fetched" in meaning
    assert "being correct, not broken" in fix


def test_robots_advice_never_suggests_simply_disabling_obedience():
    for _needle, (_meaning, fix) in crawl_info.REASON_PATTERNS:
        assert "decision, not a fix" in fix or "non-negotiable" in fix


def test_an_unmatched_reason_still_falls_back():
    assert crawl_info.diagnose("SomethingNobodyHasSeen") == crawl_info.UNKNOWN_REASON


def test_a_robots_reason_reaches_the_problem_list_with_its_advice():
    cov = coverage(failures={
        "total": 1,
        "by_reason": {"IgnoreRequest: robots.txt unavailable for x.gov.np": 1},
        "sample_urls": [],
    })
    (_, headline, meaning, fix, _), = crawl_info.problems_for("election.gov.np", cov)
    assert "robots.txt unavailable" in headline
    assert meaning and fix
    assert fix != crawl_info.UNKNOWN_REASON[1]


# ------------------------------------------------- hosts no request could ever reach


@pytest.mark.parametrize("host", ["192.168.12.53", "10.0.0.1", "172.16.0.9", "127.0.0.1",
                                  "169.254.1.1", "0.0.0.0", "intranet", "::1"])
def test_unreachable_hosts_are_recognised(host):
    assert not crawl_info.is_reachable_host(host)


@pytest.mark.parametrize("host", ["giwmscdnone.gov.np", "example.gov.np", "103.69.124.99",
                                  "www.nepalpolice.gov.np", "8.8.8.8"])
def test_reachable_hosts_are_recognised(host):
    assert crawl_info.is_reachable_host(host)


def test_a_port_does_not_confuse_the_check():
    assert not crawl_info.is_reachable_host("192.168.12.53:8080")
    assert crawl_info.is_reachable_host("example.gov.np:443")


def test_a_private_document_host_is_never_recommended_for_asset_hosts():
    # The bug this pins: nepalpolice.gov.np leaks http://192.168.12.53/ document links into public
    # HTML, and the advice told the reader to add it to asset_hosts.
    cov = coverage(discovery=discovery(2, [{"host": "192.168.12.53", "documents": 2}]))
    (_, _, _, fix, _), = crawl_info.problems_for("nepalpolice.gov.np", cov)
    assert "Do NOT add these to asset_hosts" in fix
    assert "192.168.12.53" in fix
    assert "unavailable AT SOURCE" in fix


def test_a_real_cdn_still_gets_the_asset_hosts_advice():
    cov = coverage(discovery=discovery(9, [{"host": "giwmscdnone.gov.np", "documents": 9}]))
    (_, _, _, fix, _), = crawl_info.problems_for("ocr.gov.np", cov)
    assert "Do NOT add these" not in fix
    assert "add it to that site's asset_hosts" in fix


def test_a_mix_warns_about_the_unreachable_one_and_still_advises_on_the_rest():
    cov = coverage(discovery=discovery(5, [
        {"host": "giwmscdnone.gov.np", "documents": 3},
        {"host": "192.168.12.53", "documents": 2},
    ]))
    (_, _, _, fix, _), = crawl_info.problems_for("x.gov.np", cov)
    assert "Do NOT add these to asset_hosts: 192.168.12.53" in fix
    assert "giwmscdnone.gov.np" not in fix.split("If one of these")[0]
    assert "add it to that site's asset_hosts" in fix


# ------------------------------------------------- document hosts missing from by_host


def test_a_document_host_only_in_the_sample_is_still_warned_about():
    # The regression this pins: coverage.json's by_host holds only the TOP hosts by LINK count.
    # nepalpolice.gov.np put all 48 of its discarded documents on 192.168.12.53, which has too few
    # links to appear there, so reading by_host alone found no document host and the "do not add
    # this" warning never fired for the very case it was written for.
    cov = coverage(discovery={"rejected_by_host_policy": {
        "documents": 48,
        "by_host": [{"host": "cid.nepalpolice.gov.np", "links": 11899, "documents": 0}],
        "document_sample": [
            {"host": "192.168.12.53", "source": "document", "url": "http://192.168.12.53/a.pdf"},
            {"host": "192.168.12.53", "source": "document", "url": "http://192.168.12.53/b.pdf"},
        ],
    }})
    (_, headline, _, fix, samples), = crawl_info.problems_for("nepalpolice.gov.np", cov)
    assert headline == "48 document link(s) discarded by the host policy"
    assert "Do NOT add these to asset_hosts: 192.168.12.53" in fix
    assert any("192.168.12.53" in s for s in samples)


def test_the_sample_host_is_not_listed_twice():
    cov = coverage(discovery={"rejected_by_host_policy": {
        "documents": 3,
        "by_host": [{"host": "cdn.gov.np", "links": 9, "documents": 3}],
        "document_sample": [{"host": "cdn.gov.np", "source": "document", "url": "x"}],
    }})
    (_, _, _, _, samples), = crawl_info.problems_for("x.gov.np", cov)
    assert len([s for s in samples if s.startswith("cdn.gov.np")]) == 1


def test_a_reachable_host_found_only_in_the_sample_gets_the_normal_advice():
    cov = coverage(discovery={"rejected_by_host_policy": {
        "documents": 2,
        "by_host": [{"host": "noisy.gov.np", "links": 500, "documents": 0}],
        "document_sample": [{"host": "realcdn.gov.np", "source": "document", "url": "x.pdf"}],
    }})
    (_, _, _, fix, samples), = crawl_info.problems_for("x.gov.np", cov)
    assert "Do NOT add these" not in fix
    assert any("realcdn.gov.np" in s for s in samples)


def test_a_missing_document_sample_does_not_crash():
    cov = coverage(discovery={"rejected_by_host_policy": {
        "documents": 1, "by_host": [], "document_sample": None,
    }})
    assert len(crawl_info.problems_for("x.gov.np", cov)) == 1


# ------------------------------------------------- the Done column


def frontier(followed, already_seen, pages, **over):
    base = {"pages_fetched": pages, "discovery": {"links_followed": followed},
            "dropped": {"already_seen": already_seen, "by_depth": 0, "offsite": 0}}
    base.update(over)
    return coverage(**base)


def test_an_exhausted_frontier_is_exactly_100_percent():
    assert crawl_info.percent_done(coverage()) == "100%"


def test_a_failed_site_is_never_given_a_number():
    # The cell this guards: nepal.gov.np fetched 1 page and queued nothing, so the arithmetic says
    # 100% done. Its size is unknown, and printing 100% would be the most misleading cell here.
    cov = frontier(0, 0, 1, stopped_because="no_links_discovered")
    assert crawl_info.percent_done(cov) == "?"


def test_an_outage_is_never_given_a_number():
    assert crawl_info.percent_done(coverage(outage=True, stopped_because="outage")) == "?"


def test_a_running_site_is_pages_over_pages_plus_outstanding():
    # 50 fetched, 100 unique queued -> 50 outstanding -> 50%.
    assert crawl_info.percent_done(frontier(150, 50, 50, in_progress=True,
                                            stopped_because=None)) == "50%"


def test_duplicate_finds_do_not_inflate_the_denominator():
    # links_followed counts finds; already_seen is what the dupefilter dropped. Without subtracting
    # it, a site whose nav repeats on every page would look permanently stuck near zero.
    noisy = frontier(100_000, 99_000, 900, in_progress=True, stopped_because=None)
    assert crawl_info.percent_done(noisy) == "90%"


def test_progress_is_never_above_100_percent():
    # More fetched than the queue ever held: outstanding clamps at 0 rather than going negative.
    assert crawl_info.percent_done(frontier(10, 0, 999, in_progress=True,
                                            stopped_because=None)) == "100%"


def test_a_reconstructed_report_with_null_discovery_is_unknown():
    cov = frontier(None, 0, 10, in_progress=False, stopped_because="unknown_process_died")
    assert crawl_info.percent_done(cov) == "?"


def test_a_site_with_nothing_fetched_and_nothing_queued_is_unknown():
    assert crawl_info.percent_done(frontier(0, 0, 0, in_progress=True,
                                            stopped_because=None)) == "?"


def test_every_real_finished_report_measures_exactly_100_by_the_formula():
    # This is what makes the estimate trustworthy for running sites: run the ESTIMATE arithmetic
    # (not the nothing_left_to_fetch shortcut) on a finished-shaped report and it still says 100%.
    cov = frontier(3894, 3745, 149, in_progress=True, stopped_because=None)
    assert crawl_info.percent_done(cov) == "100%"


def test_the_table_has_a_done_column_and_explains_the_denominator():
    text = crawl_info.render([row()])
    assert "| Site | Done | Pages |" in text
    assert "frontier discovered SO FAR" in text
    assert "can go DOWN" in text


# ------------------------------------------------- the window clock on a partial re-crawl


def started(hours_ago):
    import datetime
    t = datetime.datetime.now(datetime.UTC) - datetime.timedelta(hours=hours_ago)
    return t.isoformat()


def test_elapsed_comes_from_the_running_sites_not_the_whole_disk():
    """The regression this pins.

    A --only run leaves the other sites' started_at at whenever they last ran. Taking the minimum
    across everything dated the window to the oldest crawl on disk: 41 minutes into the
    2026-10-16T165125Z run it reported "elapsed 4h 20m, about 5h 39m left", understating the
    remaining window by nearly four hours.
    """
    rows = [
        row("old.gov.np", coverage(domain="old.gov.np", started_at=started(4.4))),
        row("live.gov.np", coverage(domain="live.gov.np", in_progress=True,
                                    stopped_because=None, started_at=started(0.7))),
    ]
    text = crawl_info.render(rows, deadline_seconds=36000)
    assert "elapsed **42m" in text or "elapsed **41m" in text, text.split("elapsed")[1][:40]
    assert "4h" not in text.split("elapsed")[1][:30]


def test_a_finished_set_still_reports_a_window(deadline=36000):
    # Reading the file after everything stopped must not blank the clock.
    rows = [row("a.gov.np", coverage(domain="a.gov.np", started_at=started(2)))]
    assert "elapsed **2h" in crawl_info.render(rows, deadline_seconds=deadline)


def test_no_timestamps_at_all_omits_the_clock_rather_than_inventing_one():
    rows = [row("a.gov.np", coverage(domain="a.gov.np", started_at=None))]
    assert "elapsed" not in crawl_info.render(rows, deadline_seconds=36000)
