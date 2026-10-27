"""Sanity checks for eval/questions/eval.jsonl (questions only: no answers, no judgements).

These guard the *shape* of the set so a later edit cannot silently unbalance it:
language mix, tune/holdout split, and triples that must not leak across the split.
"""

import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import pytest

QUESTIONS_DIR = Path(__file__).resolve().parent.parent / "eval" / "questions"
LANGS = {"ne", "en", "rn"}
EXPECTS = {"answerable", "thin", "not-in-corpus"}
SPLITS = {"tune", "holdout"}
REQUIRED = {
    "id", "question", "lang", "service", "expect", "note",
    "proposed_by", "chosen_by", "expected_url_substrings", "split",
}


def _load(name: str) -> list[dict]:
    path = QUESTIONS_DIR / name
    rows = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if line.strip():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:
                pytest.fail(f"{name} line {n} is not valid JSON: {exc}")
    return rows


@pytest.fixture(scope="module")
def rows():
    return _load("eval.jsonl")


def test_enough_rows_and_unique_ids(rows):
    assert len(rows) >= 60
    ids = [r["id"] for r in rows]
    assert len(ids) == len(set(ids))


def test_fields_and_allowed_values(rows):
    for r in rows:
        assert set(r) == REQUIRED, r["id"]
        assert r["lang"] in LANGS, r["id"]
        assert r["expect"] in EXPECTS, r["id"]
        assert r["split"] in SPLITS, r["id"]
        assert isinstance(r["question"], str) and r["question"].strip(), r["id"]
        assert isinstance(r["expected_url_substrings"], list), r["id"]


def test_labels_match_expect(rows):
    # Answerable/thin questions need at least one expected source to be scoreable;
    # not-in-corpus questions must have none (a label would contradict the class).
    for r in rows:
        if r["expect"] == "not-in-corpus":
            assert r["expected_url_substrings"] == [], r["id"]
        else:
            assert r["expected_url_substrings"], r["id"]


def test_labels_are_full_urls_without_duplicates(rows):
    for r in rows:
        labels = r["expected_url_substrings"]
        for label in labels:
            assert isinstance(label, str) and label.startswith("https://"), r["id"]
        assert len(labels) == len(set(labels)), r["id"]


def test_expect_counts(rows):
    # Pinned after the 2026-10-27 labelling/reclassification (017-2); change on purpose only.
    counts = Counter(r["expect"] for r in rows)
    assert counts["answerable"] + counts["thin"] == 47, counts
    assert counts["not-in-corpus"] == 19, counts


def test_smoke_rows_unchanged_apart_from_labelling(rows):
    # smoke.jsonl is a frozen snapshot. Since then the eval set gained a split, URL labels,
    # and 9 reclassifications (expect + a note suffix). Nothing else may drift.
    by_id = {r["id"]: r for r in rows}
    smoke = _load("smoke.jsonl")
    assert len(smoke) == 21
    for s in smoke:
        got = dict(by_id[s["id"]])
        got.pop("split")
        got.pop("expected_url_substrings")
        want = dict(s)
        want.pop("expected_url_substrings")
        if got["expect"] != want["expect"]:
            assert got["expect"] == "not-in-corpus", s["id"]
            assert got["note"].startswith(want["note"]), s["id"]
            want["expect"], want["note"] = got["expect"], got["note"]
        assert got == want, s["id"]


def test_language_mix(rows):
    counts = Counter(r["lang"] for r in rows)
    for lang in LANGS:
        assert counts[lang] / len(rows) >= 0.25, (lang, counts)


def test_split_balance(rows):
    share = sum(r["split"] == "tune" for r in rows) / len(rows)
    assert 0.45 <= share <= 0.55, share


def test_triples_stay_in_one_split(rows):
    groups = defaultdict(list)
    for r in rows:
        m = re.search(r"triple:([A-Za-z0-9_]+)", r["note"])
        if m:
            groups[m.group(1)].append(r)
    assert len(groups) >= 6
    for name, members in groups.items():
        assert {m["lang"] for m in members} == LANGS, name
        assert len({m["split"] for m in members}) == 1, name


def test_no_personal_data_patterns(rows):
    email = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
    # Phone-like: 7+ digits, optionally spaced/dashed (also Devanagari digits).
    phone = re.compile(r"(?:\+?[0-9०-९][\s-]?){7,}")
    passport = re.compile(r"PA\s?\d{7}", re.IGNORECASE)
    for r in rows:
        # Only the question text is user-facing input. Notes legitimately hold dates and
        # chunk counts, which look like phone numbers, so they get the email/passport check only.
        q, note = r["question"], r["note"]
        assert not phone.search(q), r["id"]
        for text in (q, note):
            assert not email.search(text), r["id"]
            assert not passport.search(text), r["id"]
