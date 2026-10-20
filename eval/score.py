r"""Scores the three retrieval modes (step 015b-3b).

    python -m eval.score

Reads a results JSON (default 015b-hybrid.json; any mode names, found from the file) and the model-judged
verdict files, and turns them into hit@5, precision@1 and MRR@5 per mode. It reads JSON only: no
database, no retrieval, and it changes no constant. A bad number is a finding, not a bug.

Definitions (the definition IS the measurement, so they are spelled out here):

* A hit is "relevant" only if its mark is `r`. A `p` (partly relevant) NEVER counts.
* hit@5        = questions with at least one `r` in the mode's top 5.
* precision@1  = questions whose rank-1 hit is `r`.
* MRR@5        = mean over questions of 1/rank of the first `r` in the top 5 (0 if none).
* `not-in-corpus` questions are excluded from every mean: they SHOULD retrieve weakly, so
  counting them as misses would be dishonest.
* Relevance is per question, so a mark is looked up by (question_id, source_url, chunk_index).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_RESULTS = ROOT / "reports" / "015b-hybrid.json"
DEFAULT_VERDICTS = [ROOT / "verdicts" / "014b-model.json", ROOT / "verdicts" / "015b-model.json"]
BASELINE_VERDICTS = ROOT / "verdicts" / "014b-model.json"  # the set 014b's vector top-5 was judged on
DEFAULT_OUT = ROOT / "reports" / "015b-scores.md"
MODES = ("vector", "keyword", "fused")
LANGS = ("ne", "rn", "en")
K = 5
# 014b's published vector baseline, over the 20 scored questions (from the brief, not recomputed).
BASELINE_HIT = (9, 20)
BASELINE_P1 = (5, 20)
MARKS = {"r", "p", "n"}

Key = tuple[str, int]  # (source_url, chunk_index): one chunk, always paired with a question id


# --- loading ----------------------------------------------------------------------------
def load_verdicts(paths: list[Path]) -> dict[tuple[str, str, int], str]:
    """Merge verdict files into {(question_id, source_url, chunk_index): mark}.

    The same key with two different marks is an error, never a silent "last file wins": it
    would mean the two judging passes disagree and a human has to decide."""
    merged: dict[tuple[str, str, int], str] = {}
    origin: dict[tuple[str, str, int], Path] = {}
    for path in paths:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        for qid, entry in data["questions"].items():
            for h in entry["hits"]:
                mark = h.get("mark")
                if not mark:
                    continue
                if mark not in MARKS:
                    raise ValueError(f"{path}: unknown mark {mark!r} for {qid} {h['source_url']}")
                key = (qid, h["source_url"], h["chunk_index"])
                if key in merged and merged[key] != mark:
                    raise ValueError(
                        f"conflicting marks for {key}: {merged[key]!r} in {origin[key].name} "
                        f"vs {mark!r} in {Path(path).name}")
                merged[key] = mark
                origin.setdefault(key, Path(path))
    return merged


def top_keys(q: dict, mode: str, k: int = K) -> list[Key]:
    return [(h["source_url"], h["chunk_index"]) for h in q[mode][:k]]


def top_marks(q: dict, mode: str, marks: dict, k: int = K) -> list[str | None]:
    """Marks of a mode's top-k in rank order; None = this hit was never judged."""
    return [marks.get((q["id"], *key)) for key in top_keys(q, mode, k)]


