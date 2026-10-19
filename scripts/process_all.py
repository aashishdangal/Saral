r"""Run the whole processing pipeline over every configured site, one site at a time.

    .venv\Scripts\python.exe scripts/process_all.py --dry-run
    .venv\Scripts\python.exe scripts/process_all.py
    .venv\Scripts\python.exe scripts/process_all.py --sites ird.gov.np customs.gov.np

LAUNCH IT FROM YOUR OWN TERMINAL, detached, not from inside an agent or IDE task runner:

    Start-Process -FilePath E:\Projects\Saral\.venv\Scripts\python.exe `
      -WorkingDirectory E:\Projects\Saral `
      -ArgumentList 'scripts\process_all.py'

The crawl was killed twice by a session ending while it ran as a tracked background job; the
detached crawl survived. This job is longer (OCR dominates it), so the same rule applies.

WHY A DRIVER AND NOT TEN COMMANDS PER SITE. Ten steps across sixteen sites is 160 invocations in
a fixed order, where step N's input is step N-1's output. Done by hand that is a long night of
copy-paste with no record of what actually ran.

FAIL CLOSED, PER SITE. A step that exits non-zero stops THAT SITE and the driver moves to the
next one. It never runs a later step on an earlier step's rejected output: classify_run exits 1
when its calibration does not fit the site, and its classification.jsonl is written but
explicitly not to be trusted, so processing it anyway would put text nobody vouched for into the
corpus. One site's failure is recorded, not fatal to the rest.

RESUMABLE. A step whose output is already present is skipped, so re-running after a stop
continues rather than redoing. ocr_run and the other heavy steps have their own resume logic too.

PROGRESS. processing-info.md at the repo root is rewritten after every step: what is done, what
is running, what failed and where its log is. It is the file to read to answer "how is it going",
and it is gitignored for the same reason crawling-info.md is -- it changes constantly and is
worthless once the run ends.
"""

from __future__ import annotations

import argparse
import datetime as dt
import subprocess
import sys
import time
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from crawler.pipelines import raw_root
from processing.run_paths import processed_root

# (module, which tree its path argument names, the output that means "already done")
# metadata_run takes the PROCESSED directory; every other step takes the RAW one. Its own guard
# refuses the wrong tree, so this table has to be right rather than merely close.
STEPS = [
    ("classify_run", "raw", "classification.jsonl"),
    ("extract_run", "raw", "text/index.jsonl"),
    ("extract_docs_run", "raw", "text/index_documents.jsonl"),
    ("unicode_damage_run", "raw", "quality/unicode_damage.json"),
    ("routing_run", "raw", "quality/routes.json"),
    ("preeti_run", "raw", "preeti/index.jsonl"),
    ("ocr_run", "raw", "ocr/index.jsonl"),
    ("tables_run", "raw", "tables/index.jsonl"),
    ("dedup_run", "raw", "dedup/plan.json"),
    ("metadata_run", "processed", "metadata/tags.json"),
]


# Exit codes that mean "output written, with a caveat worth recording" rather than "stop". Each
# comes from that step's own documented contract, read before trusting it:
#   preeti_run exits 1 BOTH for a real failure and for "records were written, but a page was
#     refused by the gates" -- the code alone cannot tell them apart, so the log is checked for an
#     ERROR line. A refused page is expected: Preeti text is CONVERTED, NOT VERIFIED either way,
#     and dedup already excludes an unsafe conversion as `quarantined`. It must not cost a site.
#   metadata_run exit 2 is documented as "tags.json written, but a language is only the site
#     default and a person should look". The file is written, and this is the last step.
# dedup_run's exit 2 is deliberately NOT here: a plan with pipeline gaps is one metadata_run
# refuses anyway, so the site should stop and be reported.
TOLERATED: dict[str, set[int]] = {
    "preeti_run": {1},
    "metadata_run": {2},
}


