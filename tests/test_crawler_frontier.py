"""Rebuilding the frontier of a hard-killed crawl, and continuing it into the same raw run.

Offline like the rest of the crawler tests: the autouse guard refuses sockets in this process, and
the end-to-end crawl runs in a subprocess (tests/crawl_harness.py) against a fake in-memory site.

What these tests protect: a reconstructed resume must (1) fetch nothing that is already stored,
(2) never be mistaken for a graceful resume in coverage.json, and (3) leave jobdir's refusal to
resume a killed Scrapy job exactly as strict as before.
"""

import hashlib
import json
import os
import socket
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest
from scrapy.dupefilters import RFPDupeFilter
from scrapy.http import Request
from scrapy.settings import Settings

os.environ.setdefault("CRAWLER_CONTACT", "test@example.com")

from crawler import frontier as frontier_module
from crawler import jobdir
from crawler.crawl_report import COVERAGE_FILENAME, CoverageTracker
from crawler.frontier import FrontierError, rebuild_frontier
from crawler.jobdir import (
    FINISHED,
    INTERRUPTED,
    JOB_FILENAME,
    MIN_IDLE_SECONDS,
    QUEUE_STATE_FILE,
    RUNNING,
    SEEN_FILE,
    JobDirError,
    begin_resumed_report,
    check_reconstructable,
    mark_status,
    reconstruct_job,
    resume_job,
    start_new_job,
)
from crawler.replay import url_key
from crawler.spiders.gov_site import GovSiteSpider

REPO = Path(__file__).resolve().parent.parent
# No sitemap and no extra seeds, so the only seed is the homepage and a test can say exactly which
# URLs are unfetched (dotm.gov.np would add an unfetched /sitemap.xml seed to every frontier).
DOMAIN = "moha.gov.np"
BASE = f"https://{DOMAIN}"
RUN = "2026-10-13T064131Z"


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("test tried to open a network connection")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)


# --- a stored run to rebuild from -----------------------------------------------------------


def page(path, links=(), via="anchor", depth=1, referer=None, **extra):
    """One manifest row plus the HTML body behind it (links are paths on the same host)."""
    html = f"<html><body>{path}" + "".join(f'<a href="{x}">x</a>' for x in links) + "</body></html>"
    return {
        "url": f"{BASE}{path}",
        "final_url": f"{BASE}{path}",
        "redirect_urls": [],
        "status": 200,
        "content_type": "text/html; charset=utf-8",
        "content_encoding": None,
        "depth": depth,
        "referer": referer,
        "title_hint": None,
        "discovered_via": via,
        "discovered_language": None,
        "fetched_at": "2026-10-13T06:41:31+00:00",
        "_html": html,
        **extra,
    }


def write_run(raw_run: Path, pages, torn_last_line=False, missing_body=()):
    """Write manifest.jsonl and the stored bodies, as a crawl leaves them."""
    raw_run.mkdir(parents=True)
    lines = []
    for entry in pages:
        row = dict(entry)
        body = row.pop("_html").encode("utf-8")
        name = f"{hashlib.sha256(body).hexdigest()}.html"
        if row["url"] not in missing_body:
            (raw_run / name).write_bytes(body)
        row["stored_file"] = name
        lines.append(json.dumps(row, ensure_ascii=False))
    text = "\n".join(lines) + "\n"
    if torn_last_line:
        text += '{"url": "https://moha.gov.np/torn", "final_ur'  # killed mid-write, no newline
    (raw_run / "manifest.jsonl").write_text(text, encoding="utf-8", newline="\n")


def home_and_a(**kw):
    """/ links to /a /b /c; /a (fetched) links back to / and on to /d. /b /c /d are unfetched."""
    return [
        page("/", ["/a", "/b", "/c"], via="seed", depth=0, **kw),
        page("/a", ["/", "/d"], depth=1, referer=f"{BASE}/"),
    ]


def spider():
    return GovSiteSpider(domain=DOMAIN)