def infer_modes(questions: list[dict]) -> tuple[str, ...]:
    """The retrieval modes a results file holds, in file order (step 015c-2).

    A key is a mode when its value is a list of hit dicts (each with a source_url) in every
    question that has it, and at least one question has a non-empty one. That skips `variants`
    (a list of strings), `unjudged`-style bookkeeping and dicts such as timing_seconds, so the
    same tool scores 015b-hybrid.json (vector/keyword/fused) and 015c-alias.json without edits.
    Nothing detectable (e.g. every list empty) falls back to the original triple."""
    found: dict[str, bool] = {}  # key -> has a non-empty list somewhere
    ruled_out: set[str] = set()
    for q in questions:
        for key, value in q.items():
            if not isinstance(value, list) or key in ruled_out:
                continue
            if not all(isinstance(h, dict) and "source_url" in h for h in value):
                ruled_out.add(key)
                continue
            found[key] = found.get(key, False) or bool(value)
    modes = tuple(key for key, nonempty in found.items() if nonempty and key not in ruled_out)
    return modes or MODES


def scored(questions: list[dict]) -> list[dict]:
    return [q for q in questions if q["expect"] != "not-in-corpus"]


# --- metrics ----------------------------------------------------------------------------
def metrics(rows: list[list[str | None]]) -> dict:
    """rows = one list of top-5 marks per question. Pure function, so it is easy to test.

    An unmarked hit (None) is never an `r`, but it is also not a verified miss: it is counted
    in `unmarked` and `undetermined` (no r found AND something unjudged), and the caller must
    call the numbers incomplete when unmarked > 0."""
    hit = p1 = unmarked = undetermined = 0
    mrr_sum = 0.0
    for marks in rows:
        first_r = next((i for i, m in enumerate(marks, 1) if m == "r"), None)
        hit += first_r is not None
        p1 += bool(marks) and marks[0] == "r"
        mrr_sum += 1 / first_r if first_r else 0.0
        missing = sum(m is None for m in marks)
        unmarked += missing
        undetermined += first_r is None and missing > 0
    n = len(rows)
    return {"n": n, "hit": hit, "p1": p1, "mrr": mrr_sum / n if n else 0.0,
            "unmarked": unmarked, "undetermined": undetermined,
            "hits_total": sum(len(r) for r in rows)}


def mode_metrics(questions: list[dict], mode: str, marks: dict) -> dict:
    return metrics([top_marks(q, mode, marks) for q in questions])


def has_r(q: dict, mode: str, marks: dict) -> bool:
    return "r" in top_marks(q, mode, marks)


def regressions(questions: list[dict], marks: dict) -> tuple[list[str], list[str]]:
    """(lost, rescued) question ids. lost: vector has an r in its top 5, fused does not.
    rescued: the reverse. Ids, because a bare count cannot be acted on."""
    lost = [q["id"] for q in questions if has_r(q, "vector", marks) and not has_r(q, "fused", marks)]
    rescued = [q["id"] for q in questions
               if has_r(q, "fused", marks) and not has_r(q, "vector", marks)]
    return lost, rescued


def rank1_pairs(questions: list[dict], marks: dict) -> list[tuple[str, str, str]]:
    def first(q, mode):
        m = top_marks(q, mode, marks)
        return "-" if not m else (m[0] or "?")  # "-" no hits, "?" unjudged
    return [(q["id"], first(q, "vector"), first(q, "fused")) for q in questions]


def r_chunk_ranks(questions: list[dict], marks: dict, modes: tuple[str, ...] = MODES) -> list[dict]:
    """Every chunk marked `r` for a question that appears in ANY list, with its rank per list.
    Vector/keyword lists are 30 deep; the fused list is only 5 deep (None = not in fused top 5)."""
    out = []
    for q in questions:
        keys = {k for mode in modes for k in top_keys(q, mode, k=1000)
                if marks.get((q["id"], *k)) == "r"}
        for key in sorted(keys):
            ranks = {}
            for mode in modes:
                lst = [(h["source_url"], h["chunk_index"]) for h in q[mode]]
                ranks[mode] = lst.index(key) + 1 if key in lst else None
            out.append({"id": q["id"], "url": key[0], "chunk": key[1], **ranks})
    return out


