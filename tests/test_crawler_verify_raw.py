"""crawler.verify_raw: the integrity check for raw runs.

Every fixture is built by hand in tmp_path in the layout crawler/pipelines.py writes (body named by
its sha256, a sidecar beside it, one manifest line per URL). Nothing here reads data/ and nothing
touches the network.
"""

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from crawler.items import RawResponse
from crawler.pipelines import RawStorePipeline
from crawler.verify_raw import find_runs, main, verify_run

RUN = "2026-10-13T100000Z"


def make_run(
    tmp_path: Path,
    pages: int = 3,
    in_progress: bool | None = False,
    extension: str = ".html",
    name_length: int = 64,
) -> Path:
    """A clean run. in_progress=None writes no coverage.json at all."""
    run = tmp_path / "example.gov.np" / RUN
    run.mkdir(parents=True)
    lines = []
    for number in range(pages):
        body = f"<p>page {number} नेपाल</p>".encode()
        sha = hashlib.sha256(body).hexdigest()
        name = sha[:name_length] + extension
        row = {
            "url": f"https://example.gov.np/p{number}",
            "body_sha256": sha,
            "stored_file": name,
            "fetched_at": f"2026-10-13T10:00:0{number}+00:00",
            "status": 200,
            "duplicate": False,
        }
        (run / name).write_bytes(body)
        (run / f"{name}.json").write_text(json.dumps(row, indent=2), encoding="utf-8")
        lines.append(json.dumps(row, ensure_ascii=False))
    (run / "manifest.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    if in_progress is not None:
        (run / "coverage.json").write_text(json.dumps({"in_progress": in_progress}), "utf-8")
    return run


def manifest_bytes(run: Path) -> bytes:
    return (run / "manifest.jsonl").read_bytes()


def bodies(run: Path) -> list[Path]:
    return sorted(run.glob("*.html"))


def messages(report) -> str:
    return "\n".join(f.message for f in report.findings)


def snapshot(root: Path) -> dict[str, tuple[bytes, int]]:
    return {str(p): (p.read_bytes(), p.stat().st_mtime_ns) for p in root.rglob("*") if p.is_file()}


# --- clean ------------------------------------------------------------------------------------


def test_clean_run_passes_with_and_without_hashing(tmp_path):
    run = make_run(tmp_path)
    for full_hash in (False, True):
        report = verify_run(run, full_hash=full_hash)
        assert report.verdict == "CLEAN"
        assert report.findings == []
        assert (report.manifest.lines, report.manifest.parsed) == (3, 3)
        assert (report.sidecars_parsed, report.sidecars_unparsed, report.bodies) == (3, 0, 3)
    assert report.hashed == 3


def test_a_run_written_by_the_real_pipeline_is_clean(tmp_path, monkeypatch):
    # The verifier must agree with the real writer, not only with our hand-made fixtures.
    monkeypatch.setenv("SARAL_RAW_DIR", str(tmp_path))
    pipe = RawStorePipeline(domain="example.gov.np", now=datetime(2026, 10, 10, tzinfo=UTC))
    pipe.open_spider()
    for url, body in (("a", b"<p>one</p>"), ("b", b"<p>one</p>"), ("c", b"%PDF-1.4")):
        pipe.process_item(
            RawResponse(
                url=f"https://example.gov.np/{url}",
                final_url=f"https://example.gov.np/{url}",
                redirect_urls=[],
                status=200,
                content_type="application/pdf" if body.startswith(b"%PDF") else "text/html",
                content_encoding=None,
                language="ne",
                body=body,
                body_sha256=hashlib.sha256(body).hexdigest(),
                fetched_at="2026-10-10T00:00:00+00:00",
                depth=1,
                referer=None,
                etag=None,
                last_modified=None,
            )
        )
    pipe.close_spider()
    report = verify_run(pipe.run_dir, full_hash=True)
    assert report.verdict == "CLEAN", messages(report)
    assert report.manifest.lines == 3  # b is a duplicate row: three rows, two bodies
    assert report.bodies == 2


def test_manifest_with_windows_line_endings_is_clean(tmp_path):
    # The pipeline opens the manifest in text mode, so on Windows every line ends in \r\n.
    run = make_run(tmp_path)
    (run / "manifest.jsonl").write_bytes(manifest_bytes(run).replace(b"\n", b"\r\n"))
    assert verify_run(run).verdict == "CLEAN"


def test_a_json_body_is_not_mistaken_for_a_sidecar(tmp_path):
    # <sha>.json is a body of type application/json; <sha>.json.json is its sidecar.
    run = make_run(tmp_path, extension=".json")
    report = verify_run(run, full_hash=True)
    assert report.verdict == "CLEAN", messages(report)
    assert (report.bodies, report.sidecars_parsed) == (3, 3)


def test_a_legacy_run_named_by_a_16_character_hash_prefix_is_clean(tmp_path):
    # nepalpassport.gov.np/2026-10-10T085659Z was written before files were named by the full
    # hash. Reporting it as damaged would teach people to ignore the tool.
    run = make_run(tmp_path, name_length=16)
    report = verify_run(run, full_hash=True)
    assert report.verdict == "CLEAN", messages(report)
    assert (report.bodies, report.sidecars_parsed) == (3, 3)


def test_a_legacy_run_still_catches_changed_bytes_against_the_full_hash_in_the_manifest(tmp_path):
    run = make_run(tmp_path, name_length=16)
    victim = bodies(run)[0]
    victim.write_bytes(victim.read_bytes() + b"x")
    assert verify_run(run, full_hash=True).verdict == "DAMAGED"


def test_no_coverage_json_and_nothing_wrong_is_clean_with_a_note(tmp_path):
    report = verify_run(make_run(tmp_path, in_progress=None))
    assert report.verdict == "CLEAN"
    assert any("no coverage.json" in n for n in report.notes)


# --- mid-file damage --------------------------------------------------------------------------


def damage_second_line(run: Path) -> int:
    """Overwrite the middle of line 2 with the kind of garbage found in donidcr. Returns the
    byte offset where the garbage starts."""
    raw = manifest_bytes(run)
    at = raw.index(b"\n") + 1 + 20
    garbage = b"\x9c\x92\x00\x00\xfc"
    (run / "manifest.jsonl").write_bytes(raw[:at] + garbage + raw[at + len(garbage) :])
    return at


@pytest.mark.parametrize("in_progress", [False, True, None])
def test_garbage_before_the_last_line_is_damage_even_in_a_live_run(tmp_path, in_progress):
    run = make_run(tmp_path, in_progress=in_progress)
    at = damage_second_line(run)
    report = verify_run(run)
    scan = report.manifest
    assert report.verdict == "DAMAGED"
    assert (scan.lines, scan.parsed, scan.unparsed) == (3, 2, 1)
    assert scan.nul_bytes == 2
    assert scan.first_damage_offset == at  # the first bad byte, not the start of the line
    assert scan.first_damage_line == 2
    assert not scan.torn_tail
    assert "NUL" in messages(report)


def test_a_nul_only_line_is_damage(tmp_path):
    run = make_run(tmp_path)
    (run / "manifest.jsonl").write_bytes(manifest_bytes(run) + b"\0" * 40 + b"\n")
    report = verify_run(run)
    assert report.verdict == "DAMAGED"
    assert report.manifest.nul_bytes == 40


# --- torn last line ---------------------------------------------------------------------------


def tear_last_line(run: Path, keep: int = 30) -> None:
    raw = manifest_bytes(run).rstrip(b"\n")
    last = raw.rindex(b"\n") + 1
    (run / "manifest.jsonl").write_bytes(raw[: last + keep])  # no trailing newline


def test_torn_last_line_of_a_live_run_is_in_progress_not_damage(tmp_path):
    run = make_run(tmp_path, in_progress=True)
    tear_last_line(run)
    report = verify_run(run)
    assert report.verdict == "IN PROGRESS"
    assert report.manifest.torn_tail
    assert report.manifest.mid_file_bad == 0
    # The torn row's body and sidecar are already on disk: a response in flight, also not damage.
    assert all(f.severity == "unknown" for f in report.findings)


def test_torn_tail_cut_inside_a_multibyte_character_is_still_a_torn_tail(tmp_path):
    run = make_run(tmp_path, in_progress=True)
    raw = manifest_bytes(run) + '{"url": "न'.encode()[:-1]
    (run / "manifest.jsonl").write_bytes(raw)
    report = verify_run(run)
    assert report.manifest.torn_tail
    assert report.verdict == "IN PROGRESS"


def test_torn_last_line_of_a_finished_run_is_damage(tmp_path):
    run = make_run(tmp_path, in_progress=False)
    tear_last_line(run)
    assert verify_run(run).verdict == "DAMAGED"


def test_torn_last_line_with_no_coverage_is_unknown(tmp_path):
    run = make_run(tmp_path, in_progress=None)
    tear_last_line(run)
    assert verify_run(run).verdict == "UNKNOWN"


def test_a_whole_last_line_missing_only_its_newline_is_fine(tmp_path):
    run = make_run(tmp_path, in_progress=True)
    (run / "manifest.jsonl").write_bytes(manifest_bytes(run).rstrip(b"\n"))
    report = verify_run(run)
    assert report.manifest.parsed == 3 and not report.manifest.torn_tail
    assert report.verdict == "IN PROGRESS"


def test_garbage_in_the_last_line_is_not_excused_as_torn(tmp_path):
    run = make_run(tmp_path, in_progress=True)
    (run / "manifest.jsonl").write_bytes(manifest_bytes(run) + b'{"url": "x\x00\x00')
    assert verify_run(run).verdict == "DAMAGED"


# --- rows -------------------------------------------------------------------------------------


def rewrite_rows(run: Path, edit) -> None:
    rows = [json.loads(x) for x in manifest_bytes(run).decode().splitlines()]
    edit(rows)
    text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    (run / "manifest.jsonl").write_text(text, encoding="utf-8")


def test_row_without_fetched_at_is_damage(tmp_path):
    run = make_run(tmp_path)
    rewrite_rows(run, lambda rows: rows[0].pop("fetched_at"))
    report = verify_run(run)
    assert report.verdict == "DAMAGED"
    assert "missing or empty fetched_at" in messages(report)


def test_row_with_a_garbled_date_is_damage(tmp_path):
    run = make_run(tmp_path)
    rewrite_rows(run, lambda rows: rows[1].update(fetched_at="yesterday"))
    assert "fetched_at is not a date" in messages(verify_run(run))


@pytest.mark.parametrize("field", ["url", "body_sha256", "stored_file"])
def test_each_required_field_is_enforced(tmp_path, field):
    run = make_run(tmp_path)
    rewrite_rows(run, lambda rows: rows[0].update({field: None}))
    report = verify_run(run)
    assert report.verdict == "DAMAGED"
    assert f"missing or empty {field}" in messages(report)


def test_row_whose_hash_disagrees_with_its_stored_file_is_damage_without_hashing(tmp_path):
    run = make_run(tmp_path)
    rewrite_rows(run, lambda rows: rows[0].update(body_sha256="0" * 64))
    report = verify_run(run)  # no --hash needed: the file name IS the hash
    assert report.verdict == "DAMAGED"
    assert "stored_file does not match body_sha256" in messages(report)


# --- cross-checks -----------------------------------------------------------------------------


def test_row_pointing_at_a_missing_body_is_damage_even_in_a_live_run(tmp_path):
    run = make_run(tmp_path, in_progress=True)
    bodies(run)[0].unlink()
    report = verify_run(run)
    assert report.verdict == "DAMAGED"
    assert "not on disk" in messages(report)
    assert "have no stored body" in messages(report)  # its sidecar is now orphaned too


@pytest.mark.parametrize(("in_progress", "verdict"), [(False, "DAMAGED"), (True, "IN PROGRESS")])
def test_body_without_a_manifest_row_is_damage_when_finished_unknown_when_live(
    tmp_path, in_progress, verdict
):
    run = make_run(tmp_path, in_progress=in_progress)
    rewrite_rows(run, lambda rows: rows.pop())
    report = verify_run(run)
    assert report.verdict == verdict
    assert "no manifest row" in messages(report)


def test_body_without_a_sidecar_is_flagged(tmp_path):
    run = make_run(tmp_path)
    (run / f"{bodies(run)[0].name}.json").unlink()
    report = verify_run(run)
    assert report.verdict == "DAMAGED"
    assert "no sidecar" in messages(report)


def test_manifest_missing_but_files_present_is_damage(tmp_path):
    run = make_run(tmp_path)
    (run / "manifest.jsonl").unlink()
    report = verify_run(run)
    assert report.verdict == "DAMAGED"
    assert "manifest.jsonl is missing" in messages(report)


# --- sidecars ---------------------------------------------------------------------------------


def test_unparseable_sidecar_is_damage_even_in_a_live_run(tmp_path):
    # Sidecars are replaced atomically, so a half-written one cannot be a write in flight.
    run = make_run(tmp_path, in_progress=True)
    victim = run / f"{bodies(run)[0].name}.json"
    victim.write_bytes(b"\x9c\x92\x00" + victim.read_bytes()[10:])
    report = verify_run(run)
    assert report.verdict == "DAMAGED"
    assert (report.sidecars_parsed, report.sidecars_unparsed) == (2, 1)


def test_sidecar_that_disagrees_with_its_body_is_damage(tmp_path):
    run = make_run(tmp_path)
    first, second = bodies(run)[:2]
    # The sidecar next to `first` describes `second`.
    sidecar = run / f"{first.name}.json"
    data = json.loads(sidecar.read_text(encoding="utf-8"))
    data.update(stored_file=second.name, body_sha256=second.name.split(".")[0])
    sidecar.write_text(json.dumps(data), encoding="utf-8")
    report = verify_run(run)
    assert report.verdict == "DAMAGED"
    assert "disagree with the body" in messages(report)


# --- hashes -----------------------------------------------------------------------------------


def test_changed_body_bytes_are_caught_only_with_hash(tmp_path):
    run = make_run(tmp_path)
    victim = bodies(run)[0]
    victim.write_bytes(victim.read_bytes()[:-1] + b"X")
    # Stated limitation: without --hash a body whose bytes changed in place looks fine.
    assert verify_run(run).verdict == "CLEAN"
    report = verify_run(run, full_hash=True)
    assert report.verdict == "DAMAGED"
    assert "do not match their sha256 file name" in messages(report)


def test_bodies_behind_unreadable_sidecars_are_always_hashed(tmp_path):
    run = make_run(tmp_path)
    victim = bodies(run)[0]
    victim.write_bytes(b"not what was fetched")
    (run / f"{victim.name}.json").write_bytes(b"\x00\x9c")
    report = verify_run(run)  # no --hash
    assert report.hashed == 1
    assert "do not match their sha256" in messages(report)


# --- recovery: what survives ------------------------------------------------------------------


def test_recovery_says_what_is_lost_when_sidecar_and_manifest_line_are_both_gone(tmp_path):
    run = make_run(tmp_path, pages=3)
    names = [b.name for b in bodies(run)]
    # Every body gets an unreadable sidecar. Then:
    #   page A: manifest row intact                -> usable
    #   page B: manifest line destroyed too        -> fetched_at lost for good
    #   page C: manifest row intact, body corrupt  -> content gone
    for name in names:
        (run / f"{name}.json").write_bytes(b"\x9c\x00")
    rows = {json.loads(x)["stored_file"]: x for x in manifest_bytes(run).splitlines()}
    lost, corrupt = names[1], names[2]
    rows[lost] = b"\x9c\x92\x00\xfc garbage"
    (run / "manifest.jsonl").write_bytes(b"\n".join(rows[n] for n in rows) + b"\n")
    (run / corrupt).write_bytes(b"flipped")

    report = verify_run(run)
    text = "\n".join(report.recovery)
    assert report.verdict == "DAMAGED"
    assert "1 are still usable" in text
    assert "1 have intact bytes but neither a readable manifest row nor a readable sidecar" in text
    assert "lost for good" in text
    assert "1 have corrupt bytes" in text


def test_recovery_counts_bodies_a_good_sidecar_could_rebuild(tmp_path):
    run = make_run(tmp_path, pages=3)
    lines = manifest_bytes(run).splitlines(keepends=True)
    (run / "manifest.jsonl").write_bytes(lines[0] + b"\x00\x9c\n" + lines[2])
    report = verify_run(run)
    assert any("rebuilt from a readable sidecar for 1 bodies" in t for t in report.recovery)


# --- running it -------------------------------------------------------------------------------


def test_verifying_never_writes_anything(tmp_path):
    run = make_run(tmp_path, in_progress=True)
    damage_second_line(run)
    before = snapshot(tmp_path)
    verify_run(run, full_hash=True)
    main([str(run), "--hash"])
    assert snapshot(tmp_path) == before


def test_find_runs_walks_a_raw_root_and_keeps_a_run_without_a_manifest(tmp_path):
    clean = make_run(tmp_path)
    lonely = tmp_path / "other.gov.np" / "2026-10-12T000000Z"
    lonely.mkdir(parents=True)
    (lonely / ("a" * 64 + ".html")).write_bytes(b"x")
    assert sorted(find_runs([tmp_path])) == sorted([clean, lonely])
    assert verify_run(lonely).verdict == "DAMAGED"


def test_exit_codes(tmp_path, capsys):
    clean = make_run(tmp_path / "a")
    live = make_run(tmp_path / "b", in_progress=True)
    tear_last_line(live)
    broken = make_run(tmp_path / "c")
    damage_second_line(broken)

    assert main([str(clean)]) == 0
    assert main([str(live)]) == 3  # cannot be certified, but not damaged
    assert main([str(clean), str(live)]) == 3
    assert main([str(clean), str(live), str(broken)]) == 1
    out = capsys.readouterr().out
    assert "[DAMAGED]" in out and "[IN PROGRESS]" in out and "[CLEAN]" in out
    assert main([str(tmp_path / "does-not-exist")]) == 2
    empty = tmp_path / "empty"
    empty.mkdir()
    assert main([str(empty)]) == 2


def test_default_target_is_the_raw_root(tmp_path, monkeypatch):
    make_run(tmp_path)
    monkeypatch.setenv("SARAL_RAW_DIR", str(tmp_path))
    assert main([]) == 0


# --- the filesystem itself failing ------------------------------------------------------------
# Seen for real on 2026-10-13: os.stat on a coverage.json raised WinError 1392 ("The file or
# directory is corrupted and unreadable") and the first version of this tool died with a traceback
# halfway through the raw root, hiding every run after it.


def fail_on(monkeypatch, name: str, method: str) -> None:
    real = getattr(Path, method)

    def broken(self, *args, **kwargs):
        if self.name == name:
            raise OSError(1392, "The file or directory is corrupted and unreadable")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, method, broken)


