"""Measure the OCR readability gate on step 009's known-good OCR output (read-only).

    python scripts/ocr_gate_baseline.py [processed_root]

Step 009 OCR'd 12 documents / 157 pages (the nepalpassport.gov.np records). The letter-share cut in
processing/ocr_gate.py is set below the 1st percentile measured here; run this to reproduce it.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from processing.ocr_gate import judge_page


def percentile(values: list[float], pct: float) -> float:
    ordered = sorted(values)
    pos = (len(ordered) - 1) * pct / 100
    low = int(pos)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (pos - low)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(
        description="Measure the OCR readability gate on step 009's OCR output (read-only)."
    )
    parser.add_argument(
        "processed_root",
        nargs="?",
        type=Path,
        default=Path("data/processed"),
        help="processed data root (default: data/processed)",
    )
    root = parser.parse_args().processed_root
    ocr_dir = next(root.glob("nepalpassport.gov.np/*/ocr"))
    shares, damages, confidences, rows = [], [], [], []
    for path in sorted(ocr_dir.glob("*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        for page in record["pages"]:
            result = judge_page(
                page["text"], status=page["status"], mean_confidence=page.get("mean_confidence")
            )
            rows.append((record["body_sha256"][:8], page["page"], result))
            m = result["measures"]
            if m["mean_confidence"] is not None:
                confidences.append(m["mean_confidence"])
            if m["letter_share"] is not None and result["gate"] != "empty":
                shares.append(m["letter_share"])
            if m["damage_share"] is not None and m["devanagari_words"] >= 20:
                damages.append(m["damage_share"])
    print(f"pages: {len(rows)}  (non-empty with a share: {len(shares)})")
    for pct in (0, 1, 5, 10, 50):
        print(f"letter_share p{pct:<2}: {percentile(shares, pct):.4f}")
    print(f"letter_share mean {statistics.fmean(shares):.4f}")
    # 017d-2: the confidence cut (MIN_MEAN_CONFIDENCE) is set just below this p1.
    print(f"pages with a mean_confidence: {len(confidences)}")
    for pct in (0, 1, 2, 5, 10, 50):
        print(f"mean_confidence p{pct:<2}: {percentile(confidences, pct):.2f}")
    print(f"mean_confidence mean {statistics.fmean(confidences):.2f}")
    if damages:
        print(
            f"damage_share (pages >= 20 words) max {max(damages):.4f}  p99 {percentile(damages, 99):.4f}"
        )
    print(
        "gate verdicts:",
        {g: sum(1 for r in rows if r[2]["gate"] == g) for g in ("pass", "fail", "empty")},
    )
    for doc, page, result in rows:
        if result["gate"] != "pass":
            print(" ", doc, page, result["gate"], result["reasons"], result["measures"])
    worst = sorted(
        (r[2]["measures"]["letter_share"], r[0], r[1])
        for r in rows
        if r[2]["measures"]["letter_share"] is not None
    )[:6]
    print("lowest letter shares:", worst)


if __name__ == "__main__":
    main()