def keyword_contribution(questions: list[dict], marks: dict) -> dict[str, Counter]:
    """Mark distribution of fused top-5 entries by which leg(s) supplied them."""
    dist: dict[str, Counter] = {"keyword-only": Counter(), "vector-only": Counter(),
                                "both": Counter()}
    for q in questions:
        for h in q["fused"][:K]:
            legs = set(h["ranks"])
            bucket = ("both" if legs == {"vector", "keyword"}
                      else "keyword-only" if legs == {"keyword"} else "vector-only")
            dist[bucket][marks.get((q["id"], h["source_url"], h["chunk_index"])) or "unmarked"] += 1
    return dist


def overlap_group(n: int) -> str:
    return "0" if n == 0 else "1-4" if n < 5 else "5+"


def overlap_table(questions: list[dict], marks: dict) -> dict[str, dict]:
    table = {}
    for g in ("0", "1-4", "5+"):
        sub = [q for q in questions if overlap_group(q["overlap"]) == g]
        table[g] = {mode: mode_metrics(sub, mode, marks) for mode in MODES}
    return table


def consistency(questions: list[dict], baseline_path: Path, marks: dict) -> dict:
    """Does this run's vector top-5 reproduce 014b's? Reported, never 'fixed'."""
    base = json.loads(Path(baseline_path).read_text(encoding="utf-8"))["questions"]
    differing = []
    for q in questions:
        old = {(h["source_url"], h["chunk_index"]) for h in base.get(q["id"], {"hits": []})["hits"]}
        if old != set(top_keys(q, "vector")):
            differing.append(q["id"])
    m = mode_metrics(scored(questions), "vector", marks)
    return {"hit": m["hit"], "p1": m["p1"], "n": m["n"], "differing": differing,
            "reproduces": (m["hit"], m["n"]) == BASELINE_HIT and (m["p1"], m["n"]) == BASELINE_P1}


# --- report -----------------------------------------------------------------------------
def _f(m: dict, star: bool) -> list[str]:
    s = "*" if star else ""  # * = computed over partly-unjudged hits
    return [f"{m['hit']}/{m['n']}{s}", f"{m['p1']}/{m['n']}{s}", f"{m['mrr']:.3f}{s}"]


def headline(questions: list[dict], marks: dict, modes: tuple[str, ...] | None = None) -> list[str]:
    modes = modes or infer_modes(questions)
    sc = scored(questions)
    incomplete = {mode: mode_metrics(sc, mode, marks)["unmarked"] > 0 for mode in modes}
    lines = ["| group | mode | hit@5 | precision@1 | MRR@5 |", "|---|---|---|---|---|",
             (f"| baseline 014b | vector | {BASELINE_HIT[0]}/{BASELINE_HIT[1]} | "
              f"{BASELINE_P1[0]}/{BASELINE_P1[1]} | n/a |")]
    groups = [("all", sc)] + [(f"lang {lg}", [q for q in sc if q["lang"] == lg]) for lg in LANGS]
    # Alias files only: the questions whose query was actually expanded. The rest are
    # byte-identical to baseline by construction, so "all" dilutes the effect; this row set
    # shows the denominator that can move. Absent from files without n_variants (015b).
    if any("n_variants" in q for q in sc):
        groups.append(("expanded (n_variants>1)", [q for q in sc if q.get("n_variants", 1) > 1]))
    for name, sub in groups:
        for mode in modes:
            if sub:
                lines.append(f"| {name} | {mode} | "
                             + " | ".join(_f(mode_metrics(sub, mode, marks), incomplete[mode]))
                             + " |")
    if any(incomplete.values()):
        lines += ["", ("`*` = INCOMPLETE: computed over partly-unjudged hits; do not compare to "
                       "any baseline.")]
    return lines