# --- the rebuilt frontier: what it contains, and what it must never contain -----------------


def test_the_rebuilt_frontier_is_exactly_what_was_linked_but_not_fetched(tmp_path):
    write_run(tmp_path / "run", home_and_a())
    result = rebuild_frontier(spider(), tmp_path / "run")
    assert sorted(p.url for p in result.pending) == [f"{BASE}/b", f"{BASE}/c", f"{BASE}/d"]
    # Each carries what the live spider would have given it, so its manifest row looks normal.
    d = next(p for p in result.pending if p.url.endswith("/d"))
    assert d.callback == "parse" and d.fields["depth"] == 2
    assert d.fields["referer"] == f"{BASE}/a" and d.fields["discovered_via"] == "anchor"


def test_nothing_already_in_the_manifest_is_in_the_frontier(tmp_path):
    # THE guard against re-downloading. 759 pages fetched twice would be 759 pointless requests.
    pages = home_and_a()
    write_run(tmp_path / "run", pages)
    result = rebuild_frontier(spider(), tmp_path / "run")
    fetched = {url_key(row["url"]) for row in pages}
    assert fetched and not fetched & {url_key(p.url) for p in result.pending}
    assert set(result.seen_keys) == fetched  # and every one of them is pre-loaded as "seen"
    assert not any(p.url in (f"{BASE}/", f"{BASE}/a") for p in result.pending)


def test_a_redirect_hop_and_its_target_both_count_as_fetched(tmp_path):
    # /old redirected to /new. Both went through Scrapy's duplicate filter, so a later link to
    # either must not queue a second fetch.
    moved = page("/old", depth=1, final_url=f"{BASE}/new", redirect_urls=[f"{BASE}/old"])
    write_run(
        tmp_path / "run",
        [page("/", ["/old", "/new"], via="seed", depth=0), moved],
    )
    result = rebuild_frontier(spider(), tmp_path / "run")
    assert result.pending == []
    assert {url_key(f"{BASE}/old"), url_key(f"{BASE}/new")} <= set(result.seen_keys)


def test_a_torn_last_line_and_a_missing_body_are_counted_and_refetched_not_assumed(tmp_path):
    # A kill can leave half a manifest line. A row whose body is gone is not a stored page, so it
    # must NOT be marked seen: that would make the URL unfetchable forever.
    pages = [*home_and_a(), page("/b", depth=1, referer=f"{BASE}/")]
    write_run(tmp_path / "run", pages, torn_last_line=True, missing_body={f"{BASE}/b"})
    result = rebuild_frontier(spider(), tmp_path / "run")
    assert result.unreadable_lines == 1 and result.rows_unusable == 1
    assert f"{BASE}/b" in [p.url for p in result.pending]
    assert url_key(f"{BASE}/b") not in result.seen_keys


def test_the_depth_limit_still_applies_to_the_rebuild(tmp_path):
    write_run(
        tmp_path / "run",
        [page("/", via="seed", depth=0), page("/deep", ["/too-deep"], depth=15)],
    )
    result = rebuild_frontier(spider(), tmp_path / "run")
    assert result.pending == [] and result.dropped_by_depth == 1
    assert result.facts()["depth_limit_used"] == 15


def test_a_directory_with_no_manifest_is_refused(tmp_path):
    (tmp_path / "empty").mkdir()
    with pytest.raises(FrontierError):
        rebuild_frontier(spider(), tmp_path / "empty")


def test_rebuilding_writes_nothing_into_the_run_directory(tmp_path):
    write_run(tmp_path / "run", home_and_a())
    before = sorted((p.name, p.stat().st_mtime_ns) for p in (tmp_path / "run").iterdir())
    rebuild_frontier(spider(), tmp_path / "run")
    assert sorted((p.name, p.stat().st_mtime_ns) for p in (tmp_path / "run").iterdir()) == before