def tolerated(module: str, code: int, log_path: Path) -> bool:
    """True when this exit code is a recorded caveat for this step, not a failure."""
    if code not in TOLERATED.get(module, ()):
        return False
    try:
        return "ERROR:" not in log_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False


def best_runs(domains: list[str]) -> dict[str, str]:
    """The run each domain's coverage record names, via the coverage script's own rule."""
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "update_crawl_coverage", REPO / "scripts" / "update_crawl_coverage.py"
    )
    coverage = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(coverage)

    out = {}
    for domain in domains:
        scored = []
        for run in coverage.run_dirs(domain):
            manifest = run / "manifest.jsonl"
            if not manifest.is_file():
                continue
            rows, _ = coverage.read_manifest(manifest)
            pages = coverage.distinct_pages(rows)
            scored.append((run, pages, len(rows) - pages))
        picked = coverage.pick_best_run(scored)
        if picked is not None:
            out[domain] = picked.name
    return out


def configured_sites() -> list[str]:
    """Sites with a processing config. Everything else cannot be processed at all."""
    with open(REPO / "processing" / "site_rules.toml", "rb") as handle:
        return sorted(tomllib.load(handle).get("sites", {}))


def page_count(domain: str, run: str) -> int:
    manifest = raw_root() / domain / run / "manifest.jsonl"
    if not manifest.is_file():
        return 0
    with manifest.open(encoding="utf-8") as handle:
        return sum(1 for line in handle if line.strip())


