"""Coverage snapshots (written while a crawl runs) and the reconstruction tool.

Why these exist: a hard kill skips spider.closed(), so a killed crawl used to leave 190 MB of pages
and no coverage.json. Offline like the rest of the crawler tests: the autouse guard refuses
sockets here, and the kill test runs the fake-site harness in a subprocess.
"""

import hashlib
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

os.environ.setdefault("CRAWLER_CONTACT", "test@example.com")

from crawler import recover_coverage
from crawler.crawl_report import COVERAGE_FILENAME, CoverageTracker
from crawler.priority import PRIORITY_CLASSES
from crawler.recover_coverage import UNKNOWN_FIELDS, RecoveryError, reconstruct, recover

REPO = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("test tried to open a network connection")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)


class FakeClock:
    """A clock the test moves by hand, so cadence tests never sleep."""

    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def tracker(tmp_path, clock=None, every=3, seconds=30.0, budget=100):
    return CoverageTracker(
        domain="a.gov.np",
        host="a.gov.np",
        max_requests=budget,
        config={},
        run_dir=tmp_path,
        snapshot_every_responses=every,
        snapshot_every_seconds=seconds,
        clock=clock or FakeClock(),
    )


def read(tmp_path):
    return json.loads((tmp_path / COVERAGE_FILENAME).read_text(encoding="utf-8"))


# --- cadence -------------------------------------------------------------------------------


def test_the_first_response_writes_a_snapshot_so_a_one_page_crawl_leaves_a_file(tmp_path):
    t = tracker(tmp_path)
    assert not (tmp_path / COVERAGE_FILENAME).exists()
    t.record_response(200, "seed", False)
    assert read(tmp_path)["pages_fetched"] == 1


def test_snapshots_follow_the_response_count_and_the_clock(tmp_path):
    clock = FakeClock()
    t = tracker(tmp_path, clock, every=3, seconds=30.0)
    t.record_response(200, "seed", False)  # first event: written
    assert t.snapshots_written == 1
    t.record_response(200, "anchor", False)
    t.record_response(200, "anchor", False)  # 2 since the last: not due
    assert t.snapshots_written == 1
    t.record_response(200, "anchor", False)  # 3 since the last: due
    assert t.snapshots_written == 2
    clock.now += 31  # one slow response after a long quiet spell: the time rule fires
    t.record_response(200, "anchor", False)
    assert t.snapshots_written == 3
    assert read(tmp_path)["pages_fetched"] == 5


def test_failures_also_trigger_snapshots(tmp_path):
    t = tracker(tmp_path)
    t.record_failure("TimeoutError", "https://a.gov.np/")
    data = read(tmp_path)
    assert data["failures"]["total"] == 1 and data["in_progress"] is True


def test_a_snapshot_that_cannot_be_written_never_crashes_the_crawl(tmp_path):
    t = tracker(tmp_path / "does-not-exist")
    t.record_response(200, "seed", False)  # must not raise
    assert t.snapshots_written == 0 and t.pages_fetched == 1


# --- what a snapshot may and may not claim ---------------------------------------------------


def test_a_snapshot_is_marked_running_and_is_not_a_result(tmp_path):
    t = tracker(tmp_path)
    t.record_response(200, "seed", False)
    data = read(tmp_path)
    assert data["in_progress"] is True
    assert data["stopped_because"] == "running"
    assert data["close_reason"] is None and data["ended_at"] is None
    assert data["written_at"]
    assert data["reconstructed"] is False


def test_a_snapshot_never_says_nothing_left_to_fetch_or_budget_not_exhausted(tmp_path):
    t = tracker(tmp_path, every=1)
    t.record_response(200, "seed", False)
    first = read(tmp_path)
    assert first["stopped_because"] != "nothing_left_to_fetch"
    # Nothing refused YET is not "not exhausted": the verdict is unknown, so null.
    assert first["budget_exhausted"] is None
    assert first["budget_exhausted"] is not False


