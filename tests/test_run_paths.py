"""Tests for processing/run_paths.py: the one guard that says where a step may work.

No data/ and no government files. Every path here is built under tmp_path, and nothing is
written: `resolve_out_dir` only compares and reports, so each test asserts on the directory it
returns or the error it raises.

The mistake being guarded against is quiet, not loud. A processing CLI uses only the last two
parts of its path argument -- <domain>/<run> -- and rebuilds its output path under the configured
processed root. Pointed at a scratch copy, it therefore reads and rewrites the REAL run of the
same name and says nothing about it. That happened during step 010b.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from processing.run_paths import (
    ExtractionError,
    RunDirError,
    processed_root,
    resolve_out_dir,
)

DOMAIN = "example.test"
RUN = "2026-01-01T000000Z"


def trees(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    """(raw root, processed root, raw run dir, processed run dir) -- not created on disk."""
    raw, processed = tmp_path / "raw", tmp_path / "processed"
    return raw, processed, raw / DOMAIN / RUN, processed / DOMAIN / RUN


# --------------------------------------------------------------------------- what is accepted


def test_the_raw_run_directory_is_accepted_and_maps_to_the_processed_one(tmp_path):
    raw, processed, raw_run, out_run = trees(tmp_path)
    assert resolve_out_dir(raw_run, processed, raw) == out_run.resolve()


def test_the_processed_run_directory_is_accepted_too(tmp_path):
    # Step 010a's docstring offers both, because it reads nothing from the crawl.
    raw, processed, _, out_run = trees(tmp_path)
    assert resolve_out_dir(out_run, processed, raw) == out_run.resolve()


def test_a_directory_that_does_not_exist_yet_is_fine(tmp_path):
    # The first step of a run writes the processed directory; the guard must not demand it first.
    raw, processed, raw_run, out_run = trees(tmp_path)
    assert not out_run.exists()
    assert resolve_out_dir(raw_run, processed, raw) == out_run.resolve()


def test_only_the_last_two_parts_decide_the_output(tmp_path):
    raw, processed, raw_run, out_run = trees(tmp_path)
    # A trailing separator or a "." segment is the same directory, so it is still accepted.
    assert resolve_out_dir(Path(str(raw_run) + "/."), processed, raw) == out_run.resolve()


def test_the_raw_root_defaults_to_the_configured_one(tmp_path, monkeypatch):
    # A CLI that is given no raw_root_dir must still find the configured tree, not the repo one.
    raw, processed, raw_run, out_run = trees(tmp_path)
    monkeypatch.setenv("SARAL_RAW_DIR", str(raw))
    assert resolve_out_dir(raw_run, processed) == out_run.resolve()


# --------------------------------------------------------------------------- what is refused


def test_a_scratch_copy_elsewhere_is_refused_and_both_real_paths_are_named(tmp_path):
    """The 010b failure: the CLI used the real run instead and never said so."""
    raw, processed, raw_run, out_run = trees(tmp_path)
    elsewhere = tmp_path / "scratch" / DOMAIN / RUN
    with pytest.raises(RunDirError) as caught:
        resolve_out_dir(elsewhere, processed, raw)
    message = str(caught.value)
    assert str(elsewhere.resolve()) in message  # what you gave
    assert str(out_run.resolve()) in message  # where the work would have happened
    assert str(raw_run.resolve()) in message  # what you probably meant


def test_the_same_domain_and_run_under_another_drive_is_still_refused(tmp_path):
    # The tail matching is exactly what makes the mistake quiet, so a matching tail is no excuse.
    raw, processed, _, _ = trees(tmp_path)
    twin = tmp_path / "backup" / "data" / "raw" / DOMAIN / RUN
    with pytest.raises(RunDirError):
        resolve_out_dir(twin, processed, raw)


def test_a_processed_root_pointed_at_the_raw_tree_is_refused_loudly(tmp_path):
    # data/raw is never modified (CLAUDE.md), so this one gets its own message.
    raw, _, raw_run, _ = trees(tmp_path)
    with pytest.raises(RunDirError, match="raw run directory"):
        resolve_out_dir(raw_run, raw, raw)


def test_output_nested_inside_the_given_run_directory_is_refused(tmp_path):
    # processed root = <raw run>/data would put out_dir under the crawl itself.
    raw, _, raw_run, _ = trees(tmp_path)
    with pytest.raises(RunDirError, match="raw run directory"):
        resolve_out_dir(raw_run, raw_run / "data", raw)


def test_a_run_directory_with_no_domain_above_it_is_refused(tmp_path):
    # <run> alone: the domain would be read from whatever folder happens to be the parent.
    raw, processed, _, _ = trees(tmp_path)
    with pytest.raises(RunDirError):
        resolve_out_dir(tmp_path / RUN, processed, raw)


# --------------------------------------------------------------------------- the error type


def test_the_error_is_an_extraction_error_so_every_cli_exits_cleanly(tmp_path):
    # Nine main() functions catch ExtractionError and exit 1. A new sibling type would have
    # turned a bad path into a traceback instead.
    raw, processed, _, _ = trees(tmp_path)
    assert issubclass(RunDirError, ExtractionError)
    with pytest.raises(ExtractionError):
        resolve_out_dir(tmp_path / "scratch" / DOMAIN / RUN, processed, raw)


# --------------------------------------------------------------------------- processed_root


def test_processed_root_prefers_the_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("SARAL_PROCESSED_DIR", str(tmp_path / "elsewhere"))
    assert processed_root() == tmp_path / "elsewhere"


def test_processed_root_default_is_anchored_to_the_repo(monkeypatch):
    # Anchored to this file, not the working directory, so running a CLI from another folder
    # cannot create a stray data/processed tree.
    monkeypatch.delenv("SARAL_PROCESSED_DIR", raising=False)
    root = processed_root()
    assert root.is_absolute()
    assert root.parts[-2:] == ("data", "processed")


# --------------------------------------------------------------------------- every CLI uses it


def test_all_nine_clis_take_raw_root_dir_and_go_through_the_guard():
    """The point of the chore was that this is uniform, not nine separate judgements."""
    import inspect

    from processing import (
        classify_run,
        dedup_run,
        extract_docs_run,
        extract_run,
        ocr_run,
        preeti_run,
        routing_run,
        tables_run,
        unicode_damage_run,
    )

    nine = [
        classify_run,
        dedup_run,
        extract_docs_run,
        extract_run,
        ocr_run,
        preeti_run,
        routing_run,
        tables_run,
        unicode_damage_run,
    ]
    for module in nine:
        name = module.__name__
        assert "raw_root_dir" in inspect.signature(module.run).parameters, name
        # The old per-file arithmetic must be gone: one helper, or the guard can drift again.
        source = inspect.getsource(module.run)
        assert "resolve_out_dir(" in source, name
        assert "processed_root()) /" not in source, name