def test_the_preview_command_writes_nothing_in_the_run_and_refuses_to_write_inside_it(
    tmp_path, capsys
):
    write_run(tmp_path / "run", home_and_a())
    before = sorted(p.name for p in (tmp_path / "run").iterdir())
    assert frontier_module.main([DOMAIN, str(tmp_path / "run")]) == 0
    assert "3 URL(s) not yet fetched" in capsys.readouterr().out
    assert sorted(p.name for p in (tmp_path / "run").iterdir()) == before

    assert (
        frontier_module.main(
            [DOMAIN, str(tmp_path / "run"), "--out", str(tmp_path / "run" / "f.json")]
        )
        == 2
    )
    out = tmp_path / "seeds.json"
    assert frontier_module.main([DOMAIN, str(tmp_path / "run"), "--out", str(out)]) == 0
    assert len(json.loads(out.read_text(encoding="utf-8"))) == 3


# --- the new job directory: pre-seeded, and the old state is never reused -------------------

LONG_AGO = time.time() + 10 * MIN_IDLE_SECONDS  # "now", far enough on for the files to be idle


def dead_run(tmp_path, status=RUNNING, queue=False):
    """A raw run plus the Scrapy job state a hard kill leaves behind."""
    state, raw = tmp_path / "state", tmp_path / "raw"
    job = start_new_job(DOMAIN, datetime(2026, 10, 13, 6, 41, 31, tzinfo=UTC), state)
    mark_status(job, status)
    (job.path / "requests.seen").write_bytes(b"half-written junk from the dead process")
    if queue:
        (job.path / QUEUE_STATE_FILE).parent.mkdir(parents=True)
        (job.path / QUEUE_STATE_FILE).write_text("[]", encoding="utf-8")
    write_run(raw / DOMAIN / job.run_name, home_and_a())
    return job, state, raw


def test_a_new_jobdir_preloads_the_fetched_urls_into_scrapys_real_duplicate_filter(tmp_path):
    job, state, raw = dead_run(tmp_path)
    result = rebuild_frontier(spider(), raw / DOMAIN / job.run_name)
    new = reconstruct_job(DOMAIN, job.run_name, result.seen_keys, state, raw, now=LONG_AGO)
    # Loaded through Scrapy itself: if its file format ever changes this goes red rather than
    # the crawl quietly re-downloading everything.
    dupes = RFPDupeFilter(str(new.path))
    assert dupes.request_seen(Request(f"{BASE}/")) is True
    assert dupes.request_seen(Request(f"{BASE}/a")) is True
    assert dupes.request_seen(Request(f"{BASE}/b")) is False  # not fetched: must be allowed
    dupes.close("test")


def test_the_dead_state_is_moved_aside_never_reused_and_the_new_job_is_marked(tmp_path):
    job, state, raw = dead_run(tmp_path)
    new = reconstruct_job(DOMAIN, job.run_name, [], state, raw, now=LONG_AGO)
    assert new.path == job.path and new.resumed and new.reconstructed and new.segment == 2
    archived = state / DOMAIN / f"{job.run_name}.dead-1"
    # The dead process's half-written seen-set is in the archive, not in the live JOBDIR.
    assert archived.joinpath("requests.seen").read_bytes().startswith(b"half-written")
    assert (new.path / SEEN_FILE).read_bytes() == b""
    record = json.loads((new.path / JOB_FILENAME).read_text(encoding="utf-8"))
    assert record["status"] == RUNNING and record["reconstructed_frontier"] is True
    assert record["dead_state_moved_to"] == archived.name
    # A second reconstruction of a second death archives alongside, not over, the first.
    again = reconstruct_job(DOMAIN, job.run_name, [], state, raw, now=LONG_AGO)
    assert again.segment == 3 and (state / DOMAIN / f"{job.run_name}.dead-2").is_dir()


