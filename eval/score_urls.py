r"""URL-based retrieval scorer (step 017-1).

    python -m eval.score_urls --mode vector --k 5

Unlike eval/score.py (per-chunk model marks that must be re-judged whenever retrieval changes),
this scorer needs no judging: a question lists its relevant sources as URL substrings in
`expected_url_substrings`, so the same labels stay valid across retrieval changes.

Definitions
- Relevant hit: a hit is relevant iff ANY string in the question's `expected_url_substrings`
  is a substring of its `source_url` or of ANY of its `citation_urls`. The match is
  case-sensitive and nothing is normalised (no lowercasing, no trailing-slash trimming), so a
  label must be written the way the URL is stored; a typo then shows up as a miss, not as a
  fuzzy guess.
- Scored question: `expect` is answerable/thin AND `expected_url_substrings` is non-empty.
- Unlabelled: answerable/thin with an empty list. Excluded from the means and listed by id,
  never silently counted as a miss.
- not-in-corpus: should retrieve weakly. Excluded from the means, reported with its top-1 score.
- hit@k: scored questions with >= 1 relevant hit in the top k. p@1: rank-1 hit is relevant.
  MRR@k: mean of 1/rank of the first relevant hit (0 if none in the top k).
- Diversity: per question, the most top-k hits sharing one source_url. Computed over ALL
  questions that returned hits. "Crowded" = one document takes >= CROWDED slots.

Reports hold URLs, chunk indices and scores only. Never hit text: earlier reports leaked
third-party personal data from chunk excerpts (step 017f).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_QUESTIONS = ROOT / "questions" / "eval.jsonl"
DEFAULT_OUT_DIR = ROOT / "reports"
CROWDED = 3


def _get(hit, name):
    """Hits are rag.search.Hit objects in real runs and plain dicts in tests."""
    return hit.get(name) if isinstance(hit, dict) else getattr(hit, name, None)


def is_relevant(hit, substrings: list[str]) -> bool:
    urls = [_get(hit, "source_url") or "", *(_get(hit, "citation_urls") or [])]
    return any(sub in url for sub in substrings for url in urls)


def status_of(q: dict) -> str:
    if q["expect"] == "not-in-corpus":
        return "not-in-corpus"
    return "scored" if q["expected_url_substrings"] else "unlabelled"


def _metrics(rows: list[dict]) -> dict:
    """rows are scored per-question records. mrr is None when there is nothing to average."""
    n = len(rows)
    ranks = [r["first_relevant_rank"] for r in rows]
    return {
        "n": n,
        "hit_at_k": sum(rk is not None for rk in ranks),
        "p_at_1": sum(rk == 1 for rk in ranks),
        "mrr": sum(1 / rk for rk in ranks if rk) / n if n else None,
    }


def score(questions: list[dict], hits_by_id: dict, k: int = 5) -> dict:
    """Pure scoring: no DB, no model. Returns {"questions": [...], "summary": {...}}."""
    records = []
    for q in questions:
        top = list(hits_by_id.get(q["id"], []))[:k]
        status = status_of(q)
        flags = [is_relevant(h, q["expected_url_substrings"]) for h in top]
        rank = next((i for i, f in enumerate(flags, 1) if f), None)
        records.append({
            "id": q["id"], "lang": q["lang"], "split": q.get("split"),
            "expect": q["expect"], "status": status,
            # relevance is only meaningful for scored questions
            "first_relevant_rank": rank if status == "scored" else None,
            "hits": [{"source_url": _get(h, "source_url"), "chunk_index": _get(h, "chunk_index"),
                      "score": round(float(_get(h, "score")), 4),
                      "relevant": f if status == "scored" else None}
                     for h, f in zip(top, flags)],
        })
    scored = [r for r in records if r["status"] == "scored"]
    def by(key: str) -> dict:
        return {v: _metrics([r for r in scored if r[key] == v])
                for v in sorted({r[key] for r in scored}, key=str)}

    biggest = [max(Counter(h["source_url"] for h in r["hits"]).values())
               for r in records if r["hits"]]
    summary = {
        "k": k,
        "n_questions": len(records),
        "n_scored": len(scored),
        "unlabelled_ids": [r["id"] for r in records if r["status"] == "unlabelled"],
        "not_in_corpus": [{"id": r["id"], "top1_score": r["hits"][0]["score"] if r["hits"] else None}
                          for r in records if r["status"] == "not-in-corpus"],
        "overall": _metrics(scored), "by_lang": by("lang"), "by_split": by("split"),
        "diversity": {
            "n_questions": len(biggest),
            "mean_max_per_document": sum(biggest) / len(biggest) if biggest else None,
            f"crowded_ge_{CROWDED}": sum(b >= CROWDED for b in biggest),
        },
    }
    return {"questions": records, "summary": summary}


def _fmt(m: dict, k: int) -> str:
    n = m["n"]
    if not n:
        return "0 scored"
    return (f"hit@{k} {m['hit_at_k']}/{n} ({m['hit_at_k'] / n:.3f}) | "
            f"p@1 {m['p_at_1']}/{n} ({m['p_at_1'] / n:.3f}) | MRR@{k} {m['mrr']:.3f}")


def summary_line(s: dict, mode: str) -> str:
    d = s["diversity"]
    mean = d["mean_max_per_document"]
    div = (f"diversity: mean max-per-doc {mean:.2f}, crowded {d[f'crowded_ge_{CROWDED}']}"
           f"/{d['n_questions']}" if mean is not None else "diversity: no hits")
    head = (f"{s['n_scored']} scored, {len(s['unlabelled_ids'])} unlabelled, "
            f"{len(s['not_in_corpus'])} not-in-corpus")
    metrics = f" | {_fmt(s['overall'], s['k'])}" if s["n_scored"] else ""
    return f"mode={mode} k={s['k']}: {head}{metrics} | {div}"


def render_md(result: dict, mode: str) -> str:
    s = result["summary"]
    k = s["k"]
    out = [f"# 017 URL-scored retrieval ({mode}, k={k})", "", summary_line(s, mode), "",
           "| group | result |", "|---|---|", f"| overall | {_fmt(s['overall'], k)} |"]
    out += [f"| lang {g} | {_fmt(m, k)} |" for g, m in s["by_lang"].items()]
    out += [f"| split {g} | {_fmt(m, k)} |" for g, m in s["by_split"].items()]
    out += ["", f"Unlabelled ({len(s['unlabelled_ids'])}): " + (", ".join(s["unlabelled_ids"]) or "none"),
            "", "not-in-corpus top-1 scores (should be weak):"]
    out += [f"- {x['id']}: {x['top1_score']}" for x in s["not_in_corpus"]] or ["- none"]
    return "\n".join(out) + "\n"


def retrieve_all(questions: list[dict], k: int, mode: str, target: str,
                 exact: bool = False) -> dict:
    from rag.ask import retrieve  # imported late so scoring tests never load the stack

    # exact is only passed when asked for, so the default call is identical to before.
    extra = {"exact": True} if exact else {}
    return {q["id"]: retrieve(q["question"], k=k, mode=mode, target=target, **extra)
            for q in questions}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m eval.score_urls", description=__doc__)
    p.add_argument("--mode", choices=["vector", "alias"], default="vector")
    p.add_argument("--k", type=int, default=5)
    p.add_argument("--target", choices=["local", "hosted"], default="local")
    p.add_argument("--questions", type=Path, default=DEFAULT_QUESTIONS)
    p.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    p.add_argument("--force", action="store_true", help="overwrite existing reports")
    p.add_argument("--exact", action="store_true",
                   help="force exact vector search (no HNSW); reports get an '-exact' suffix "
                        "so they never overwrite the normal ones")
    args = p.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    stem = f"017-{args.mode}" + ("-exact" if args.exact else "")
    json_out = args.out_dir / f"{stem}.json"
    md_out = args.out_dir / f"{stem}.md"
    # Refuse before the slow retrieval run, not after it.
    for path in (json_out, md_out):
        if path.exists() and not args.force:
            print(f"error: {path} already exists. Pass --force to overwrite it.", file=sys.stderr)
            return 1
    try:
        from eval.run_retrieval import load_questions
        from rag.search import check_k

        check_k(args.k)
        questions = load_questions(args.questions)
        hits = retrieve_all(questions, args.k, args.mode, args.target, args.exact)
    except (ValueError, RuntimeError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    result = score(questions, hits, args.k)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    json_out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    md_out.write_text(render_md(result, args.mode), encoding="utf-8")
    print(summary_line(result["summary"], args.mode))
    return 0


if __name__ == "__main__":
    sys.exit(main())
