"""CLI: classify every item of one raw crawl run as keep_service / keep_context / skip.

    .venv\\Scripts\\python.exe -m processing.classify_run data\\raw\\nepalpassport.gov.np\\2026-10-12T032237Z

Reads manifest.jsonl and the stored files (read-only), writes
data/processed/<domain>/<run>/classification.jsonl: one record per manifest row, in manifest
order, with no timestamps, so running it twice produces byte-identical output (idempotent).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from dataclasses import replace
from pathlib import Path

from processing.filtering import Signals, classify_all, content_kind, html_signals
from processing.run_paths import RunDirError, processed_root, resolve_out_dir
from processing.site_rules import (
    DEFAULT_CONTENT_SHARE_BOUNDS,
    DEFAULT_RULES_PATH,
    SiteConfigError,
    load_site_rules,
)


def read_manifest(run_dir: Path) -> list[dict]:
    path = run_dir / "manifest.jsonl"
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def signals_for(row: dict, run_dir: Path) -> Signals:
    """The only place that touches the stored files (read-only)."""
    kind = content_kind(row.get("content_type", ""))
    stored = run_dir / row["stored_file"]
    if row.get("status") != 200 or kind == "other":
        return Signals(kind=kind)
    if not stored.is_file():
        return Signals(kind=kind, file_missing=True)
    if kind == "document":
        return Signals(kind="document", body_bytes=stored.stat().st_size)
    # errors="replace": a stray bad byte must not abort a 150-page run; the raw file is untouched.
    html = stored.read_text(encoding="utf-8", errors="replace")
    return replace(html_signals(html), body_bytes=stored.stat().st_size)


def summarize(records: list[dict]) -> str:
    by_label = Counter(r["label"] for r in records)
    by_reason = Counter((r["label"], r["reason"]) for r in records)
    lines = [f"{'label':<14}{'reason':<28}{'count':>6}", "-" * 48]
    for (label, reason), n in sorted(by_reason.items(), key=lambda kv: (kv[0][0], -kv[1])):
        lines.append(f"{label:<14}{reason:<28}{n:>6}")
    lines.append("-" * 48)
    for label in ("keep_service", "keep_context", "skip"):
        lines.append(f"{label:<14}{'TOTAL':<28}{by_label.get(label, 0):>6}")
    lines.append(f"{'all':<14}{'TOTAL':<28}{len(records):>6}")
    return "\n".join(lines)


def run(
    run_dir: Path,
    rules_path: Path = DEFAULT_RULES_PATH,
    out_root: Path | None = None,
    raw_root_dir: Path | None = None,
) -> Path:
    run_dir = run_dir.resolve()
    domain = run_dir.parent.name
    # Checked before any file is read: this is the step every later one inherits its paths from.
    out_dir = resolve_out_dir(run_dir, out_root or processed_root(), raw_root_dir)
    site = load_site_rules(domain, rules_path)
    rows = read_manifest(run_dir)

    items = [(row, signals_for(row, run_dir)) for row in rows]
    decisions = classify_all(items, site)
    records = [d.to_record() for d in decisions]

    # Reconciliation: nothing dropped silently, nothing invented.
    # Explicit raises, not assert: `python -O` strips asserts and this is a correctness guarantee.
    if len(records) != len(rows):
        raise RuntimeError(f"{len(records)} records for {len(rows)} manifest rows")
    if [r["url"] for r in records] != [row["url"] for row in rows]:
        raise RuntimeError("classification records are not in manifest order")

    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "classification.jsonl"
    text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records)
    out_path.write_text(text, encoding="utf-8", newline="\n")

    print(f"{len(rows)} manifest rows -> {len(records)} records -> {out_path}")
    print(summarize(records))
    missing = sum(sig.file_missing for _, sig in items)
    if missing:
        print(f"WARNING: {missing} stored files missing (reason missing_file)")
    problems = calibration_problems(items, records, site)
    if problems:
        raise CalibrationError("\n".join(problems))
    return out_path


class CalibrationError(RuntimeError):
    """The configured chrome baseline does not fit this crawl; the classification is suspect."""


# Tolerance on how far the observed per-run minimum may sit from the configured chrome.
# Reasoning: the chrome is on EVERY page, so the smallest page of a run is (about) chrome only.
# If the real chrome is much LARGER than configured, every page looks like content; if much
# SMALLER, genuine content hides under the baseline. Either way the config is wrong for this
# site. Known-good run: DOM 917 vs 960 (4.5%), payload 24211 vs 24300 (0.4%), so 25% is far from
# firing there but catches a different site's baseline (they differ by multiples, not percent).
CHROME_TOLERANCE = 0.25
# Second, independent check on the pages decided by the content test (not by an explicit rule):
# if nearly all or almost none have content, the thresholds are implausible for this site.
# Skipped under MIN_PAGES_FOR_SHARE pages, where a share means nothing. The band is per-site
# (SiteRules.content_share_bounds) because on some CMSs "nearly all" is simply true; this name
# remains as the default those sites fall back to.
CONTENT_SHARE_BOUNDS = DEFAULT_CONTENT_SHARE_BOUNDS
MIN_PAGES_FOR_SHARE = 10
_CONTENT_TEST_REASONS = {"has_content", "shell_with_document", "broken_source_link", "empty_shell"}


def calibration_problems(items, records, site) -> list[str]:
    """Print the calibration facts and return a list of problems (empty = fine)."""
    problems = []
    html = [sig for _, sig in items if sig.kind == "html" and not sig.file_missing and sig.dom_text_chars]
    if html:
        min_dom = min(s.dom_text_chars for s in html)
        min_payload = min(s.payload_text_chars for s in html)
        print(
            f"observed minimum: DOM {min_dom} chars (config chrome {site.chrome_dom_chars}), "
            f"payload {min_payload} chars (config chrome {site.chrome_payload_chars})"
        )
        for name, observed, configured in (
            ("DOM", min_dom, site.chrome_dom_chars),
            ("payload", min_payload, site.chrome_payload_chars),
        ):
            if observed == configured:
                # Exact, so nothing to report. This is also the ONLY case for the payload of a
                # site that has no payload at all: payload_text_length measures the flight chunks
                # of one JS framework, and most of these sites are not built on it, so both the
                # observed minimum and the configured baseline are a true 0. Dividing here raised
                # ZeroDivisionError and made every such site impossible to configure: 0 crashed,
                # and any other value was 100% off a 0 observation. 15 of 17 Phase 1 sites.
                continue
            if configured == 0:
                # Configured "no baseline" while pages do have one. A ratio cannot express that,
                # so say the number to set instead of dividing by zero.
                problems.append(
                    f"CALIBRATION: chrome_{name.lower()}_chars is 0 but the emptiest page has "
                    f"{observed} {name} chars; set chrome_{name.lower()}_chars to {observed}"
                )
                continue
            deviation = abs(observed - configured) / configured
            if deviation > CHROME_TOLERANCE:
                problems.append(
                    f"CALIBRATION: observed minimum {name} {observed} deviates "
                    f"{deviation:.0%} from configured chrome {configured} "
                    f"(tolerance {CHROME_TOLERANCE:.0%}); fix chrome_{name.lower()}_chars"
                )
        # Visible so the "every footer PDF turns empty pages into shell_with_document" failure
        # mode is noticed if it ever returns.
        share = sum(s.has_embedded_document for s in html) / len(html)
        print(f"HTML pages embedding a document: {share:.1%} ({len(html)} pages)")
    tested = [r for r in records if r["reason"] in _CONTENT_TEST_REASONS]
    if len(tested) >= MIN_PAGES_FOR_SHARE:
        share = sum(r["reason"] == "has_content" for r in tested) / len(tested)
        print(f"share of content-tested pages with has_content: {share:.1%} ({len(tested)} pages)")
        low, high = site.content_share_bounds
        if not low <= share <= high:
            problems.append(
                f"CALIBRATION: {share:.0%} of content-tested pages are has_content "
                f"(plausible range {low:.0%}-{high:.0%}); chrome/margins do not fit this site"
            )
    return problems


def main(argv: list[str] | None = None) -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # Nepali text on a cp1252 console
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run_dir", type=Path, help="e.g. data/raw/<domain>/<run>")
    parser.add_argument("--rules", type=Path, default=DEFAULT_RULES_PATH)
    args = parser.parse_args(argv)
    try:
        run(args.run_dir, args.rules)
    except (CalibrationError, RunDirError, SiteConfigError) as exc:
        # Output was written (for calibration errors) but must not be trusted: exit non-zero.
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