def coverage_lines(questions: list[dict], marks: dict,
                   modes: tuple[str, ...] | None = None) -> list[str]:
    out = []
    for mode in (modes or infer_modes(questions)):
        m = mode_metrics(scored(questions), mode, marks)
        have = m["hits_total"] - m["unmarked"]
        pct = 100 * have / m["hits_total"] if m["hits_total"] else 100.0
        out.append(f"- {mode}: {have}/{m['hits_total']} top-5 hits marked ({pct:.1f}%)"
                   + (f" -- **{m['unmarked']} UNMARKED, {m['undetermined']} question(s) with no r "
                      "are undetermined; every number for this mode is INCOMPLETE**"
                      if m["unmarked"] else ""))
    return out


def _direction(old: float, new: float, tol: float = 0.0) -> str:
    return "unchanged" if abs(new - old) <= tol else "up" if new > old else "down"


def verdict_prose(questions: list[dict], marks: dict, prov: dict) -> list[str]:
    """prov = results["provenance"]: the constants are read from the data, never typed here,
    so the prose cannot disagree with the report header."""
    sc = scored(questions)
    v, kw, fu = (mode_metrics(sc, m, marks) for m in MODES)
    lost, rescued = regressions(sc, marks)
    dirs = [_direction(v["hit"], fu["hit"]), _direction(v["p1"], fu["p1"]),
            _direction(v["mrr"], fu["mrr"], tol=0.0005)]  # MRR is printed to 3 decimals
    # Deliberately not "hurt": with ~20 questions and a single model judge, "not better" plus the
    # per-metric direction is all the evidence supports (and a tie must not read as a loss).
    if set(dirs) == {"unchanged"}:
        effect = "is indistinguishable from"
    elif "down" not in dirs:
        effect = "is better than"
    elif "up" in dirs:
        effect = "is mixed against"
    else:
        effect = "is not better than"
    return [
        (f"Fusion {effect} vector-only ({v['n']}-question result, model-judged): "
         f"hit@5 {dirs[0]} {v['hit']}/{v['n']} -> {fu['hit']}/{fu['n']}, "
         f"precision@1 {dirs[1]} {v['p1']}/{v['n']} -> {fu['p1']}/{fu['n']}, "
         f"MRR@5 {dirs[2]} {v['mrr']:.3f} -> "
         f"{fu['mrr']:.3f}. Keyword alone: hit@5 {kw['hit']}/{kw['n']}, precision@1 "
         f"{kw['p1']}/{kw['n']}, MRR@5 {kw['mrr']:.3f}."),
        (f"Fusion lost {len(lost)} question(s) vector had ({', '.join(lost) or 'none'}) and rescued "
         f"{len(rescued)} ({', '.join(rescued) or 'none'})."),
        (f"The result depends on RRF_K and FUSE_FETCH (values in the report header). At "
         f"RRF_K={prov['RRF_K']} / FUSE_FETCH={prov['FUSE_FETCH']} "
         "every chunk found by both legs outranks every single-leg chunk, so the fused top 5 is "
         "mostly 'where the legs agree'; changing either constant changes the numbers. Nothing was "
         "tuned here."),
    ]


