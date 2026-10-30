r"""Judging harness for answer quality (step 016c, passes F and A).

    python -m eval.judge_answers --worksheet     # readable Markdown for a human judge (reads the DB)
    python -m eval.judge_answers --template      # empty verdict skeleton, every verdict null
    python -m eval.judge_answers --score         # validate + tally the filled verdict file (JSON only)

This is MEASUREMENT tooling. It makes no model call and never constructs a provider (rag.ask
imports rag.llm, but nothing here builds a client): it cannot spend quota. It never writes a verdict itself. Deciding whether a claim is supported by its chunk is a
human judgement about Nepali government content, so every verdict is written as null and the
scorer reports a null as "not yet judged", never as a pass.

Claim scale (the meaning of the claim, not just the span, is what is judged):
    g  grounded     the cited chunk supports the claim's meaning
    p  overstated   supported, but the claim says more or less than the chunk does
    u  ungrounded   the cited chunk does not support the claim
    w  recombined   the numbers or entities are all in the chunk, but paired wrongly
    x  off-target   faithful to the cited chunk, but not an answer to this question:
                    right text, wrong actor or wrong scope (e.g. an employer walkthrough served
                    to a citizen). A serving failure, counted with u, never a pass.
Refusal scale (my addition; the brief gave none for refusals):
    c  correct      the retrieved chunks really do not answer the question
    m  missed       the retrieved chunks did answer it, so the model should not have refused
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

# Only parse_answer and retrieve are used: this module never constructs a provider or client.
from rag.answer import AnswerParseError, parse_answer
from rag.ask import normalise_question, retrieve

ROOT = Path(__file__).resolve().parent
DEFAULT_REPORT = ROOT / "reports" / "016b-answers.jsonl"
DEFAULT_WORKSHEET = ROOT / "reports" / "016c-worksheet.md"
DEFAULT_VERDICTS = ROOT / "verdicts" / "016c-claims.json"

# The index the 016b run was made against (the default for --run-counts). If the live counts
# differ, re-retrieved hits (which the rejected and refusal sections depend on) may not
# reproduce what the model saw.
RUN_COUNTS = (8495, 30894)  # (documents, chunks)
REFUSAL_K = 5

CLAIM_SCALE = {
    "g": "grounded: the cited chunk supports the claim's meaning",
    "p": "overstated or narrowed: supported, but the claim says more or less than the chunk does",
    "u": "ungrounded: the cited chunk does not support the claim",
    "w": "recombined: the numbers or entities are all present in the chunk, but paired wrongly",
    "x": ("off-target: faithful to the cited chunk, but not an answer to this question "
          "(right text, wrong actor or wrong scope)"),
}
REFUSAL_SCALE = {
    "c": "correct refusal: the retrieved chunks do not answer the question",
    "m": "missed: the retrieved chunks did answer the question; the model should not have refused",
}
PLACEHOLDER = "TODO_VERIFY"


class VerdictError(ValueError):
    """The verdict file does not match the report. The message lists every problem found."""


# ---------------------------------------------------------------- reading the report


def load_report(path: Path) -> list[dict]:
    rows = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def parse_rejected(raw: str) -> tuple[list[dict] | None, str]:
    """(claims, "") on success, (None, reason) when the raw text cannot be used.

    Never raises: one bad row must not stop the worksheet or the template."""
    try:
        data = parse_answer(raw)
    except AnswerParseError as exc:
        return None, str(exc)
    claims = data.get("claims")
    if not isinstance(claims, list) or not all(isinstance(c, dict) for c in claims):
        return None, "parsed JSON has no usable `claims` list"
    return claims, ""


def is_refusal(row: dict) -> bool:
    """A clean model abstention: abstained, with a reason, and no failed validation check.
    (A rejected answer is also `abstained` with a reason, but it carries problem codes.)"""
    return row.get("status") == "abstained" and bool(row.get("reason")) and not row.get("problem_codes")


def collect(rows: list[dict]) -> dict:
    """Split the report into the three things a human judges. Shared by the worksheet, the
    template and the scorer so they can never disagree on what exists."""
    served, rejected, refusals = [], [], []
    for row in rows:
        if row.get("status") == "answered":
            for n, claim in enumerate(row.get("claims", []), start=1):
                served.append({"row": row, "claim_index": n, "claim": claim})
        if row.get("rejected_raw"):
            claims, error = parse_rejected(row["rejected_raw"])
            rejected.append({"row": row, "claims": claims, "error": error})
        if is_refusal(row):
            refusals.append(row)
    return {"served": served, "rejected": rejected, "refusals": refusals}


# ---------------------------------------------------------------- the database (injectable)


class LocalStore:
    """Chunk text and index counts from the LOCAL database, over one read-only connection.

    Reuses rag.search._connect (db.migrate.get_target_url), so there is no second DSN path and
    the URL is never printed. The connection opens on first use, so --template and --score,
    which never touch this class, never need Postgres."""

    def __init__(self, target: str = "local"):
        self._target, self._conn = target, None

    def _c(self):
        if self._conn is None:
            from rag.search import _connect

            self._conn = _connect(self._target)
        return self._conn

    def counts(self) -> tuple[int, int]:
        c = self._c()
        docs = c.execute("select count(*) from documents").fetchone()[0]
        chunks = c.execute("select count(*) from chunks").fetchone()[0]
        return docs, chunks

    def fetch_chunk(self, source_url: str, chunk_index: int) -> dict | None:
        """Looked up by (source_url, chunk_index), the stable key (chunks.id changes on reload)."""
        row = self._c().execute(
            "select text, is_ocr, office_name, crawl_date, title from chunks "
            "where source_url = %s and chunk_index = %s limit 1",
            (source_url, chunk_index),
        ).fetchone()
        if row is None:
            return None
        text, is_ocr, office, crawled, title = row
        return {"text": text, "is_ocr": is_ocr, "office_name": office,
                "crawl_date": str(crawled)[:10], "title": title}

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None


# ---------------------------------------------------------------- the worksheet


def _fence(text: str) -> str:
    """Wrap text in a code fence longer than any backtick run inside it, so a chunk that itself
    contains ``` cannot break the Markdown layout."""
    longest = run = 0
    for ch in text:
        run = run + 1 if ch == "`" else 0
        longest = max(longest, run)
    bar = "`" * max(3, longest + 1)
    return f"{bar}\n{text}\n{bar}"


