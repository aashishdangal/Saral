"""Compare classification.jsonl with the hand-labelled eval/filter_labels.jsonl.

    .venv\\Scripts\\python.exe -m processing.measure_filter data\\processed\\<domain>\\<run>\\classification.jsonl

Prints a confusion matrix, precision/recall per class, and every disagreement with both
reasons. It reports; it never changes the classifier.

CAVEAT: the labels were authored by the planner and were visible while the rules were tuned, so
agreement is a CONSISTENCY check, not held-out accuracy. They are also not developer-reviewed
(reviewed_by_developer is false on all rows).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

CAVEAT = (
    "labels were authored by the planner and were visible while the rules were tuned; "
    "agreement is a consistency check, not held-out accuracy."
)
LABELS = ("keep_service", "keep_context", "skip")
DEFAULT_LABELS = Path(__file__).resolve().parent.parent / "eval" / "filter_labels.jsonl"


def match_key(record: dict) -> str:
    # Both files are keyed on final_url (the post-redirect URL a citizen lands on). Matching
    # on the original `url` mismatched 7 pages that redirect /ne/pages/X -> /pages/X. No
    # per-site URL rewriting here: it would silently mismatch on other sites.
    return record.get("final_url") or record["url"]


def read_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def compare(predicted: list[dict], truth: list[dict]):
    """Returns (matrix, disagreements, unmatched_predicted, unmatched_truth).
    matrix[(true_label, predicted_label)] = count."""
    pred = {match_key(r): r for r in predicted}
    gold = {match_key(r): r for r in truth}
    matrix: dict[tuple[str, str], int] = {}
    disagreements = []
    for url in sorted(pred.keys() & gold.keys()):
        key = (gold[url]["label"], pred[url]["label"])
        matrix[key] = matrix.get(key, 0) + 1
        if key[0] != key[1]:
            disagreements.append((url, gold[url], pred[url]))
    return matrix, disagreements, sorted(pred.keys() - gold.keys()), sorted(gold.keys() - pred.keys())


def precision_recall(matrix: dict[tuple[str, str], int], label: str) -> tuple[float, float]:
    tp = matrix.get((label, label), 0)
    predicted = sum(n for (_, p), n in matrix.items() if p == label)
    actual = sum(n for (t, _), n in matrix.items() if t == label)
    return (tp / predicted if predicted else float("nan"), tp / actual if actual else float("nan"))


def report(matrix, disagreements, only_pred, only_gold) -> str:
    out = ["Confusion matrix (rows = hand label, columns = classifier)"]
    out.append(f"{'':<14}" + "".join(f"{p:>14}" for p in LABELS))
    for t in LABELS:
        out.append(f"{t:<14}" + "".join(f"{matrix.get((t, p), 0):>14}" for p in LABELS))
    out.append("")
    out.append(f"{'class':<14}{'precision':>10}{'recall':>10}")
    for label in LABELS:
        p, r = precision_recall(matrix, label)
        out.append(f"{label:<14}{p:>10.3f}{r:>10.3f}")
    total = sum(matrix.values())
    agree = sum(n for (t, p), n in matrix.items() if t == p)
    out.append(f"\nagreement: {agree}/{total}")
    if only_pred or only_gold:
        out.append(f"unmatched: {len(only_pred)} classified URLs without a label, "
                   f"{len(only_gold)} labels without a classified URL")
        out += [f"  no label: {u}" for u in only_pred] + [f"  no row:   {u}" for u in only_gold]
    out.append(f"\n{len(disagreements)} disagreements")
    for url, g, p in disagreements:
        out.append(f"- {url}")
        out.append(f"    label:      {g['label']}  ({g.get('reason')})")
        out.append(f"    classifier: {p['label']}  ({p['reason']})")
    out.append("\nNOTE: " + CAVEAT)
    return "\n".join(out)


def main(argv: list[str] | None = None) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("classification", type=Path)
    parser.add_argument("--labels", type=Path, default=DEFAULT_LABELS)
    args = parser.parse_args(argv)
    print(report(*compare(read_jsonl(args.classification), read_jsonl(args.labels))))


if __name__ == "__main__":
    main()
