"""Memory hardening: the response size cap, the disk-backed frontier (JOBDIR) and resumable crawls.

Honest framing, repeated from the code: this is hardening against an UNBOUNDED exposure (a 1 GB
default response cap, a frontier held in RAM), not the fix for a diagnosed leak.

Offline like the rest of the crawler tests: the autouse guard refuses sockets in this process, and
the end-to-end crawls run in a subprocess (tests/crawl_harness.py) against a fake in-memory site
whose download handler raises exactly what Scrapy's real HTTP handler raises for an oversize body.
"""

import gzip
import json
import os
import pickle
import socket
import subprocess
import sys
import time
import warnings
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from scrapy.downloadermiddlewares.httpcompression import HttpCompressionMiddleware
from scrapy.exceptions import DownloadCancelledError, IgnoreRequest
from scrapy.http import HtmlResponse, Request, Response
from scrapy.settings import Settings
from scrapy.squeues import PickleLifoDiskQueue
from scrapy.utils._download_handlers import get_maxsize_msg
from scrapy.utils.request import request_from_dict
from twisted.python.failure import Failure

os.environ.setdefault("CRAWLER_CONTACT", "test@example.com")

from crawler import jobdir
from crawler.crawl_report import COVERAGE_FILENAME, CoverageTracker, oversize_from_exception
from crawler.jobdir import (
    FINISHED,
    INTERRUPTED,
    JOB_FILENAME,
    QUEUE_STATE_FILE,
    RUNNING,
    JobDirError,
    mark_status,
    resume_job,
    start_new_job,
)
from crawler.recover_coverage import UNKNOWN_FIELDS, reconstruct
from crawler.site_config import (
    BYTES_PER_MB,
    DEFAULT_DOWNLOAD_MAXSIZE_MB,
    DEFAULT_DOWNLOAD_WARNSIZE_MB,
    CrawlConfigError,
    crawl_config_from_dict,
    known_domains,
    load_crawl_config,
)
from crawler.spiders.gov_site import GovSiteSpider, apply_site_settings

REPO = Path(__file__).resolve().parent.parent
MIB = BYTES_PER_MB
DOMAIN = "dotm.gov.np"


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("test tried to open a network connection")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)


# --- the size cap: configuration ------------------------------------------------------------


def test_the_cap_is_64_mib_and_the_warning_16_mib_for_every_site():
    # CHOSEN, NOT MEASURED: headroom over the largest file ever fetched (35.9 MB).
    assert (DEFAULT_DOWNLOAD_MAXSIZE_MB, DEFAULT_DOWNLOAD_WARNSIZE_MB) == (64, 16)
    assert DEFAULT_DOWNLOAD_MAXSIZE_MB * MIB > 36 * 1000 * 1000  # above what we have seen
    for domain in known_domains():
        config = load_crawl_config(domain)
        assert (config.download_maxsize_mb, config.download_warnsize_mb) == (64, 16), domain


def test_scrapys_global_settings_carry_the_cap_not_its_1_gb_default():
    from crawler import settings as project_settings

    assert project_settings.DOWNLOAD_MAXSIZE == 64 * MIB
    assert project_settings.DOWNLOAD_WARNSIZE == 16 * MIB
    assert project_settings.DOWNLOAD_MAXSIZE != 1024 * MIB  # Scrapy's own default: effectively none


def test_a_site_can_override_the_cap_and_it_reaches_scrapy_settings():
    config = crawl_config_from_dict(
        "a.gov.np",
        {"host": "a.gov.np", "download_maxsize_mb": 100, "download_warnsize_mb": 40},
    )
    settings = Settings({"DOWNLOAD_MAXSIZE": 64 * MIB})
    apply_site_settings(settings, config)
    assert settings.getint("DOWNLOAD_MAXSIZE") == 100 * MIB
    assert settings.getint("DOWNLOAD_WARNSIZE") == 40 * MIB