def test_a_coverage_file_the_os_cannot_stat_is_a_finding_not_a_crash(tmp_path, monkeypatch):
    run = make_run(tmp_path)
    fail_on(monkeypatch, "coverage.json", "is_file")
    report = verify_run(run)
    assert report.verdict == "DAMAGED"
    assert "could not read" in messages(report)
    assert "coverage.json" in report.unreadable
    assert main([str(run)]) == 1


def test_a_sidecar_the_os_cannot_read_is_damage_and_the_rest_is_still_checked(
    tmp_path, monkeypatch
):
    run = make_run(tmp_path)
    victim = bodies(run)[0].name + ".json"
    fail_on(monkeypatch, victim, "read_bytes")
    report = verify_run(run)
    assert report.verdict == "DAMAGED"
    assert (report.sidecars_parsed, report.sidecars_unparsed) == (2, 1)
    assert victim in report.unreadable


def test_a_body_the_os_cannot_read_counts_as_lost_when_hashing(tmp_path, monkeypatch):
    run = make_run(tmp_path)
    victim = bodies(run)[0].name
    real_open = Path.open

    def broken_open(self, *args, **kwargs):
        if self.name == victim:
            raise OSError(1392, "The file or directory is corrupted and unreadable")
        return real_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", broken_open)
    report = verify_run(run, full_hash=True)
    assert report.verdict == "DAMAGED"
    assert "do not match their sha256" in messages(report)
    assert victim in report.unreadable


def test_a_manifest_hash_that_is_not_the_bodys_real_hash_is_caught_by_hashing(tmp_path):
    # With a 16-character file name the name only pins the start of the hash; the manifest's full
    # claim must also match the real bytes.
    run = make_run(tmp_path, name_length=16)
    rewrite_rows(
        run, lambda rows: rows[0].update(body_sha256=rows[0]["body_sha256"][:16] + "0" * 48)
    )
    assert verify_run(run).verdict == "CLEAN"  # the cheap checks cannot see it
    report = verify_run(run, full_hash=True)
    assert report.verdict == "DAMAGED"
    assert "do not match their sha256" in messages(report)
