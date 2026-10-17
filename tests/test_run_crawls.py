"""Tests for scripts/run_crawls.py.

Nothing here touches the network or launches a crawl: every test exercises the pure planning
helpers, which is where a mistake would actually hurt (a lane computed wrong would double a
government server's request rate).
"""

import importlib.util
import json
import os
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent

# scripts/ is a folder of entry points, not an importable package, so the module is loaded by
# path rather than by name. This keeps the repo layout unchanged.
_spec = importlib.util.spec_from_file_location("run_crawls", REPO / "scripts" / "run_crawls.py")
run_crawls = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(run_crawls)


def site(host, asset_hosts=(), allowed_hosts=(), delay=2.0, budget=50000):
    config = {"host": host, "download_delay": delay, "max_requests": budget}
    if asset_hosts:
        config["asset_hosts"] = list(asset_hosts)
    if allowed_hosts:
        config["allowed_hosts"] = list(allowed_hosts)
    return config


def lanes_as_sets(lanes):
    return {frozenset(lane) for lane in lanes}


# --------------------------------------------------------------------------- duration parsing


@pytest.mark.parametrize(
    "text,expected",
    [("12h", 43200), ("90m", 5400), ("3600s", 3600), ("3600", 3600), ("1.5h", 5400), (" 2H ", 7200)],
)
def test_parse_duration_accepts_the_documented_forms(text, expected):
    assert run_crawls.parse_duration(text) == expected


@pytest.mark.parametrize("bad", ["", "soon", "12 hours", "-5m", "0h", "h", None])
def test_parse_duration_rejects_nonsense(bad):
    with pytest.raises(run_crawls.RunCrawlsError):
        run_crawls.parse_duration(bad)


# --------------------------------------------------------------------------- lane grouping


def test_sites_sharing_a_host_share_a_lane():
    sites = {
        "donidcr.gov.np": site("donidcr.gov.np", allowed_hosts=["shared.gov.np"]),
        "dotm.gov.np": site("dotm.gov.np", allowed_hosts=["shared.gov.np"]),
        "ird.gov.np": site("ird.gov.np"),
    }
    lanes = run_crawls.build_lanes(sites)
    assert lanes_as_sets(lanes) == {
        frozenset({"donidcr.gov.np", "dotm.gov.np"}),
        frozenset({"ird.gov.np"}),
    }


def test_unrelated_sites_each_get_their_own_lane():
    sites = {"a.gov.np": site("a.gov.np"), "b.gov.np": site("b.gov.np")}
    lanes = run_crawls.build_lanes(sites)
    assert lanes_as_sets(lanes) == {frozenset({"a.gov.np"}), frozenset({"b.gov.np"})}


def test_sharing_is_transitive():
    # A shares with B, B shares with C, A and C have nothing in common: all three still collide,
    # because B cannot run beside either of them.
    sites = {
        "a.gov.np": site("a.gov.np", allowed_hosts=["shared-ab.gov.np"]),
        "b.gov.np": site("b.gov.np", allowed_hosts=["shared-ab.gov.np", "shared-bc.gov.np"]),
        "c.gov.np": site("c.gov.np", allowed_hosts=["shared-bc.gov.np"]),
    }
    lanes = run_crawls.build_lanes(sites)
    assert lanes_as_sets(lanes) == {frozenset({"a.gov.np", "b.gov.np", "c.gov.np"})}


def test_an_asset_host_that_another_site_crawls_in_full_still_collides():
    # The same asymmetric rule, reached through allowed_hosts rather than host: a crawls
    # common.gov.np in full, and b also pulls documents from it, so b would be adding load to a
    # server a is already working through. They must not run at once.
    sites = {
        "a.gov.np": site("a.gov.np", allowed_hosts=["common.gov.np"]),
        "b.gov.np": site("b.gov.np", asset_hosts=["common.gov.np"]),
    }
    assert lanes_as_sets(run_crawls.build_lanes(sites)) == {
        frozenset({"a.gov.np", "b.gov.np"}),
    }


def test_a_site_that_is_another_site_s_asset_host_still_collides():
    # The asymmetric case hosts_for() cannot see: b.gov.np is crawled in full in its own lane AND
    # is a's asset host, so a's document fetches land on a server b is already working through.
    sites = {
        "a.gov.np": site("a.gov.np", asset_hosts=["b.gov.np"]),
        "b.gov.np": site("b.gov.np"),
    }
    assert lanes_as_sets(run_crawls.build_lanes(sites)) == {frozenset({"a.gov.np", "b.gov.np"})}