@pytest.mark.parametrize("bad", [0, -1, "64", True, 1.5, None])
def test_a_bad_cap_is_rejected_and_zero_cannot_switch_it_off(bad):
    for key in ("download_maxsize_mb", "download_warnsize_mb"):
        with pytest.raises(CrawlConfigError) as info:
            crawl_config_from_dict("a.gov.np", {"host": "a.gov.np", key: bad})
        assert key in str(info.value)


def test_a_warning_size_above_the_cap_is_rejected():
    with pytest.raises(CrawlConfigError) as info:
        crawl_config_from_dict(
            "a.gov.np",
            {"host": "a.gov.np", "download_maxsize_mb": 10, "download_warnsize_mb": 20},
        )
    assert "could never fire" in str(info.value)


# --- the size cap: recognising Scrapy's refusal ---------------------------------------------


def test_scrapys_own_oversize_messages_are_recognised():
    # Built with Scrapy's OWN function, so a Scrapy upgrade that rewords the message turns this
    # red instead of making oversize files vanish into anonymous "DownloadCancelledError"s.
    request = Request("https://a.gov.np/big.pdf")
    declared = DownloadCancelledError(get_maxsize_msg(200 * MIB, 64 * MIB, request, expected=True))
    streamed = DownloadCancelledError(
        get_maxsize_msg(64 * MIB + 8, 64 * MIB, request, expected=False)
    )
    assert oversize_from_exception(declared) == (200 * MIB, "declared_content_length")
    assert oversize_from_exception(streamed) == (64 * MIB + 8, "received_before_abort")


def test_scrapys_own_decompression_refusal_is_recognised():
    # A small compressed body that inflates past the cap, run through the REAL middleware.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # Scrapy deprecates building it without a crawler
        middleware = HttpCompressionMiddleware()
    middleware._max_size = 1000
    request = Request("https://a.gov.np/x.pdf")
    response = Response(
        request.url,
        body=gzip.compress(b"\0" * 100_000),
        headers={"Content-Encoding": "gzip"},
        request=request,
    )
    with pytest.raises(IgnoreRequest) as info:
        middleware.process_response(request, response)
    size, meaning = oversize_from_exception(info.value)
    assert meaning == "decompressed_before_abort" and size > 1000


def test_other_cancelled_downloads_and_ignored_requests_are_not_mislabelled_as_oversize():
    assert oversize_from_exception(DownloadCancelledError("timed out")) is None
    assert oversize_from_exception(IgnoreRequest("Forbidden by robots.txt")) is None
    assert oversize_from_exception(TimeoutError("slow")) is None


# --- the size cap: it must be RECORDED, not silently absent ---------------------------------


def failure_for(exc, url):
    failure = Failure(exc)
    failure.request = Request(url)
    return failure


def oversize_error(size=200 * MIB, expected=True):
    return DownloadCancelledError(
        get_maxsize_msg(size, 64 * MIB, Request("https://a.gov.np/x"), expected=expected)
    )


def test_an_oversize_response_is_recorded_in_the_report_and_not_counted_as_a_failure():
    spider = GovSiteSpider(domain=DOMAIN)
    spider.on_error(failure_for(oversize_error(), "https://dotm.gov.np/fee-schedule.pdf"))
    assert spider.failed_urls == [] and spider.coverage.failures_by_reason == {}
    report = spider.coverage.build_report("finished")
    assert report["oversize"]["total"] == 1
    assert report["oversize"]["limit_bytes"] == 64 * MIB
    assert report["oversize"]["sample"] == [
        {
            "url": "https://dotm.gov.np/fee-schedule.pdf",
            "bytes": 200 * MIB,
            "bytes_are": "declared_content_length",
        }
    ]
    assert report["failures"]["total"] == 0
    assert "known gap" in report["schema_notes"]["oversize"]