def render_generic(results: dict, questions: list[dict], marks: dict, baseline_path: Path,
                   modes: tuple[str, ...]) -> str:
    """Report for any mode set other than the 015b triple (e.g. 015c's vector/alias_vector/
    alias_hybrid). Same metric functions and same INCOMPLETE rules; only the 015b-specific
    sections (keyword contribution, overlap, fusion prose) are left out, since they assume
    the vector/keyword/fused legs."""
    sc = scored(questions)
    prov = results["provenance"]
    out = ["# Retrieval scores", "",
           ("**Caveat: the verdict sets are model-judged and NOT human-verified.** Treat every "
            "number as an estimate until a person has checked the marks."), "",
           (f"Modes scored (file order): {', '.join(modes)}. Constants: RRF_K="
            f"{prov.get('RRF_K')}, FUSE_FETCH={prov.get('FUSE_FETCH')}, k={prov.get('k')}. "
            f"Scored questions: {len(sc)} of {len(questions)} (`not-in-corpus` excluded). "
            "Only `r` counts as relevant; `p` does not."), ""]
    out += ["## Coverage (top-5 hits with a mark)", ""] + coverage_lines(questions, marks, modes)
    out += ["", "## Headline", ""] + headline(questions, marks, modes)
    if "vector" in questions[0]:
        c = consistency(questions, baseline_path, marks)
        out += ["", "## Consistency with 014b (vector)", "",
                (f"This run's vector hit@5 = {c['hit']}/{c['n']} (014b: {BASELINE_HIT[0]}/"
                 f"{BASELINE_HIT[1]}), precision@1 = {c['p1']}/{c['n']} (014b: {BASELINE_P1[0]}/"
                 f"{BASELINE_P1[1]}). Reproduces: **{'yes' if c['reproduces'] else 'NO'}**.")]
        # Per other mode: which questions gained / lost an r against the vector baseline.
        out += ["", "## Against the vector baseline (question ids with an r in the top 5)", ""]
        for mode in modes:
            if mode == "vector":
                continue
            lost = [q["id"] for q in sc if has_r(q, "vector", marks) and not has_r(q, mode, marks)]
            gained = [q["id"] for q in sc if has_r(q, mode, marks) and not has_r(q, "vector", marks)]
            out.append(f"- {mode}: gained {len(gained)} ({', '.join(gained) or 'none'}); "
                       f"lost {len(lost)} ({', '.join(lost) or 'none'})")
    return "\n".join(out) + "\n"