def write_progress(state: dict, path: Path) -> None:
    """Rewrite processing-info.md. Called after every step, so it is always current."""
    now = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    done = [s for s, v in state["sites"].items() if v["status"] == "done"]
    failed = [s for s, v in state["sites"].items() if v["status"] == "failed"]
    running = [s for s, v in state["sites"].items() if v["status"] == "running"]
    todo = [s for s, v in state["sites"].items() if v["status"] == "pending"]
    lines = [
        "# Processing info - live",
        "",
        f"**Written {now} local** by `scripts/process_all.py` (pid {state['pid']}).",
        "",
        "MACHINE-GENERATED and overwritten after every step. Gitignored: it changes constantly",
        "and is worthless once the run ends. Nothing here is a verified fact about a government",
        "service; these are counts of files produced.",
        "",
        "## Run",
        "",
        f"- **{len(done)} done, {len(running)} running, {len(failed)} failed, "
        + f"{len(todo)} pending** (of {len(state['sites'])} configured sites)",
        f"- started {state['started']}, elapsed {state['elapsed']}",
        f"- logs: `{state['log_dir']}`",
        "",
        "## Sites",
        "",
        "| Site | Pages | Status | Step | Note |",
        "|---|---:|---|---|---|",
    ]
    for site, v in state["sites"].items():
        lines.append(
            f"| `{site}` | {v['pages']:,} | {v['status']} | {v.get('step') or '-'} "
            f"| {v.get('note') or ''} |"
        )
    if failed:
        lines += ["", "## Failed, and what it means", ""]
        for site in failed:
            v = state["sites"][site]
            lines += [
                f"### `{site}` - {v.get('step')} exited {v.get('code')}",
                "",
                f"{v.get('note') or ''}",
                "",
                f"Log: `{v.get('log')}`",
                "",
            ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--sites", nargs="*", help="limit to these domains")
    parser.add_argument("--dry-run", action="store_true", help="print the plan, run nothing")
    parser.add_argument(
        "--tag",
        help=(
            "suffix for this instance's progress file: processing-info-<tag>.md. Give every "
            "concurrent instance its own tag, or they overwrite each other's progress."
        ),
    )
    parser.add_argument(
        "--from-step",
        help="skip every step before this one (e.g. ocr_run); their outputs must exist",
    )
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")

    sites = args.sites or configured_sites()
    unknown = [s for s in sites if s not in configured_sites()]
    if unknown:
        print(f"ERROR: no processing config for: {', '.join(unknown)}", file=sys.stderr)
        return 2
    runs = best_runs(sites)
    missing = [s for s in sites if s not in runs]
    if missing:
        print(f"ERROR: no usable crawl run for: {', '.join(missing)}", file=sys.stderr)
        return 2

    steps = STEPS
    if args.from_step:
        names = [m for m, _, _ in STEPS]
        if args.from_step not in names:
            print(f"ERROR: --from-step must be one of {', '.join(names)}", file=sys.stderr)
            return 2
        steps = STEPS[names.index(args.from_step) :]

    # Smallest first: a configuration mistake shows up in minutes instead of after the big site.
    ordered = sorted(sites, key=lambda s: page_count(s, runs[s]))

    print(f"{len(ordered)} sites, {len(steps)} steps each, smallest first")
    for site in ordered:
        print(f"    {site:24} {page_count(site, runs[site]):>7,} pages   run {runs[site]}")
    if args.dry_run:
        print("\nsteps: " + " -> ".join(m for m, _, _ in steps))
        return 0

    stamp = dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H%M%SZ")
    log_dir = REPO / "logs" / f"process-{stamp}"
    log_dir.mkdir(parents=True, exist_ok=True)
    progress = REPO / (f"processing-info-{args.tag}.md" if args.tag else "processing-info.md")
    began = time.monotonic()

    state = {
        "pid": str(Path(sys.executable).name) + f" {__import__('os').getpid()}",
        "started": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "elapsed": "0m",
        "log_dir": str(log_dir),
        "sites": {s: {"pages": page_count(s, runs[s]), "status": "pending"} for s in ordered},
    }
    write_progress(state, progress)
    print(f"logs: {log_dir}\nprogress: {progress}\n")

    for site in ordered:
        run = runs[site]
        raw_dir = raw_root() / site / run
        out_dir = processed_root() / site / run
        state["sites"][site]["status"] = "running"
        for module, tree, marker in steps:
            state["sites"][site]["step"] = module
            state["elapsed"] = f"{(time.monotonic() - began) / 60:.0f}m"
            write_progress(state, progress)

            if (out_dir / marker).exists():
                print(f"  SKIP  {site} {module} (output present)")
                continue
            target = raw_dir if tree == "raw" else out_dir
            log_path = log_dir / f"{site}-{module}.log"
            print(f"  RUN   {site} {module} -> {log_path.name}", flush=True)
            with open(log_path, "w", encoding="utf-8") as log:
                completed = subprocess.run(
                    [sys.executable, "-m", f"processing.{module}", str(target)],
                    check=False,
                    cwd=REPO,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                )
            code = completed.returncode
            if code != 0 and tolerated(module, code, log_path):
                note = state["sites"][site].get("note") or ""
                state["sites"][site]["note"] = (
                    f"{note} `{module}` exited {code}: output written, with a caveat to read in "
                    f"{log_path.name}."
                ).strip()
                print(f"  NOTE  {site} {module} exit={code} (output written; caveat recorded)")
                continue
            if code != 0:
                state["sites"][site].update(
                    status="failed",
                    code=code,
                    log=str(log_path),
                    note=(
                        f"`{module}` exited {code}; later steps were NOT run on its output. "
                        "See the log for the reason."
                    ),
                )
                print(f"  FAIL  {site} {module} exit={code}; skipping the rest of this site")
                break
        else:
            state["sites"][site].update(status="done", step="-", note="all steps clean")
            print(f"  DONE  {site}")
        state["elapsed"] = f"{(time.monotonic() - began) / 60:.0f}m"
        write_progress(state, progress)

    done = sum(1 for v in state["sites"].values() if v["status"] == "done")
    failed = [s for s, v in state["sites"].items() if v["status"] == "failed"]
    state["elapsed"] = f"{(time.monotonic() - began) / 60:.0f}m"
    write_progress(state, progress)
    print(f"\n=== {done} done, {len(failed)} failed, {state['elapsed']} elapsed ===")
    for site in failed:
        print(f"  {site}: {state['sites'][site]['note']}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