def test_a_run_that_may_still_be_running_is_not_reconstructed(tmp_path):
    # "running" describes a dead crawl and a live one alike. Fresh files mean it may be live.
    job, state, raw = dead_run(tmp_path)
    with pytest.raises(JobDirError) as info:
        reconstruct_job(DOMAIN, job.run_name, [], state, raw)  # real clock: files are seconds old
    assert "STILL BE RUNNING" in str(info.value)
    assert (state / DOMAIN / job.run_name / SEEN_FILE).read_bytes().startswith(b"half")  # untouched
    assert not list((state / DOMAIN).glob("*.dead-*"))


def test_a_run_that_stopped_cleanly_is_sent_to_resume_not_reconstruct(tmp_path):
    job, state, raw = dead_run(tmp_path, status=INTERRUPTED, queue=True)
    with pytest.raises(JobDirError) as info:
        reconstruct_job(DOMAIN, job.run_name, [], state, raw, now=LONG_AGO)
    assert f"-a resume={job.run_name}" in str(info.value)


def test_a_finished_run_has_nothing_to_reconstruct(tmp_path):
    job, state, raw = dead_run(tmp_path, status=FINISHED)
    with pytest.raises(JobDirError) as info:
        check_reconstructable(DOMAIN, job.run_name, state, raw, now=LONG_AGO)
    assert "finished cleanly" in str(info.value)


def test_reconstructing_works_when_the_crawl_state_was_already_deleted(tmp_path):
    # nepalpolice.gov.np is exactly this: it was crawled before JOBDIRs existed.
    job, state, raw = dead_run(tmp_path)
    import shutil

    shutil.rmtree(job.path)
    new = reconstruct_job(DOMAIN, job.run_name, [], state, raw, now=LONG_AGO)
    assert new.segment == 2 and new.reconstructed


@pytest.mark.parametrize("name", ["..", "latest", "2026-10-13", "..\\other"])
def test_a_bad_run_name_is_refused(tmp_path, name):
    with pytest.raises(JobDirError) as info:
        check_reconstructable(DOMAIN, name, tmp_path / "state", tmp_path / "raw", now=LONG_AGO)
    assert "not a run name" in str(info.value)


def test_a_run_of_another_site_or_with_no_pages_is_refused(tmp_path):
    job, state, raw = dead_run(tmp_path)
    with pytest.raises(JobDirError):
        check_reconstructable("ssf.gov.np", job.run_name, state, raw, now=LONG_AGO)


def test_the_existing_refusal_to_resume_a_killed_scrapy_job_is_unchanged(tmp_path):
    # Reconstruction is a different mechanism, not a loosening of this one.
    job, state, raw = dead_run(tmp_path, status=RUNNING)
    with pytest.raises(JobDirError) as info:
        resume_job(DOMAIN, job.run_name, state, raw)
    message = str(info.value)
    assert "STILL RUNNING" in message and "only on a clean close" in message
    assert "This refusal stands" in message and "FRESH crawl" in message
    assert json.loads((job.path / JOB_FILENAME).read_text(encoding="utf-8"))["status"] == RUNNING


# --- coverage.json: a reconstructed resume is not a graceful one ----------------------------

FACTS = {"urls_rebuilt": 3}


def resumed_tracker(tmp_path, facts):
    job, state, raw = dead_run(tmp_path)
    new = reconstruct_job(DOMAIN, job.run_name, [], state, raw, now=LONG_AGO)
    baseline = begin_resumed_report(raw / DOMAIN / job.run_name, new, facts)
    tracker = CoverageTracker(domain=DOMAIN, host=DOMAIN, max_requests=100, config={})
    tracker.seeds_answered = baseline["seeds_answered_before"]
    tracker.budget_carried_over = baseline["budget_carried_over"]
    tracker.links_followed = 1
    tracker.resume = baseline
    return tracker