def test_every_domain_appears_exactly_once():
    sites = {
        "a.gov.np": site("a.gov.np", allowed_hosts=["x.gov.np"]),
        "b.gov.np": site("b.gov.np", allowed_hosts=["x.gov.np"]),
        "c.gov.np": site("c.gov.np"),
    }
    flat = [d for lane in run_crawls.build_lanes(sites) for d in lane]
    assert sorted(flat) == ["a.gov.np", "b.gov.np", "c.gov.np"]


# --------------------------------------------------------------------------- the real config


def test_the_real_sites_toml_gives_every_site_its_own_lane():
    # Eight sites share giwmscdnone/giwmscdntwo as an ASSET host, which no longer serialises them:
    # an asset host takes document requests only (about 420 across all eight, measured on the
    # 2026-10-16 crawl), so grouping on it cost eight full crawls an eighth of the window each.
    sites = run_crawls.load_sites()
    lanes = run_crawls.build_lanes(sites)
    assert all(len(lane) == 1 for lane in lanes), [l for l in lanes if len(l) > 1]
    flat = [d for lane in lanes for d in lane]
    assert sorted(flat) == sorted(sites)


def test_a_shared_asset_host_is_reported_even_though_it_does_not_serialise():
    sites = run_crawls.load_sites()
    lanes = run_crawls.build_lanes(sites)
    sharing = run_crawls.shared_asset_hosts(lanes, sites)
    assert "giwmscdnone.gov.np" in sharing
    assert "donidcr.gov.np" in sharing["giwmscdnone.gov.np"]
    assert "ocr.gov.np" in sharing["giwmscdnone.gov.np"]


def test_an_asset_host_used_by_one_site_only_is_not_reported():
    # nepalpassport's verification1 host is its own; nothing to warn about.
    sites = run_crawls.load_sites()
    sharing = run_crawls.shared_asset_hosts(run_crawls.build_lanes(sites), sites)
    assert "verification1.nepalpassport.gov.np" not in sharing


def test_sharing_only_an_asset_host_does_not_force_one_lane():
    sites = {
        "a.gov.np": site("a.gov.np", asset_hosts=["cdn.gov.np"]),
        "b.gov.np": site("b.gov.np", asset_hosts=["cdn.gov.np"]),
    }
    assert lanes_as_sets(run_crawls.build_lanes(sites)) == {
        frozenset({"a.gov.np"}), frozenset({"b.gov.np"}),
    }


def test_sharing_a_crawled_host_still_forces_one_lane():
    # The protection that must survive the change: allowed_hosts IS crawled in full.
    sites = {
        "a.gov.np": site("a.gov.np", allowed_hosts=["shared.gov.np"]),
        "b.gov.np": site("b.gov.np", allowed_hosts=["shared.gov.np"]),
    }
    assert lanes_as_sets(run_crawls.build_lanes(sites)) == {
        frozenset({"a.gov.np", "b.gov.np"}),
    }


# --------------------------------------------------------------------------- scheduling


def test_heavier_lanes_are_started_first():
    sites = {
        "small.gov.np": site("small.gov.np", delay=2.0, budget=100),
        "huge.gov.np": site("huge.gov.np", delay=10.0, budget=50000),
    }
    ordered = run_crawls.order_lanes(run_crawls.build_lanes(sites), sites)
    assert ordered[0] == ["huge.gov.np"]


def test_parallelism_defaults_to_every_lane():
    # 0 means all: a lane without a slot would hold none until the deadline and crawl nothing.
    assert run_crawls.resolve_parallelism(0, 14) == 14


def test_parallelism_is_capped_at_the_lane_count():
    assert run_crawls.resolve_parallelism(99, 14) == 14


def test_parallelism_honours_an_explicit_limit():
    assert run_crawls.resolve_parallelism(4, 14) == 4


def test_parallelism_rejects_a_negative():
    with pytest.raises(run_crawls.RunCrawlsError):
        run_crawls.resolve_parallelism(-1, 14)


def test_timeout_is_split_across_a_lane():
    assert run_crawls.timeout_for(43200, 1) == 43200
    assert run_crawls.timeout_for(43200, 2) == 21600
    assert run_crawls.timeout_for(100, 3) == 33


def test_timeout_never_goes_negative():
    assert run_crawls.timeout_for(-10, 2) == 0


def test_timeout_rejects_an_empty_lane():
    with pytest.raises(run_crawls.RunCrawlsError):
        run_crawls.timeout_for(100, 0)