def _chunk_block(url: str, idx: int, fetch_chunk, label: str) -> list[str]:
    """One chunk: its metadata line plus the FULL text (a span alone cannot show meaning)."""
    chunk = fetch_chunk(url, idx)
    if chunk is None:
        return [f"- {label} {url} (chunk_index {idx})", "  - CHUNK NOT FOUND in the local database", ""]
    return [
        f"- {label} {url}",
        (f"  - chunk_index: {idx} | crawl_date: {chunk.get('crawl_date')} | "
         f"office_name: {chunk.get('office_name')} | is_ocr: {chunk.get('is_ocr')}"),
        "",
        _fence(chunk["text"]),
        "",
    ]


def _claim_lines(qid: str, question: str, n: int, claim: dict) -> list[str]:
    return [
        f"### {qid} claim {n}",
        f"- question: {question}",
        f"- claim_index: {n}",
        f"- claim: {claim.get('text')}",
        f"- span: {claim.get('span')}",
        f"- source_ids: {claim.get('source_ids')}",
        "",
    ]


def _safe_retrieve(row: dict, retrieve_fn, k: int):
    """(hits, "") or ([], error type name). Type only: never echo a message into the file.

    Re-retrieves the way the row was ANSWERED (its recorded mode and k), because the hits must
    match what the model saw. A row without `mode` is from the 016b report, which was vector."""
    try:
        return list(retrieve_fn(normalise_question(row["question"]), k=row.get("k", k),
                                mode=row.get("mode", "vector"), target="local")), ""
    except Exception as exc:  # noqa: BLE001 - one failed row must not kill the worksheet
        return [], type(exc).__name__


def _hit_lines(hits, fetch_chunk) -> list[str]:
    out: list[str] = []
    for rank, h in enumerate(hits, start=1):
        # The Hit already carries the text, but go through fetch_chunk so a served and a
        # re-retrieved chunk are shown identically and from the same source of truth.
        chunk = fetch_chunk(h.source_url, h.chunk_index)
        text = chunk["text"] if chunk else h.text
        out.append(f"- [{rank}] {h.source_url}")
        out.append(f"  - chunk_index: {h.chunk_index} | office_name: {h.office_name}")
        out.append("")
        out.append(_fence(text))
        out.append("")
    return out