def render(results: dict, questions: list[dict], marks: dict, baseline_path: Path,
           modes: tuple[str, ...] | None = None) -> str:
    modes = modes or infer_modes(questions)
    if tuple(modes) != MODES:  # anything but the 015b triple gets the generic report
        return render_generic(results, questions, marks, baseline_path, modes)
    sc = scored(questions)
    prov = results["provenance"]
    out = ["# 015b hybrid retrieval scores", "",
           ("**Caveat: both verdict sets (014b and 015b) are model-judged and NOT human-verified.** "
            "Treat every number as an estimate until a person has checked the marks."), "",
           (f"Constants this result depends on: RRF_K={prov['RRF_K']}, FUSE_FETCH="
            f"{prov['FUSE_FETCH']}, k={prov['k']}, model {prov['embedding_model']} @ "
            f"{prov['embedding_revision'][:8]}. Scored questions: {len(sc)} of {len(questions)} "
            "(`not-in-corpus` excluded). Only `r` counts as relevant; `p` does not."), "",
           "## Reading", ""] + [f"- {s}" for s in verdict_prose(questions, marks, prov)]
    out += ["", "## Coverage (top-5 hits with a mark)", ""] + coverage_lines(questions, marks)
    out += ["", "## Headline", ""] + headline(questions, marks)

    c = consistency(questions, baseline_path, marks)
    out += ["", "## Consistency with 014b (vector)", "",
            (f"This run's vector hit@5 = {c['hit']}/{c['n']} (014b: {BASELINE_HIT[0]}/"
             f"{BASELINE_HIT[1]}), precision@1 = {c['p1']}/{c['n']} (014b: {BASELINE_P1[0]}/"
             f"{BASELINE_P1[1]}). Reproduces: **{'yes' if c['reproduces'] else 'NO'}**."),
            (f"Questions whose vector top-5 set differs from the set 014b judged: "
             f"{len(c['differing'])} ({', '.join(c['differing']) or 'none'}). 014b used k=5 "
             "(ef_search 40); this run fetched 30 (ef_search 60), so small differences are "
             "legitimate. Not corrected.")]

    lost, rescued = regressions(sc, marks)
    out += ["", "## Regressions and rescues", "",
            f"- vector has an r in top 5, fused does not ({len(lost)}): {', '.join(lost) or 'none'}",
            f"- fused has an r, vector does not ({len(rescued)}): {', '.join(rescued) or 'none'}"]

    out += ["", "## Rank-1 displacement (vector rank-1 mark -> fused rank-1 mark)", "",
            "`-` no hits, `?` unjudged.", "", "| question | vector | fused |", "|---|---|---|"]
    pairs = rank1_pairs(sc, marks)
    out += [f"| {i} | {a} | {b}{' (changed)' if a != b else ''} |" for i, a, b in pairs]
    out += ["", "Transitions: " + ", ".join(f"{a}->{b}: {n}" for (a, b), n in
                                             sorted(Counter((a, b) for _, a, b in pairs).items()))]

    rc = r_chunk_ranks(sc, marks)
    pushed = [r for r in rc if r["vector"] and r["vector"] <= K and (r["fused"] is None)]
    out += ["", "## Where the relevant (`r`) chunks went", "",
            "Rank in each list (vector/keyword are 30 deep, fused is 5 deep; `-` = absent).", "",
            "| question | vector | keyword | fused | chunk |", "|---|---|---|---|---|"]
    out += [f"| {r['id']} | {r['vector'] or '-'} | {r['keyword'] or '-'} | {r['fused'] or '-'} | "
            f"{r['url'][:60]}#{r['chunk']} |" for r in rc]
    out += ["", (f"**{len(pushed)} r chunk(s) sat in vector's top 5 but were pushed out of the "
                 f"fused top 5**: {', '.join(sorted({r['id'] for r in pushed})) or 'none'}."
                 if pushed else "No r chunk in vector's top 5 was pushed out of the fused top 5.")]

    dist = keyword_contribution(sc, marks)
    out += ["", "## Keyword contribution (fused top-5 entries by source leg)", "",
            "| source | entries | r | p | n | unmarked |", "|---|---|---|---|---|---|"]
    for name, cnt in dist.items():
        out.append(f"| {name} | {sum(cnt.values())} | {cnt['r']} | {cnt['p']} | {cnt['n']} | "
                   f"{cnt['unmarked']} |")

    out += ["", "## Overlap vs outcome (hit@5 by number of chunks both legs returned)", "",
            "| overlap | questions | vector | keyword | fused |", "|---|---|---|---|---|"]
    for g, row in overlap_table(sc, marks).items():
        out.append(f"| {g} | {row['fused']['n']} | " + " | ".join(
            f"{row[m]['hit']}/{row[m]['n']}" for m in MODES) + " |")
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m eval.score", description=__doc__)
    p.add_argument("--results", type=Path, default=DEFAULT_RESULTS)
    p.add_argument("--verdicts", type=Path, nargs="+", default=DEFAULT_VERDICTS)
    p.add_argument("--baseline", type=Path, default=BASELINE_VERDICTS,
                   help="verdict file holding the set 014b's vector top-5 was judged on")
    p.add_argument("--modes", nargs="+", default=None,
                   help="score only these modes (default: every mode found in the results file)")
    p.add_argument("--out", type=Path, default=DEFAULT_OUT)
    p.add_argument("--force", action="store_true", help="overwrite an existing report")
    args = p.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if args.out.exists() and not args.force:
        print(f"error: {args.out} already exists. Pass --force to overwrite it.", file=sys.stderr)
        return 1
    try:
        results = json.loads(args.results.read_text(encoding="utf-8"))
        marks = load_verdicts(args.verdicts)
        questions = results["questions"]
        modes = infer_modes(questions)
        if args.modes:
            unknown = [m for m in args.modes if m not in modes]
            if unknown:
                raise ValueError(f"mode(s) {unknown} not in the results file (has {list(modes)})")
            modes = tuple(m for m in modes if m in args.modes)
        text = render(results, questions, marks, args.baseline, modes)
    except (ValueError, OSError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8")
    print("\n".join(coverage_lines(questions, marks, modes)))
    print("\n".join(headline(questions, marks, modes)))
    if modes == MODES:  # the fusion prose assumes the vector/keyword/fused legs
        print("\n".join(verdict_prose(questions, marks, results["provenance"])))
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
