"""Tests for scripts/run_crawls.py.

Nothing here touches the network or launches a crawl: every test exercises the pure planning
helpers, which is where a mistake would actually hurt (a lane computed wrong would double a
government server's request rate).
"""

import importlib.util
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
        "donidcr.gov.np": site("donidcr.gov.np", asset_hosts=["giwmscdnone.gov.np"]),
        "dotm.gov.np": site("dotm.gov.np", asset_hosts=["giwmscdnone.gov.np"]),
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
        "a.gov.np": site("a.gov.np", asset_hosts=["shared-ab.gov.np"]),
        "b.gov.np": site("b.gov.np", asset_hosts=["shared-ab.gov.np", "shared-bc.gov.np"]),
        "c.gov.np": site("c.gov.np", asset_hosts=["shared-bc.gov.np"]),
    }
    lanes = run_crawls.build_lanes(sites)
    assert lanes_as_sets(lanes) == {frozenset({"a.gov.np", "b.gov.np", "c.gov.np"})}


def test_allowed_hosts_also_cause_a_collision():
    sites = {
        "a.gov.np": site("a.gov.np", allowed_hosts=["common.gov.np"]),
        "b.gov.np": site("b.gov.np", asset_hosts=["common.gov.np"]),
    }
    assert lanes_as_sets(run_crawls.build_lanes(sites)) == {
        frozenset({"a.gov.np", "b.gov.np"})
    }


def test_one_site_named_as_another_host_collides():
    # b.gov.np is crawled in its own right AND served as an asset host of a: one server.
    sites = {
        "a.gov.np": site("a.gov.np", asset_hosts=["b.gov.np"]),
        "b.gov.np": site("b.gov.np"),
    }
    assert lanes_as_sets(run_crawls.build_lanes(sites)) == {frozenset({"a.gov.np", "b.gov.np"})}


def test_every_domain_appears_exactly_once():
    sites = {
        "a.gov.np": site("a.gov.np", asset_hosts=["x.gov.np"]),
        "b.gov.np": site("b.gov.np", asset_hosts=["x.gov.np"]),
        "c.gov.np": site("c.gov.np"),
    }
    flat = [d for lane in run_crawls.build_lanes(sites) for d in lane]
    assert sorted(flat) == ["a.gov.np", "b.gov.np", "c.gov.np"]


# --------------------------------------------------------------------------- the real config


def test_the_real_sites_toml_groups_donidcr_with_dotm():
    # The regression that matters: these two share giwmscdnone.gov.np today.
    sites = run_crawls.load_sites()
    lanes = {frozenset(lane) for lane in run_crawls.build_lanes(sites)}
    assert frozenset({"donidcr.gov.np", "dotm.gov.np"}) in lanes
    flat = [d for lane in lanes for d in lane]
    assert sorted(flat) == sorted(sites)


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
        "donidcr.gov.np": site("donidcr.gov.np", asset_hosts=["cdn.gov.np"], delay=10.0),
        "dotm.gov.np": site("dotm.gov.np", asset_hosts=["cdn.gov.np"], delay=10.0),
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