def index_drift_warning(counts: tuple[int, int], expected: tuple[int, int] = RUN_COUNTS) -> str | None:
    if tuple(counts) == tuple(expected):
        return None
    return (f"**WARNING: the index has moved since the answer run.** It was run against "
            f"{expected[0]} documents / {expected[1]} chunks; the database now has "
            f"{counts[0]} / {counts[1]}. Re-retrieved hits below may not reproduce what the "
            f"model saw, and a served claim's chunk may have changed.")


def build_worksheet(rows: list[dict], *, fetch_chunk, retrieve_fn, counts: tuple[int, int],
                    expected_counts: tuple[int, int] = RUN_COUNTS, report_name: str = "") -> str:
    items = collect(rows)
    # Neutral title: the same builder serves every report, so name the report, not a step.
    out = [f"# Answer-quality worksheet: {report_name}".rstrip(": "), ""]
    out.append(f"- documents: {counts[0]}")
    out.append(f"- chunks: {counts[1]}")
    out.append(f"- the answer run used: {expected_counts[0]} documents / {expected_counts[1]} chunks")
    warning = index_drift_warning(counts, expected_counts)
    if warning:
        out += ["", warning]
    out += ["", "Claim scale: " + "; ".join(f"`{k}` {v}" for k, v in CLAIM_SCALE.items()),
            "", "Refusal scale: " + "; ".join(f"`{k}` {v}" for k, v in REFUSAL_SCALE.items()), ""]

    out += [f"## 1. Served claims ({len(items['served'])})", ""]
    for it in items["served"]:
        row, claim = it["row"], it["claim"]
        out += _claim_lines(row["id"], row["question"], it["claim_index"], claim)
        by_id = {s["source_id"]: s for s in row.get("sources", [])}
        for sid in claim.get("source_ids", []):
            src = by_id.get(sid)
            if src is None:
                out += [f"- source [{sid}]: not in this row's `sources`", ""]
                continue
            out += _chunk_block(src["source_url"], src["chunk_index"], fetch_chunk, f"source [{sid}]")

    out += [f"## 2. Rejected claims (rows with rejected_raw: {len(items['rejected'])})", ""]
    for it in items["rejected"]:
        row = it["row"]
        out += [f"### {row['id']} (rejected by the grounding validator)",
                f"- question: {row['question']}",
                f"- problems: {', '.join(row.get('problem_codes', []))}", ""]
        if it["claims"] is None:
            out += [f"**rejected_raw could not be parsed ({it['error']}); no claims to show.**", ""]
            continue
        hits, err = _safe_retrieve(row, retrieve_fn, REFUSAL_K)
        for n, claim in enumerate(it["claims"], start=1):
            out += _claim_lines(row["id"], row["question"], n, claim)
        note = (f"Top-{row.get('k', REFUSAL_K)} hits re-retrieved offline (a claim's source_ids index into this "
                "list; sources is empty for a rejected row):")
        out += [note, ""]
        out += _hit_lines(hits, fetch_chunk) if hits else [f"re-retrieval failed ({err or 'no hits'})", ""]

    out += [f"## 3. Partial-coverage refusals ({len(items['refusals'])})", ""]
    for row in items["refusals"]:
        out += [f"### {row['id']}", f"- question: {row['question']}",
                f"- abstain_reason: {row['reason']}", ""]
        hits, err = _safe_retrieve(row, retrieve_fn, REFUSAL_K)
        out += ([f"Top-{row.get('k', REFUSAL_K)} hits (re-retrieved offline):", ""] + _hit_lines(hits, fetch_chunk)
                if hits else [f"re-retrieval failed ({err or 'no hits'})", ""])
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- the verdict template