def test_plan_gives_a_two_site_lane_half_the_window_each():
    sites = {
        "donidcr.gov.np": site("donidcr.gov.np", allowed_hosts=["shared.gov.np"], delay=10.0),
        "dotm.gov.np": site("dotm.gov.np", allowed_hosts=["shared.gov.np"], delay=10.0),
    }
    (lane, timeouts), = run_crawls.plan(sites, 43200)
    assert sorted(lane) == ["donidcr.gov.np", "dotm.gov.np"]
    assert timeouts == [21600, 21600]
    assert sum(timeouts) <= 43200


def test_plan_never_promises_more_than_the_window():
    sites = run_crawls.load_sites()
    for _lane, timeouts in run_crawls.plan(sites, 43200):
        assert sum(timeouts) <= 43200


# --------------------------------------------------------------------------- the command


def test_command_carries_the_domain_and_the_timeout():
    command = run_crawls.build_command("moha.gov.np", 43200, python="py.exe")
    assert command[:5] == ["py.exe", "-m", "scrapy", "crawl", "gov_site"]
    assert "domain=moha.gov.np" in command
    assert "CLOSESPIDER_TIMEOUT=43200" in command


def test_command_never_sets_jobdir():
    # crawler/jobdir.py refuses an externally supplied JOBDIR; passing one would let a fresh run
    # inherit a stale frontier.
    command = run_crawls.build_command("moha.gov.np", 600)
    assert not any("JOBDIR" in part.upper() for part in command)


# --------------------------------------------------------------------------- continuing a run


def test_command_is_unchanged_when_nothing_is_being_continued():
    # The default must stay a fresh crawl: an implicit continue would append to whatever run
    # happened to be newest, and its manifest would describe two different crawls.
    assert run_crawls.build_command("moha.gov.np", 600) == run_crawls.build_command(
        "moha.gov.np", 600, reconstruct_from=None
    )
    assert not any("reconstruct" in part for part in run_crawls.build_command("moha.gov.np", 600))


def test_command_carries_reconstruct_from_as_a_spider_argument():
    command = run_crawls.build_command("moha.gov.np", 600, "py.exe", "2026-10-16T165127Z")
    # -a is a spider argument, -s a setting; reconstruct_from is read in the spider's __init__.
    assert "-a" in command and "reconstruct_from=2026-10-16T165127Z" in command
    index = command.index("reconstruct_from=2026-10-16T165127Z")
    assert command[index - 1] == "-a"
    # The timeout still comes last, and is still a setting, not a spider argument.
    assert command[-2:] == ["-s", "CLOSESPIDER_TIMEOUT=600"]


def test_continuing_a_run_still_never_sets_jobdir():
    command = run_crawls.build_command("moha.gov.np", 600, "py.exe", "2026-10-16T165127Z")
    assert not any("JOBDIR" in part.upper() for part in command)


def test_resume_and_reconstruct_are_not_both_passed():
    # The spider refuses resume= together with reconstruct_from=; this launcher only ever offers
    # the second, so the combination cannot be built by accident.
    command = run_crawls.build_command("moha.gov.np", 600, "py.exe", "2026-10-16T165127Z")
    assert not any(part.startswith("resume=") for part in command)


def test_missing_run_dirs_names_every_site_that_cannot_be_continued(tmp_path):
    (tmp_path / "a.gov.np" / "RUN").mkdir(parents=True)
    (tmp_path / "c.gov.np" / "RUN").mkdir(parents=True)
    absent = run_crawls.missing_run_dirs(
        ["a.gov.np", "b.gov.np", "c.gov.np", "d.gov.np"], "RUN", tmp_path
    )
    # Reported together, so one run tells the operator every site to fix, not just the first.
    assert absent == ["b.gov.np", "d.gov.np"]


def test_missing_run_dirs_is_empty_when_every_site_has_the_run(tmp_path):
    for domain in ("a.gov.np", "b.gov.np"):
        (tmp_path / domain / "RUN").mkdir(parents=True)
    assert run_crawls.missing_run_dirs(["a.gov.np", "b.gov.np"], "RUN", tmp_path) == []


def test_missing_run_dirs_rejects_a_file_standing_where_a_run_should_be(tmp_path):
    # A stray file named like a run would make `/ run` exist without being a run directory.
    (tmp_path / "a.gov.np").mkdir()
    (tmp_path / "a.gov.np" / "RUN").write_text("not a directory", encoding="utf-8")
    assert run_crawls.missing_run_dirs(["a.gov.np"], "RUN", tmp_path) == ["a.gov.np"]


def test_missing_run_dirs_catches_a_typo_before_anything_is_launched(tmp_path):
    (tmp_path / "a.gov.np" / "2026-10-16T165127Z").mkdir(parents=True)
    assert run_crawls.missing_run_dirs(["a.gov.np"], "2026-10-16T165128Z", tmp_path) == ["a.gov.np"]