def test_a_refusal_that_already_happened_is_safe_to_report_in_a_snapshot(tmp_path):
    t = tracker(tmp_path, every=1, budget=1)
    t.admit("https://a.gov.np/one", {})
    t.admit("https://a.gov.np/two", {})  # refused
    t.record_response(200, "seed", False)
    data = read(tmp_path)
    assert data["budget_exhausted"] is True
    assert data["stopped_because"] == "running"  # still not a final verdict


def test_a_snapshot_with_no_seed_answer_yet_is_not_an_outage(tmp_path):
    t = tracker(tmp_path, every=1)
    t.record_failure("TimeoutError", "https://a.gov.np/")
    data = read(tmp_path)
    assert data["outage"] is None and data["seed_answered"] is None  # early, not "down"
    t.record_response(200, "seed", False)
    data = read(tmp_path)
    assert data["outage"] is False and data["seed_answered"] is True


def test_the_final_write_replaces_the_snapshot_and_clears_the_marker(tmp_path):
    t = tracker(tmp_path, every=1)
    t.record_response(200, "seed", False)
    assert read(tmp_path)["in_progress"] is True
    t.record_discovery(["anchor"], followed=1)  # a normal crawl: the seed linked somewhere
    t.write("finished")
    data = read(tmp_path)
    assert data["in_progress"] is False
    assert data["stopped_because"] == "nothing_left_to_fetch"
    assert data["budget_exhausted"] is False and data["close_reason"] == "finished"
    assert data["ended_at"]


def test_a_failed_replace_leaves_the_previous_complete_report_untouched(tmp_path, monkeypatch):
    t = tracker(tmp_path, every=1)
    t.record_response(200, "seed", False)
    before = (tmp_path / COVERAGE_FILENAME).read_bytes()

    def dies(*args, **kwargs):
        raise OSError("killed between write and rename")

    monkeypatch.setattr(os, "replace", dies)
    t.record_response(200, "anchor", False)  # snapshot attempt fails quietly
    assert (tmp_path / COVERAGE_FILENAME).read_bytes() == before
    json.loads(before.decode("utf-8"))  # and it is still whole, valid JSON


# --- a real kill, end to end (subprocess, fake site) ----------------------------------------