def test_the_oversize_sample_is_bounded_but_the_count_is_not():
    tracker = CoverageTracker(domain="a", host="a", max_requests=1, config={})
    for number in range(500):
        tracker.record_oversize(
            f"https://a.gov.np/{number}.pdf", 70 * MIB, "declared_content_length"
        )
    report = tracker.build_report("finished")
    assert report["oversize"]["total"] == 500
    assert len(report["oversize"]["sample"]) <= 10


def test_an_oversize_refusal_reaches_a_snapshot_so_a_killed_run_still_shows_it(tmp_path):
    tracker = CoverageTracker(domain="a", host="a", max_requests=1, config={}, run_dir=tmp_path)
    tracker.record_oversize("https://a.gov.np/big.pdf", 90 * MIB, "declared_content_length")
    data = json.loads((tmp_path / COVERAGE_FILENAME).read_text(encoding="utf-8"))
    assert data["in_progress"] is True and data["oversize"]["total"] == 1


def test_a_reconstructed_report_says_oversize_is_unknown_not_zero(tmp_path):
    run = tmp_path / "a.gov.np" / "2026-10-13T000000Z"
    run.mkdir(parents=True)
    (run / "manifest.jsonl").write_text("", encoding="utf-8")
    report = reconstruct(run)
    assert report["oversize"] == {"total": None, "limit_bytes": None, "sample": None}
    assert report["resume"] is None
    assert {"oversize.total", "oversize.sample", "resume"} <= set(UNKNOWN_FIELDS)


# --- running a real crawl in a subprocess ---------------------------------------------------


def run_harness(tmp_path, mode, resume=None):
    command = [sys.executable, str(REPO / "tests" / "crawl_harness.py"), str(tmp_path), mode]
    if resume:
        command.append(resume)
    return subprocess.run(
        command,
        check=False,  # each test asserts the return code it expects
        cwd=REPO,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )


def facts(done):
    """The key=value lines the harness prints at the end."""
    pairs = (line.split("=", 1) for line in done.stdout.splitlines() if "=" in line)
    return {key: value for key, value in pairs}


def run_dirs(tmp_path):
    return sorted((tmp_path / "fixture-site.example").glob("*"))


def read_report(run_dir, name=COVERAGE_FILENAME):
    return json.loads((run_dir / name).read_text(encoding="utf-8"))