# ------------------------------------------------------- resume= or reconstruct_from=, per site

RUN = "2026-10-16T165127Z"
# Older than jobdir.MIN_IDLE_SECONDS, or the run counts as possibly still live.
STALE = time.time() - 3600


def killed_run(tmp_path, domain="a.gov.np"):
    """A run with stored pages and no saved job: hard-killed, as far as the disk can say."""
    run = tmp_path / "raw" / domain / RUN
    run.mkdir(parents=True)
    (run / "manifest.jsonl").write_text('{"url": "https://a.gov.np/"}\n', encoding="utf-8")
    os.utime(run / "manifest.jsonl", (STALE, STALE))
    return tmp_path / "raw", tmp_path / "state"


def write_job(state, status, queue, domain="a.gov.np"):
    path = state / domain / RUN
    path.mkdir(parents=True)
    (path / "saral-job.json").write_text(
        json.dumps({"domain": domain, "run_name": RUN, "status": status}), encoding="utf-8"
    )
    if queue:
        active = path / "requests.queue" / "active.json"
        active.parent.mkdir(parents=True)
        active.write_text("{}", encoding="utf-8")


def test_a_hard_killed_run_is_continued_by_rebuilding_its_frontier(tmp_path):
    raw, state = killed_run(tmp_path)
    how, why = run_crawls.continuation_for("a.gov.np", RUN, raw, state)
    assert how == "reconstruct_from"
    assert "hard-killed" in why


def test_a_cleanly_stopped_run_is_resumed_instead(tmp_path):
    # jobdir refuses reconstruct_from here, and is right to: the saved queue loses nothing.
    raw, state = killed_run(tmp_path)
    write_job(state, "interrupted", queue=True)
    how, why = run_crawls.continuation_for("a.gov.np", RUN, raw, state)
    assert how == "resume"
    assert "loses nothing" in why


def test_interrupted_without_a_saved_queue_is_still_a_reconstruction(tmp_path):
    # Marked interrupted but the queue file never landed: the same case as a hard kill.
    raw, state = killed_run(tmp_path)
    write_job(state, "interrupted", queue=False)
    assert run_crawls.continuation_for("a.gov.np", RUN, raw, state)[0] == "reconstruct_from"


def test_a_finished_run_cannot_be_continued_at_all(tmp_path):
    raw, state = killed_run(tmp_path)
    write_job(state, "finished", queue=True)
    with pytest.raises(run_crawls.RunCrawlsError, match="finished cleanly"):
        run_crawls.continuation_for("a.gov.np", RUN, raw, state)


def test_a_run_still_being_written_is_refused_rather_than_corrupted(tmp_path):
    raw, state = killed_run(tmp_path)
    manifest = raw / "a.gov.np" / RUN / "manifest.jsonl"
    os.utime(manifest, None)  # touched just now: it may still be crawling
    with pytest.raises(run_crawls.RunCrawlsError, match="STILL BE RUNNING"):
        run_crawls.continuation_for("a.gov.np", RUN, raw, state)


def test_the_plan_reports_every_problem_in_one_run(tmp_path):
    # One site per state, so one launch tells the operator everything that needs fixing.
    raw, state = killed_run(tmp_path, "killed.gov.np")
    killed_run(tmp_path, "clean.gov.np")
    killed_run(tmp_path, "done.gov.np")
    write_job(state, "interrupted", queue=True, domain="clean.gov.np")
    write_job(state, "finished", queue=True, domain="done.gov.np")
    mechanisms, problems = run_crawls.continuation_plan(
        ["killed.gov.np", "clean.gov.np", "done.gov.np"], RUN, raw, state
    )
    assert mechanisms == {
        "killed.gov.np": "reconstruct_from",
        "clean.gov.np": "resume",
    }
    assert len(problems) == 1 and problems[0].startswith("done.gov.np: ")


def test_the_command_carries_resume_when_that_is_the_mechanism():
    command = run_crawls.build_command("a.gov.np", 600, "py.exe", resume=RUN)
    index = command.index(f"resume={RUN}")
    assert command[index - 1] == "-a"
    assert not any("reconstruct_from" in part for part in command)


def test_the_command_refuses_to_pass_both_mechanisms():
    # The spider raises on both together; building it at all would waste a launch to find out.
    with pytest.raises(run_crawls.RunCrawlsError, match="not both"):
        run_crawls.build_command("a.gov.np", 600, "py.exe", reconstruct_from=RUN, resume=RUN)