def graceful_tracker(tmp_path):
    job, state, raw = dead_run(tmp_path, status=INTERRUPTED, queue=True)
    resumed = resume_job(DOMAIN, job.run_name, state, raw)
    baseline = begin_resumed_report(raw / DOMAIN / job.run_name, resumed)
    tracker = CoverageTracker(domain=DOMAIN, host=DOMAIN, max_requests=100, config={})
    tracker.seeds_answered = baseline["seeds_answered_before"]
    tracker.resume = baseline
    return tracker


def test_a_reconstructed_resume_is_distinguishable_from_a_graceful_one_in_coverage_json(tmp_path):
    rebuilt = resumed_tracker(tmp_path / "a", FACTS).build_report("finished")
    graceful = graceful_tracker(tmp_path / "b").build_report("finished")

    assert rebuilt["resume"]["kind"] == "reconstructed_frontier"
    assert rebuilt["resume"]["frontier_reconstructed"] is True
    assert rebuilt["resume"]["frontier"] == FACTS
    assert "RECONSTRUCTED (not recovered)" in rebuilt["resume"]["frontier_note"]
    assert rebuilt["stopped_because"] == "nothing_left_in_reconstructed_frontier"

    assert graceful["resume"]["kind"] == "graceful"
    assert graceful["resume"]["frontier_reconstructed"] is False
    assert "frontier" not in graceful["resume"]
    assert graceful["stopped_because"] == "nothing_left_to_fetch"  # its meaning is unchanged


def test_a_reconstructed_run_still_reports_budget_exhaustion_and_interruption(tmp_path):
    tracker = resumed_tracker(tmp_path, FACTS)
    assert tracker.build_report("shutdown")["stopped_because"] == "interrupted"
    tracker.refused_by_budget = 1
    assert tracker.build_report("finished")["stopped_because"] == "budget_exhausted"


def test_a_reconstructed_resume_is_charged_for_the_pages_already_stored(tmp_path):
    tracker = resumed_tracker(tmp_path, FACTS)
    assert tracker.budget_carried_over == 2  # the two rows in the manifest
    admitted = sum(tracker.admit(f"{BASE}/n{i}", {}) for i in range(500))
    assert admitted == 100 - 2  # not a second full budget


def test_the_previous_report_is_kept_as_a_segment(tmp_path):
    job, state, raw = dead_run(tmp_path)
    raw_run = raw / DOMAIN / job.run_name
    (raw_run / COVERAGE_FILENAME).write_text('{"in_progress": true}\n', encoding="utf-8")
    new = reconstruct_job(DOMAIN, job.run_name, [], state, raw, now=LONG_AGO)
    baseline = begin_resumed_report(raw_run, new, FACTS)
    assert baseline["previous_reports"] == ["coverage.segment-1.json"]
    assert not (raw_run / COVERAGE_FILENAME).exists()


# --- the spider: -a reconstruct_from= ---------------------------------------------------------


def test_the_spider_refuses_resume_and_reconstruct_together():
    with pytest.raises(JobDirError):
        GovSiteSpider(domain=DOMAIN, resume=RUN, reconstruct_from=RUN)


def test_the_spider_starts_from_the_rebuilt_frontier_with_its_metadata(tmp_path, monkeypatch):
    job, state, raw = dead_run(tmp_path)
    monkeypatch.setenv("SARAL_RAW_DIR", str(raw))
    monkeypatch.setenv("SARAL_STATE_DIR", str(state))
    monkeypatch.setattr(jobdir, "MIN_IDLE_SECONDS", 0)  # the fixture files were just written
    live = GovSiteSpider(domain=DOMAIN, reconstruct_from=job.run_name)
    settings = Settings()
    live._begin_job(settings)

    assert live.run_name == job.run_name and Path(settings["JOBDIR"]) == job.path
    assert sorted(r.url for r in live.frontier_requests()) == [
        f"{BASE}/b",
        f"{BASE}/c",
        f"{BASE}/d",
    ]
    d = next(r for r in live.frontier_requests() if r.url.endswith("/d"))
    assert d.meta["depth"] == 2 and d.meta["discovered_via"] == "anchor"
    assert d.headers.get("Referer") == f"{BASE}/a".encode()
    assert d.callback == live.parse
    assert live.coverage.resume["kind"] == "reconstructed_frontier"
    assert live.coverage.seeds_answered == 1  # the homepage was answered before the kill
    assert live.coverage.budget_carried_over == 2