def read_manifest(run_dir):
    lines = (run_dir / "manifest.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def test_a_crawl_that_meets_oversize_files_records_them_and_still_closes_cleanly(tmp_path):
    done = run_harness(tmp_path, "oversize")
    assert done.returncode == 0 and "Traceback" not in done.stderr, done.stderr[-1500:]
    [run] = run_dirs(tmp_path)
    report = read_report(run)
    # The cap that reached Scrapy is the configured one (64 MiB), not its 1 GB default.
    assert facts(done)["download_maxsize"] == str(64 * MIB)
    assert facts(done)["download_warnsize"] == str(16 * MIB)
    # Both refusals are in the report with their sizes, and say what the number means.
    assert report["oversize"]["total"] == 2
    by_url = {entry["url"]: entry for entry in report["oversize"]["sample"]}
    big = by_url["https://fixture-site.example/big.pdf"]
    huge = by_url["https://fixture-site.example/huge.pdf"]
    assert (big["bytes"], big["bytes_are"]) == (200 * MIB, "declared_content_length")
    assert huge["bytes"] > 64 * MIB and huge["bytes_are"] == "received_before_abort"
    # A known gap, not a failure and not a verdict change.
    assert report["failures"]["total"] == 0
    assert report["stopped_because"] == "nothing_left_to_fetch"
    assert "SIZE CAP HIT" in done.stderr
    # They are NOT in the manifest (nothing was stored), but the normal page still was.
    urls = {row["url"] for row in read_manifest(run)}
    assert "https://fixture-site.example/p1" in urls
    assert not urls & set(by_url)


# --- pickling: every queued request must survive the disk queue ---------------------------


def representative_requests(spider):
    """Requests built by the spider's own parse(), with the meta Scrapy's middlewares add on top."""
    html = (
        "<html><body>"
        '<a href="/services">Services</a>'
        '<a href="/charter.pdf">Citizen charter</a>'
        '<iframe src="https://dotm.gov.np/embedded.pdf"></iframe>'
        '<a href="/gallery.jpg">photo</a>'
        "</body></html>"
    )
    url = "https://dotm.gov.np/"
    response = HtmlResponse(url, body=html.encode(), encoding="utf-8", request=Request(url))
    requests = [*spider.seed_requests(), *spider.parse(response)]
    requests = [r for r in requests if isinstance(r, Request)]
    sitemap = HtmlResponse(
        "https://dotm.gov.np/sitemap.xml",
        body=b"<urlset><url><loc>https://dotm.gov.np/a</loc></url></urlset>",
        encoding="utf-8",
        request=Request("https://dotm.gov.np/sitemap.xml"),
    )
    requests += list(spider.parse_sitemap(sitemap))
    requests = [r for r in requests if isinstance(r, Request)]  # parse*() also yield the item
    for request in requests:
        # What Scrapy itself puts in meta by the time a request is queued or re-queued.
        request.meta.update(
            depth=2,
            download_timeout=30.0,
            download_slot="dotm.gov.np",
            download_latency=0.4,
            redirect_urls=["https://dotm.gov.np/old"],
            redirect_reasons=[301],
            redirect_ttl=18,
            retry_times=1,
            content_encoding="gzip",
        )
    return requests


def test_every_kind_of_request_the_spider_queues_survives_a_pickle_round_trip():
    spider = GovSiteSpider(domain=DOMAIN)
    requests = representative_requests(spider)
    assert len(requests) >= 6  # seeds, sitemap seed, anchors, the iframe and the document
    for original in requests:
        # to_dict is what Scrapy's disk queue stores; it insists callbacks are spider methods.
        wire = pickle.dumps(original.to_dict(spider=spider), protocol=4)
        restored = request_from_dict(pickle.loads(wire), spider=spider)
        assert restored.url == original.url
        assert restored.priority == original.priority
        assert restored.callback == original.callback and restored.errback == original.errback
        assert restored.meta == original.meta, original.url


def test_requests_go_through_scrapys_real_pickling_disk_queue(tmp_path):
    spider = GovSiteSpider(domain=DOMAIN)
    requests = representative_requests(spider)
    key = str(tmp_path / "q")
    queue = PickleLifoDiskQueue.from_crawler(SimpleNamespace(spider=spider), key)
    for request in requests:
        queue.push(request)  # raises ValueError if anything in the request is not picklable
    queue.close()
    reopened = PickleLifoDiskQueue.from_crawler(SimpleNamespace(spider=spider), key)
    popped = []
    while (request := reopened.pop()) is not None:
        popped.append(request)
    assert sorted(r.url for r in popped) == sorted(r.url for r in requests)
    # The same URL can be queued twice with different meta (an anchor and a document link to the
    # same PDF), so compare the whole (url, meta) pairs rather than keying on the URL.
    assert sorted(repr((r.url, sorted(r.meta.items()))) for r in popped) == sorted(
        repr((r.url, sorted(r.meta.items()))) for r in requests
    )


def test_an_unpicklable_meta_value_is_caught_by_the_same_probe(tmp_path):
    # Proves the two tests above can actually fail: Scrapy rejects a lambda in meta.
    spider = GovSiteSpider(domain=DOMAIN)
    request = Request("https://dotm.gov.np/x", callback=spider.parse, meta={"hook": lambda: 1})
    queue = PickleLifoDiskQueue.from_crawler(SimpleNamespace(spider=spider), str(tmp_path / "q"))
    with pytest.raises(ValueError):
        queue.push(request)
    queue.close()


def test_a_real_crawl_queues_every_request_on_disk_with_none_left_unpicklable(tmp_path):
    done = run_harness(tmp_path, "many")
    assert done.returncode == 0, done.stderr[-1500:]
    info = facts(done)
    assert int(info["enqueued_disk"]) > 0
    assert info["enqueued_memory"] == "0" and info["unserializable"] == "0"
    assert (Path(info["jobdir"]) / "requests.queue").is_dir()


# --- a fresh run never inherits an old JOBDIR -----------------------------------------------


NOW = datetime(2026, 10, 13, 6, 41, 31, tzinfo=UTC)


def test_a_fresh_job_is_a_new_empty_directory_marked_running(tmp_path):
    job = start_new_job(DOMAIN, NOW, tmp_path)
    assert job.path == tmp_path / DOMAIN / "2026-10-13T064131Z" and not job.resumed
    assert [p.name for p in job.path.iterdir()] == [JOB_FILENAME]  # nothing for Scrapy to resume
    assert json.loads((job.path / JOB_FILENAME).read_text(encoding="utf-8"))["status"] == RUNNING


def test_a_fresh_job_refuses_a_directory_that_already_exists(tmp_path):
    first = start_new_job(DOMAIN, NOW, tmp_path)
    (first.path / "requests.seen").write_text("old fingerprint\n", encoding="utf-8")
    with pytest.raises(JobDirError) as info:
        start_new_job(DOMAIN, NOW, tmp_path)  # same second: would resume the old state
    assert "not reusing it" in str(info.value).lower()
    # The old state is untouched, and the next second gets a different, empty directory.
    assert (first.path / "requests.seen").read_text(encoding="utf-8") == "old fingerprint\n"
    later = start_new_job(DOMAIN, datetime(2026, 10, 13, 6, 41, 32, tzinfo=UTC), tmp_path)
    assert later.path != first.path and not (later.path / "requests.seen").exists()


def test_two_runs_of_the_same_domain_do_not_share_or_blend_state(tmp_path):
    # End to end. Run 1 stops early and leaves an unfinished frontier; run 2 is started WITHOUT
    # resume and must be a complete crawl of its own, not a continuation of run 1.
    first = run_harness(tmp_path, "resumable")
    assert "finish_reason=closespider_pagecount" in first.stdout, first.stderr[-1500:]
    time.sleep(1.2)  # run directories are named to the second
    second = run_harness(tmp_path, "resumable")
    assert "finish_reason=closespider_pagecount" in second.stdout
    one, two = run_dirs(tmp_path)
    assert facts(first)["jobdir"] != facts(second)["jobdir"]
    # Had run 2 inherited run 1's "already seen" set, the homepage seed would have been filtered
    # and never fetched. It was fetched, and its manifest holds only its own run's pages.
    rows = read_manifest(two)
    assert "https://fixture-site.example/" in {row["url"] for row in rows}
    assert len(rows) == len({row["url"] for row in rows})
    assert one != two and read_report(two)["resume"] is None


def test_a_spider_refuses_a_jobdir_set_from_outside(tmp_path, monkeypatch):
    monkeypatch.setenv("SARAL_RAW_DIR", str(tmp_path / "raw"))
    monkeypatch.setenv("SARAL_STATE_DIR", str(tmp_path / "state"))
    spider = GovSiteSpider(domain=DOMAIN)
    with pytest.raises(JobDirError) as info:
        spider._begin_job(Settings({"JOBDIR": str(tmp_path / "somewhere")}))
    assert "resume=" in str(info.value)
    assert not (tmp_path / "state").exists()  # refused before anything was created


def test_a_fresh_spider_gets_its_own_jobdir_and_names_the_raw_run_after_it(tmp_path, monkeypatch):
    monkeypatch.setenv("SARAL_RAW_DIR", str(tmp_path / "raw"))
    monkeypatch.setenv("SARAL_STATE_DIR", str(tmp_path / "state"))
    spider = GovSiteSpider(domain=DOMAIN)
    settings = Settings()
    spider._begin_job(settings)
    assert Path(settings["JOBDIR"]) == tmp_path / "state" / DOMAIN / spider.run_name
    # Outside data/raw/<domain>/<run>, which steps 006-010b read as a contract.
    assert (tmp_path / "raw") not in Path(settings["JOBDIR"]).parents


# --- resuming is explicit, and verified -----------------------------------------------------


def interrupted_run(tmp_path, domain=DOMAIN, status=INTERRUPTED, queue=True, manifest=True):
    """A realistic saved job plus its raw run, as a graceful stop leaves them."""
    state, raw = tmp_path / "state", tmp_path / "raw"
    job = start_new_job(domain, NOW, state)
    mark_status(job, status)
    if queue:
        (job.path / QUEUE_STATE_FILE).parent.mkdir(parents=True, exist_ok=True)
        (job.path / QUEUE_STATE_FILE).write_text("[]", encoding="utf-8")
    raw_run = raw / domain / job.run_name
    raw_run.mkdir(parents=True)
    if manifest:
        rows = [
            {"url": f"https://{domain}/", "discovered_via": "seed"},
            {"url": f"https://{domain}/a", "discovered_via": "anchor"},
        ]
        text = "".join(json.dumps(row) + "\n" for row in rows)
        (raw_run / "manifest.jsonl").write_text(text, encoding="utf-8", newline="\n")
        (raw_run / COVERAGE_FILENAME).write_text('{"in_progress": false}\n', encoding="utf-8")
    return job, state, raw


def status_of(job):
    return json.loads((job.path / JOB_FILENAME).read_text(encoding="utf-8"))["status"]


def test_an_interrupted_run_can_be_resumed_for_the_same_domain(tmp_path):
    job, state, raw = interrupted_run(tmp_path)
    resumed = resume_job(DOMAIN, job.run_name, state, raw)
    assert resumed.resumed and resumed.segment == 2 and resumed.path == job.path
    assert status_of(job) == RUNNING  # a second resume of the same job is refused until it closes


def test_resuming_a_run_under_a_different_domain_is_refused_loudly(tmp_path):
    job, state, raw = interrupted_run(tmp_path, domain="moha.gov.np")
    with pytest.raises(JobDirError) as info:
        resume_job("ird.gov.np", job.run_name, state, raw)
    message = str(info.value)
    assert "moha.gov.np" in message and "ird.gov.np" in message
    assert "mix two sites" in message
    assert status_of(job) == INTERRUPTED  # a refusal changes nothing


def test_a_job_record_that_names_another_domain_is_refused(tmp_path):
    job, state, raw = interrupted_run(tmp_path)
    record = json.loads((job.path / JOB_FILENAME).read_text(encoding="utf-8"))
    record["domain"] = "moha.gov.np"  # as if the folder had been moved or edited by hand
    (job.path / JOB_FILENAME).write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(JobDirError) as info:
        resume_job(DOMAIN, job.run_name, state, raw)
    assert "Refusing" in str(info.value)


@pytest.mark.parametrize(
    "name", ["..", "..\\other", "latest", "2026-10-13", "2026-10-13T06:41:31Z"]
)
def test_a_run_name_that_is_not_a_run_name_is_refused(tmp_path, name):
    with pytest.raises(JobDirError) as info:
        resume_job(DOMAIN, name, tmp_path / "state", tmp_path / "raw")
    assert "not a run name" in str(info.value)


def test_resuming_a_run_that_does_not_exist_is_refused(tmp_path):
    with pytest.raises(JobDirError) as info:
        resume_job(DOMAIN, "2026-10-13T000000Z", tmp_path / "state", tmp_path / "raw")
    assert "No saved crawl state" in str(info.value)


def test_a_finished_run_is_not_resumable(tmp_path):
    job, state, raw = interrupted_run(tmp_path, status=FINISHED)
    with pytest.raises(JobDirError) as info:
        resume_job(DOMAIN, job.run_name, state, raw)
    assert "already finished" in str(info.value)


def test_a_run_still_marked_running_is_refused_because_it_was_killed_or_is_still_going(tmp_path):
    job, state, raw = interrupted_run(tmp_path, status=RUNNING)
    with pytest.raises(JobDirError) as info:
        resume_job(DOMAIN, job.run_name, state, raw)
    message = str(info.value)
    assert "STILL RUNNING" in message and "only on a clean close" in message
    assert status_of(job) == RUNNING


def test_an_interrupted_run_whose_queue_was_not_saved_is_refused(tmp_path):
    job, state, raw = interrupted_run(tmp_path, queue=False)
    with pytest.raises(JobDirError) as info:
        resume_job(DOMAIN, job.run_name, state, raw)
    assert "queue was not saved" in str(info.value)


def test_a_resume_with_no_raw_run_to_continue_is_refused(tmp_path):
    job, state, raw = interrupted_run(tmp_path, manifest=False)
    with pytest.raises(JobDirError) as info:
        resume_job(DOMAIN, job.run_name, state, raw)
    assert "no raw run to continue" in str(info.value)
    assert status_of(job) == INTERRUPTED


def test_a_resumed_spider_keeps_the_old_report_and_carries_the_baselines(tmp_path, monkeypatch):
    job, state, raw = interrupted_run(tmp_path)
    monkeypatch.setenv("SARAL_RAW_DIR", str(raw))
    monkeypatch.setenv("SARAL_STATE_DIR", str(state))
    spider = GovSiteSpider(domain=DOMAIN, resume=job.run_name)
    settings = Settings()
    spider._begin_job(settings)
    raw_run = raw / DOMAIN / job.run_name
    assert spider.run_name == job.run_name and Path(settings["JOBDIR"]) == job.path
    # The earlier report is kept, not overwritten; this process starts a new coverage.json.
    assert not (raw_run / COVERAGE_FILENAME).exists()
    assert (raw_run / "coverage.segment-1.json").read_text(encoding="utf-8").strip() == (
        '{"in_progress": false}'
    )
    resume = spider.coverage.resume
    assert resume["segment"] == 2 and resume["previous_reports"] == ["coverage.segment-1.json"]
    # The seeds were answered by the earlier process: the resumed one must not read as an outage.
    assert spider.coverage.seeds_answered == 1
    report = spider.coverage.build_report("finished")
    assert report["outage"] is False and report["resume"]["manifest_rows_before"] == 2


def test_the_budget_already_spent_before_a_resume_counts_against_the_budget():
    tracker = CoverageTracker(
        domain="a", host="a", max_requests=5, config={}, budget_carried_over=3
    )
    admitted = sum(tracker.admit(f"https://a.gov.np/p{i}", {}) for i in range(10))
    assert admitted == 2  # not another full budget of 5


def test_closing_records_how_the_process_ended_for_the_next_resume(tmp_path, monkeypatch):
    monkeypatch.setenv("SARAL_RAW_DIR", str(tmp_path / "raw"))
    monkeypatch.setenv("SARAL_STATE_DIR", str(tmp_path / "state"))
    for reason, expected in (("finished", FINISHED), ("shutdown", INTERRUPTED)):
        spider = GovSiteSpider(domain=DOMAIN)
        spider._begin_job(Settings())
        spider.closed(reason)
        assert status_of(spider.job) == expected, reason
        time.sleep(1.1)  # the next job's directory is named to the second


# --- end to end: stop cleanly, then resume into the same run --------------------------------


def test_a_gracefully_stopped_crawl_resumes_into_the_same_run_and_completes(tmp_path):
    first = run_harness(tmp_path, "resumable")
    assert "finish_reason=closespider_pagecount" in first.stdout, first.stderr[-1500:]
    [run] = run_dirs(tmp_path)
    before = read_manifest(run)
    assert 0 < len(before) < 11  # stopped part-way: the site has a homepage and 10 pages
    assert read_report(run)["stopped_because"] == "interrupted"
    job_record = json.loads(
        (tmp_path / "_state" / "fixture-site.example" / run.name / JOB_FILENAME).read_text(
            encoding="utf-8"
        )
    )
    assert job_record["status"] == INTERRUPTED

    second = run_harness(tmp_path, "resumable", resume=run.name)
    assert second.returncode == 0 and "finish_reason=finished" in second.stdout, second.stderr[
        -2500:
    ]
    assert "Traceback" not in second.stderr
    assert run_dirs(tmp_path) == [run]  # same raw run: no second directory, no blend of two

    # The manifest is the whole run: every page once, each with the per-record fetched_at 010b needs.
    rows = read_manifest(run)
    urls = [row["url"] for row in rows]
    assert len(urls) == len(set(urls)) == 11
    assert urls[: len(before)] == [row["url"] for row in before]
    assert all(row["fetched_at"] for row in rows)
    assert all((run / row["stored_file"]).is_file() for row in rows)

    # The coverage report says it is a segment, and the earlier one is kept.
    report = read_report(run)
    assert report["resume"]["segment"] == 2
    assert report["resume"]["previous_reports"] == ["coverage.segment-1.json"]
    assert read_report(run, "coverage.segment-1.json")["stopped_because"] == "interrupted"
    assert report["outage"] is False and report["stopped_because"] == "nothing_left_to_fetch"
    assert report["pages_fetched"] == 11 - len(before)  # this process only; the manifest is the sum
    assert facts(second)["unserializable"] == "0"
    # And it is now finished: a third attempt to resume is refused.
    job_path = tmp_path / "_state" / "fixture-site.example" / run.name
    assert json.loads((job_path / JOB_FILENAME).read_text(encoding="utf-8"))["status"] == FINISHED


# --- a hard kill is NOT resumable, and we say so --------------------------------------------


def test_a_killed_crawl_leaves_a_job_that_a_resume_refuses(tmp_path):
    out = (tmp_path / "out.txt").open("w", encoding="utf-8")
    proc = subprocess.Popen(
        [sys.executable, str(REPO / "tests" / "crawl_harness.py"), str(tmp_path / "raw"), "hang"],
        cwd=REPO,
        stdout=out,
        stderr=subprocess.STDOUT,
    )
    try:
        deadline = time.monotonic() + 60
        report = None
        while time.monotonic() < deadline and report is None:
            assert proc.poll() is None, "the crawl ended on its own; the test needs it stuck"
            for run in (tmp_path / "raw" / "fixture-site.example").glob("*"):
                try:
                    data = read_report(run)
                except (OSError, ValueError):
                    continue
                if data["pages_fetched"] >= 3:
                    report = run
            time.sleep(0.2)
        assert report is not None, "no snapshot appeared in time"
        proc.kill()  # TerminateProcess: spider.closed() and Scrapy's queue save never run
        proc.wait(timeout=30)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=30)
        out.close()

    state = tmp_path / "raw" / "_state"
    # Scrapy writes the file that names its queue buckets only on a clean close: it is absent.
    assert not (state / "fixture-site.example" / report.name / QUEUE_STATE_FILE).exists()
    with pytest.raises(JobDirError) as info:
        resume_job("fixture-site.example", report.name, state, tmp_path / "raw")
    assert "STILL RUNNING" in str(info.value)


def test_the_module_documents_that_only_a_clean_close_is_resumable():
    # The limitation is a headline finding; keep it from being quietly edited away.
    assert "hard kill" in jobdir.__doc__ and "NOT recoverable" in jobdir.__doc__