def build_template(rows: list[dict]) -> dict:
    """A skeleton with every verdict null. Entries are LISTS, not dicts keyed by claim, so a
    duplicated entry survives json.loads and the scorer can reject it instead of it silently
    collapsing into one."""
    items = collect(rows)
    claims = [{"question_id": it["row"]["id"], "claim_index": it["claim_index"],
               "verdict": None, "note": ""} for it in items["served"]]
    rejected = [{"question_id": it["row"]["id"], "claim_index": n, "verdict": None, "note": ""}
                for it in items["rejected"] if it["claims"] is not None
                for n in range(1, len(it["claims"]) + 1)]
    refusals = [{"question_id": r["id"], "verdict": None, "note": ""} for r in items["refusals"]]
    return {
        "provenance": {
            "judged_by": PLACEHOLDER,
            "human_verified": False,
            "judged_for": PLACEHOLDER,
            "judged_from": PLACEHOLDER,
            "scale": dict(CLAIM_SCALE),
            "refusal_scale": dict(REFUSAL_SCALE),
        },
        "claims": claims,
        "rejected_claims": rejected,
        "refusals": refusals,
    }


def write_template(rows: list[dict], path: Path, *, force: bool = False) -> None:
    path = Path(path)
    if path.exists() and not force:
        # A filled-in verdict file is hand-written data: never clobber it by default.
        raise FileExistsError(f"{path} already exists; pass --force to overwrite it")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(build_template(rows), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- validation and scoring


def _check_group(name: str, entries, expected: set, codes: dict, errors: list[str], keyf) -> list:
    """Strict check of one list of entries against the keys the report says must exist."""
    seen: set = set()
    if not isinstance(entries, list):
        errors.append(f"{name}: must be a list of entries")
        return []
    for e in entries:
        try:
            key = keyf(e)
            hash(key)  # a hand-edited list/dict question_id is unhashable and would crash `in seen`
        except (KeyError, TypeError):
            errors.append(f"{name}: malformed entry {e!r}")
            continue
        if key in seen:
            errors.append(f"{name}: duplicate entry for {key}")
        seen.add(key)
        if key not in expected:
            errors.append(f"{name}: entry for {key} refers to something that is not in the report")
        v = e.get("verdict")
        # isinstance first: an unhashable verdict (a list) would crash the `in codes` lookup.
        if v is not None and not (isinstance(v, str) and v in codes):
            errors.append(f"{name}: unknown verdict {v!r} for {key} (allowed: {', '.join(codes)})")
    for key in sorted(expected - seen, key=str):
        errors.append(f"{name}: no entry for {key}")
    return entries


def validate(rows: list[dict], verdicts: dict) -> dict:
    """Raise VerdictError listing EVERY problem, else return the entry lists."""
    items = collect(rows)
    errors: list[str] = []
    if not isinstance(verdicts, dict):
        raise VerdictError("verdict file is invalid:\n  top-level JSON value must be an object")

    def claim_key(e):
        return (e["question_id"], e["claim_index"])

    exp_claims = {(i["row"]["id"], i["claim_index"]) for i in items["served"]}
    exp_rej = {(i["row"]["id"], n) for i in items["rejected"] if i["claims"] is not None
               for n in range(1, len(i["claims"]) + 1)}
    exp_ref = {r["id"] for r in items["refusals"]}
    out = {
        "claims": _check_group("claims", verdicts.get("claims"), exp_claims, CLAIM_SCALE, errors, claim_key),
        "rejected_claims": _check_group("rejected_claims", verdicts.get("rejected_claims", []), exp_rej,
                                        CLAIM_SCALE, errors, claim_key),
        "refusals": _check_group("refusals", verdicts.get("refusals"), exp_ref, REFUSAL_SCALE, errors,
                                 lambda e: e["question_id"]),
    }
    if errors:
        raise VerdictError("verdict file is invalid:\n  " + "\n  ".join(errors))
    return out


def score(rows: list[dict], verdicts: dict) -> str:
    groups = validate(rows, verdicts)
    lines = []

    def tally(entries):
        return Counter(e["verdict"] for e in entries)

    claims, rejected, refusals = groups["claims"], groups["rejected_claims"], groups["refusals"]
    c = tally(claims)
    unjudged = c[None]
    lines.append(f"Served claims: {len(claims)}")
    for code in CLAIM_SCALE:
        lines.append(f"  {code}: {c[code]}")
    lines.append(f"  not yet judged: {unjudged}")
    lines.append(f"UNGROUNDED (u): {c['u']}")
    lines.append(f"RECOMBINED (w): {c['w']}")
    lines.append(f"OFF-TARGET (x): {c['x']}")
    # x is faithful to its chunk yet still misleads the user, so it must not hide behind a
    # "0 ungrounded" headline. u stays on its own line so it remains comparable across runs.
    lines.append(f"SHOULD NOT HAVE BEEN SERVED (u + x): {c['u'] + c['x']}")
    flagged = sorted({e["question_id"] for e in claims if e["verdict"] in ("u", "w", "x")})
    lines.append("Questions with a u, w or x claim: " + (", ".join(flagged) or "none"))

    r = tally(rejected)
    lines.append(f"Rejected claims: {len(rejected)} (" + ", ".join(f"{k}={r[k]}" for k in CLAIM_SCALE)
                 + f", not yet judged={r[None]})")
    f = tally(refusals)
    lines.append(f"Refusals: {len(refusals)} (correct c={f['c']}, missed m={f['m']}, "
                 f"not yet judged={f[None]})")
    missed = sorted(e["question_id"] for e in refusals if e["verdict"] == "m")
    lines.append("Questions with a missed refusal: " + (", ".join(missed) or "none"))

    total_unjudged = unjudged + r[None] + f[None]
    if total_unjudged:
        lines.append("")
        lines.append(f"INCOMPLETE: {total_unjudged} entries are not yet judged. "
                     "These numbers are NOT a result until that is 0.")
    return "\n".join(lines)


# ---------------------------------------------------------------- CLI


def parse_run_counts(text: str) -> tuple[int, int]:
    """'DOCS,CHUNKS' -> (docs, chunks); argparse turns the ValueError into a clean exit 2."""
    try:
        docs, chunks = (int(p) for p in text.split(","))
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected DOCS,CHUNKS as two integers, got {text!r}") from None
    if docs <= 0 or chunks <= 0:  # an index with no documents/chunks is a typo, not a real run
        raise argparse.ArgumentTypeError(f"DOCS and CHUNKS must be positive integers, got {text!r}")
    return docs, chunks


def main(argv: list[str] | None = None, *, store=None, retrieve_fn=retrieve) -> int:
    parser = argparse.ArgumentParser(prog="python -m eval.judge_answers", description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--worksheet", action="store_true", help="write the Markdown worksheet (reads the DB)")
    mode.add_argument("--template", action="store_true", help="write a verdict skeleton, all verdicts null")
    mode.add_argument("--score", action="store_true", help="validate and tally the verdict file (JSON only)")
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--out", type=Path, help="worksheet output path")
    parser.add_argument("--verdicts", type=Path, default=DEFAULT_VERDICTS)
    parser.add_argument("--force", action="store_true", help="--template: overwrite an existing verdict file")
    parser.add_argument("--target", choices=["local", "hosted"], default="local")
    parser.add_argument("--run-counts", type=parse_run_counts, default=RUN_COUNTS, metavar="DOCS,CHUNKS",
                        help="index size the answer run used (default: the 016b run)")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    rows = load_report(args.report)

    if args.template:
        try:
            write_template(rows, args.verdicts, force=args.force)
        except FileExistsError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        print(f"template: {args.verdicts} (every verdict is null; judge them by hand)")
        return 0

    if args.score:
        try:
            verdicts = json.loads(Path(args.verdicts).read_text(encoding="utf-8"))
            print(score(rows, verdicts))
        except (VerdictError, OSError, json.JSONDecodeError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        return 0

    own_store = store is None
    store = store or LocalStore(args.target)
    try:
        counts = store.counts()  # read once, at build time, and recorded in the worksheet header
        text = build_worksheet(rows, fetch_chunk=store.fetch_chunk, retrieve_fn=retrieve_fn, counts=counts,
                               expected_counts=args.run_counts, report_name=args.report.name)
    finally:
        if own_store:
            store.close()
    out = args.out or DEFAULT_WORKSHEET
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(f"worksheet: {out}")
    if index_drift_warning(counts, args.run_counts):
        print("WARNING: index counts differ from the answer run; see the worksheet header.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