def wait_for_snapshot(path, pages, proc, timeout=90):
    """Poll until a complete snapshot with `pages` pages exists. Windows may briefly lock the file
    while it is being replaced, so a read error just means 'try again'."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        assert proc.poll() is None, "the crawl ended on its own; the test needs it stuck"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data["pages_fetched"] >= pages:
                return data
        except (OSError, ValueError):
            pass
        time.sleep(0.2)
    raise AssertionError("no snapshot appeared in time")


def start_hanging_crawl(tmp_path):
    out = (tmp_path / "out.txt").open("w", encoding="utf-8")
    proc = subprocess.Popen(
        [sys.executable, str(REPO / "tests" / "crawl_harness.py"), str(tmp_path / "raw"), "hang"],
        cwd=REPO,
        stdout=out,
        stderr=subprocess.STDOUT,
    )
    return proc, out


def test_a_crawl_killed_mid_flight_leaves_a_snapshot_that_says_it_was_running(tmp_path):
    proc, out = start_hanging_crawl(tmp_path)
    try:
        deadline = time.monotonic() + 60
        runs = []
        while not runs and time.monotonic() < deadline:
            runs = list((tmp_path / "raw" / "fixture-site.example").glob("*"))
            time.sleep(0.2)
        assert runs, "the crawl never created a run directory"
        report_path = runs[0] / COVERAGE_FILENAME
        wait_for_snapshot(report_path, pages=3, proc=proc)
        proc.kill()  # SIGKILL equivalent (TerminateProcess): spider.closed() cannot run
        proc.wait(timeout=30)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=30)
        out.close()

    log = (tmp_path / "out.txt").read_text(encoding="utf-8", errors="replace")
    assert "finish_reason" not in log  # the crawl never closed
    assert proc.returncode != 0

    data = json.loads(report_path.read_text(encoding="utf-8"))
    assert data["in_progress"] is True
    assert data["stopped_because"] == "running"
    assert data["stopped_because"] != "nothing_left_to_fetch"
    assert (
        data["budget_exhausted"] is not False
    )  # None here: unknown, never "we were not cut short"
    assert data["outage"] is not True
    assert data["close_reason"] is None and data["ended_at"] is None
    assert data["pages_fetched"] == 3

    # And the recovery tool leaves such a snapshot alone unless told otherwise.
    with pytest.raises(RecoveryError) as info:
        recover(runs[0])
    assert "in-progress snapshot" in str(info.value)


# --- reconstruction ---------------------------------------------------------------------------


def row(url, status=200, via="anchor", at="2026-10-13T06:41:41.707323+00:00", soft=False):
    return {
        "url": url,
        "final_url": url,
        "status": status,
        "discovered_via": via,
        "fetched_at": at,
        "soft_200": soft,
        "stored_file": "x.html",
    }


def make_run(tmp_path, rows, extra_text=""):
    run = tmp_path / "raw" / "a.gov.np" / "2026-10-13T000000Z"
    run.mkdir(parents=True)
    text = "".join(json.dumps(r) + "\n" for r in rows) + extra_text
    (run / "manifest.jsonl").write_text(text, encoding="utf-8", newline="\n")
    return run


@pytest.fixture
def dead_run(tmp_path):
    return make_run(
        tmp_path,
        [
            row("https://a.gov.np/", via="seed", at="2026-10-13T06:41:41+00:00"),
            row("https://a.gov.np/services", at="2026-10-13T06:50:00+00:00"),
            row("https://a.gov.np/form.pdf", at="2026-10-13T07:00:00+00:00"),
            row(
                "https://a.gov.np/sitemap.xml",
                via="seed",
                soft=True,
                at="2026-10-13T06:42:00+00:00",
            ),
            row("https://a.gov.np/gone", status=404, at="2026-10-13T06:55:00+00:00"),
        ],
    )


def lookup(report, dotted):
    node = report
    for part in dotted.split("."):
        node = node[part]
    return node


def test_what_the_manifest_proves_is_derived(dead_run):
    report = reconstruct(dead_run)
    assert report["pages_fetched"] == 5
    assert report["responses_by_status"] == {"200": 4, "404": 1}
    assert report["soft_200"] == 1
    assert report["seed_answered"] is True and report["outage"] is False
    assert report["seeds"]["answered"] == 2 and report["seeds"]["statuses"] == {"200": 2}
    assert report["priority_classes"]["document"]["fetched"] == 1
    assert sum(c["fetched"] for c in report["priority_classes"].values()) == 5
    info = report["reconstruction"]
    assert info["first_fetched_at"] == "2026-10-13T06:41:41+00:00"
    assert info["last_fetched_at"] == "2026-10-13T07:00:00+00:00"
    assert report["host"] == "a.gov.np" and report["domain"] == "a.gov.np"


def test_everything_unknowable_is_null_never_zero_or_false(dead_run):
    report = reconstruct(dead_run)
    assert report["stopped_because"] == "unknown_process_died"
    assert report["reconstructed"] is True and report["in_progress"] is False
    # The two the brief singles out, checked with `is None` so 0 and False both fail.
    assert report["budget_exhausted"] is None
    assert report["requests"]["refused_by_budget"] is None
    assert report["dropped"]["by_depth"] is None
    assert report["dropped"]["already_seen"] is None
    # And every field the report itself declares unknown really is null.
    for dotted in UNKNOWN_FIELDS:
        if "<class>" in dotted:
            for name in PRIORITY_CLASSES:
                assert lookup(report, dotted.replace("<class>", name)) is None, dotted
        else:
            assert lookup(report, dotted) is None, dotted
    assert set(report["reconstruction"]["unknown_fields"]) == set(UNKNOWN_FIELDS)


def test_a_report_with_no_seed_row_does_not_claim_an_outage(tmp_path):
    run = make_run(tmp_path, [row("https://a.gov.np/p1")])
    report = reconstruct(run)
    # No seed row could mean "died before the first answer"; that is not the same as "down".
    assert report["seed_answered"] is None and report["outage"] is None


def test_an_empty_manifest_gives_zero_pages_and_still_no_verdict(tmp_path):
    report = reconstruct(make_run(tmp_path, []))
    assert report["pages_fetched"] == 0
    assert report["reconstruction"]["first_fetched_at"] is None
    assert report["budget_exhausted"] is None and report["outage"] is None


def test_a_line_truncated_by_the_kill_is_skipped_and_counted(tmp_path):
    run = make_run(
        tmp_path, [row("https://a.gov.np/", via="seed")], extra_text='{"url": "https://a.gov.np/p'
    )
    report = reconstruct(run)
    assert report["pages_fetched"] == 1
    assert report["reconstruction"]["unreadable_manifest_lines"] == 1


def test_it_has_exactly_the_keys_of_a_real_report_plus_the_reconstruction_block(tmp_path, dead_run):
    live = tracker(tmp_path).build_report("finished")
    rebuilt = reconstruct(dead_run)
    assert set(rebuilt) - set(live) == {"reconstruction"}
    assert set(live) - set(rebuilt) == set()


def test_it_refuses_to_overwrite_an_existing_report_without_force(dead_run):
    target = dead_run / COVERAGE_FILENAME
    target.write_text('{"stopped_because": "nothing_left_to_fetch"}\n', encoding="utf-8")
    with pytest.raises(RecoveryError) as info:
        recover(dead_run)
    assert "Not overwriting" in str(info.value) and "--force" in str(info.value)
    assert json.loads(target.read_text(encoding="utf-8")) == {
        "stopped_because": "nothing_left_to_fetch"
    }
    recover(dead_run, force=True)
    assert json.loads(target.read_text(encoding="utf-8"))["reconstructed"] is True


def fingerprint(directory):
    return {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(directory.iterdir())
        if p.name != COVERAGE_FILENAME
    }


def test_it_writes_only_coverage_json_and_never_touches_the_manifest(dead_run):
    before = fingerprint(dead_run)
    report, written = recover(dead_run)
    assert written == dead_run / COVERAGE_FILENAME
    assert fingerprint(dead_run) == before
    assert not list(dead_run.glob("*.part"))
    assert json.loads(written.read_text(encoding="utf-8")) == json.loads(
        json.dumps(report, ensure_ascii=False)
    )


def test_dry_run_prints_and_writes_nothing(dead_run, capsys):
    assert recover_coverage.main([str(dead_run), "--dry-run"]) == 0
    assert json.loads(capsys.readouterr().out)["stopped_because"] == "unknown_process_died"
    assert not (dead_run / COVERAGE_FILENAME).exists()


def test_the_command_line_reports_a_refusal_and_exits_nonzero(dead_run, capsys):
    assert recover_coverage.main([str(dead_run)]) == 0
    assert recover_coverage.main([str(dead_run)]) == 2  # second time: already there
    assert "already exists" in capsys.readouterr().err
    assert recover_coverage.main([str(dead_run), "--force"]) == 0


def test_a_directory_with_no_manifest_is_refused(tmp_path, capsys):
    empty = tmp_path / "not-a-run"
    empty.mkdir()
    assert recover_coverage.main([str(empty)]) == 2
    assert "no manifest.jsonl" in capsys.readouterr().err
    assert not (empty / COVERAGE_FILENAME).exists()


def test_a_reconstruction_writes_null_for_discovery_never_zero(dead_run):
    # A 0 here would say "discovery found nothing", the exact claim of no_links_discovered. The
    # dead process's counters are gone, so the honest value is unknown.
    report = reconstruct(dead_run)
    assert report["stopped_because"] == "unknown_process_died"
    discovery = report["discovery"]
    assert discovery["documents_scanned"] is None
    assert discovery["links_found"]["total"] is None
    assert discovery["links_found"]["by_source"] is None
    assert discovery["links_followed"] is None
    # Null as a whole, not {"total": 0, ...}: 0 would claim the host policy discarded nothing.
    assert discovery["rejected_by_host_policy"] is None
    assert discovery["payload"] == {
        "pages_with_payload": None,
        "chunks": None,
        "decoded_chars": None,
    }


def test_the_written_reconstruction_keeps_discovery_null_on_disk(dead_run):
    _, written = recover(dead_run)
    on_disk = json.loads(written.read_text(encoding="utf-8"))
    assert on_disk["discovery"]["links_followed"] is None
    assert on_disk["discovery"]["links_found"]["total"] is None