# --- end to end: kill a real crawl, rebuild, finish into the same run ---------------------------


def harness(tmp_path, mode, *extra):
    return [sys.executable, str(REPO / "tests" / "crawl_harness.py"), str(tmp_path), mode, *extra]


def test_a_killed_crawl_is_continued_into_the_same_run_and_refetches_nothing(tmp_path):
    out = (tmp_path / "out.txt").open("w", encoding="utf-8")
    proc = subprocess.Popen(
        harness(tmp_path, "hang"), cwd=REPO, stdout=out, stderr=subprocess.STDOUT
    )
    try:
        deadline = time.monotonic() + 60
        run = None
        while time.monotonic() < deadline and run is None:
            assert proc.poll() is None, "the crawl ended on its own; the test needs it stuck"
            for candidate in (tmp_path / "fixture-site.example").glob("*"):
                manifest = candidate / "manifest.jsonl"
                if (
                    manifest.is_file()
                    and len(manifest.read_text(encoding="utf-8").splitlines()) >= 3
                ):
                    run = candidate
            time.sleep(0.2)
        assert run is not None, "the crawl never stored three pages"
        proc.kill()  # TerminateProcess: no clean close, so no saved queue
        proc.wait(timeout=30)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=30)
        out.close()
    stored_before = [
        json.loads(line)["url"] for line in (run / "manifest.jsonl").read_text("utf-8").splitlines()
    ]
    assert len(stored_before) == 3  # the homepage and two of its three pages
    state_dir = tmp_path / "_state" / "fixture-site.example"
    assert not (state_dir / run.name / QUEUE_STATE_FILE).exists()  # the queue really is gone

    # The files were written seconds ago; age them so the "may still be running" guard is satisfied
    # honestly (the process IS dead), rather than adding a switch that turns the guard off.
    old = time.time() - 2 * MIN_IDLE_SECONDS
    for name in ("manifest.jsonl", COVERAGE_FILENAME):
        if (run / name).is_file():
            os.utime(run / name, (old, old))

    done = subprocess.run(
        harness(tmp_path, "revive", run.name, "reconstruct"),
        cwd=REPO,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )
    assert done.returncode == 0 and "Traceback" not in done.stderr, done.stderr[-2500:]
    assert sorted((tmp_path / "fixture-site.example").glob("*")) == [run]  # one raw run, not two

    rows = [json.loads(x) for x in (run / "manifest.jsonl").read_text("utf-8").splitlines() if x]
    urls = [row["url"] for row in rows]
    # Four pages in the whole site; the three stored before the kill are in the manifest ONCE.
    # The pages link back to "/", so re-fetching the homepage would show up here as a duplicate.
    assert len(urls) == len(set(urls)) == 4
    assert urls[:3] == stored_before and all(row["fetched_at"] for row in rows)

    report = json.loads((run / COVERAGE_FILENAME).read_text("utf-8"))
    assert report["resume"]["kind"] == "reconstructed_frontier"
    assert report["resume"]["frontier"]["urls_rebuilt"] == 1
    assert report["stopped_because"] == "nothing_left_in_reconstructed_frontier"
    assert report["pages_fetched"] == 1 and report["requests"]["counted_against_budget"] == 1
    killed = json.loads((run / "coverage.segment-1.json").read_text("utf-8"))
    assert killed["in_progress"] is True  # the dead process's last snapshot, kept untouched
    assert (state_dir / f"{run.name}.dead-1").is_dir()
    record = json.loads((state_dir / run.name / JOB_FILENAME).read_text("utf-8"))
    assert record["status"] == FINISHED and record["segment"] == 2
