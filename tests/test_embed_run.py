"""Tests for rag/embed_run.py with a fake backend: no model, no network, no real data."""

from __future__ import annotations

import json
import math

import pytest

from rag import embed_run
from rag.embed_run import VectorCache, cache_key, embed_text, run_embedding

DIM = 4


class FakeBackend:
    name = "fake"
    model_name = "fake-model"
    dim = DIM
    device = "none"

    def __init__(self, on_batch=None):
        self.calls: list[list[str]] = []
        self.on_batch = on_batch

    def embed(self, texts, batch_size=None):
        self.calls.append(list(texts))
        if self.on_batch:
            self.on_batch(len(self.calls))
        # Deterministic unit vector derived from the text.
        out = []
        for t in texts:
            v = [float(len(t) % 7 + 1), float(len(t) % 5 + 1), 1.0, 0.5]
            n = math.sqrt(sum(x * x for x in v))
            out.append([x / n for x in v])
        return out


def make_chunks(n):
    return [
        {"text": f"text number {i}" + "x" * i, "embed_prefix": None, "token_count": i + 1}
        for i in range(n)
    ]


@pytest.fixture
def cache(tmp_path):
    c = VectorCache(tmp_path / "emb" / "cache.sqlite")
    yield c
    c.close()


def run(chunks, backend, cache, **kw):
    return run_embedding(chunks, backend, cache, revision="rev1", **kw)


def test_embed_text_prefix_and_plain():
    assert embed_text({"text": "body", "embed_prefix": "Office"}) == "Office\n\nbody"
    assert embed_text({"text": "body", "embed_prefix": None}) == "body"


def test_cache_key_changes_with_text_not_with_metadata():
    base = {"text": "body", "embed_prefix": None, "source_url": "u1", "province": None}
    other_meta = {**base, "source_url": "u2", "province": "Bagmati", "chunk_index": 9}
    assert cache_key(embed_text(base)) == cache_key(embed_text(other_meta))
    assert cache_key(embed_text(base)) != cache_key(embed_text({**base, "text": "body2"}))
    assert cache_key(embed_text(base)) != cache_key(embed_text({**base, "embed_prefix": "P"}))
    assert len(cache_key("x")) == 64


def test_embeds_all_then_second_run_is_a_noop(cache):
    chunks = make_chunks(10)
    r1 = run(chunks, FakeBackend(), cache, batch_size=4)
    assert (r1.embedded, r1.complete, cache.count()) == (10, True, 10)
    assert cache.bad_rows(DIM) == 0

    second = FakeBackend()
    r2 = run(chunks, second, cache, batch_size=4)
    assert (r2.embedded, r2.already_cached) == (0, 10)
    assert second.calls == []  # the model was never asked


def test_interrupted_run_keeps_committed_batches_and_resume_finishes(cache):
    chunks = make_chunks(10)
    stop = {"now": False}
    backend = FakeBackend(on_batch=lambda n: stop.update(now=(n == 2)))
    r1 = run(chunks, backend, cache, batch_size=3, should_stop=lambda: stop["now"])
    assert r1.interrupted and not r1.complete
    assert cache.count() == 6  # two committed batches of 3, nothing half-written
    assert cache.bad_rows(DIM) == 0

    resumed = FakeBackend()
    r2 = run(chunks, resumed, cache, batch_size=3)
    assert r2.complete and r2.embedded == 4 and cache.count() == 10
    assert sum(len(c) for c in resumed.calls) == 4  # only the missing ones


def test_failed_batch_is_skipped_and_reported(cache):
    class Flaky(FakeBackend):
        def embed(self, texts, batch_size=None):
            if len(self.calls) == 1:
                self.calls.append(texts)
                raise RuntimeError("boom")
            return super().embed(texts, batch_size)

    r = run(make_chunks(9), Flaky(), cache, batch_size=3)
    assert r.failed_batches == 1 and not r.complete
    assert r.embedded == 6 and cache.count() == 6


def test_stops_after_consecutive_failures(cache):
    class Broken(FakeBackend):
        def embed(self, texts, batch_size=None):
            self.calls.append(texts)
            raise MemoryError

    backend = Broken()
    r = run(make_chunks(30), backend, cache, batch_size=2)
    assert len(backend.calls) == embed_run.MAX_CONSECUTIVE_FAILURES and r.embedded == 0


def test_wrong_dimension_is_rejected_not_stored(cache):
    class WrongDim(FakeBackend):
        def embed(self, texts, batch_size=None):
            return [[1.0, 0.0] for _ in texts]

    r = run(make_chunks(3), WrongDim(), cache, batch_size=3)
    assert r.failed_batches == 1 and cache.count() == 0


def test_rows_from_other_weights_are_reembedded(cache):
    chunks = make_chunks(3)
    run_embedding(chunks, FakeBackend(), cache, revision="old")
    r = run_embedding(chunks, FakeBackend(), cache, revision="new")
    assert r.embedded == 3 and cache.count() == 3  # replaced, not duplicated
    assert cache.cached_keys("fake-model", "new") and not cache.cached_keys("fake-model", "old")


def test_identical_embedded_strings_share_one_vector(cache):
    assert run(make_chunks(1) * 3, FakeBackend(), cache).embedded == 1
    assert cache.count() == 1


def test_vector_roundtrips_as_float32(cache):
    cache.put_many([("k", [0.25, -0.5, 1.0, 0.0])], "m", "r")
    assert cache.get("k") == [0.25, -0.5, 1.0, 0.0]


def _write_chunks(root, site, rows):
    d = root / site / "run1" / "chunks"
    d.mkdir(parents=True)
    with (d / "chunks.jsonl").open("w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")


def test_main_dry_run_and_exit_codes(tmp_path, capsys):
    root = tmp_path / "processed"
    base = {"embed_prefix": None, "token_count": 5, "citation_urls": [], "title": None}
    _write_chunks(
        root,
        "a.gov.np",
        [
            {**base, "text": "one", "source_url": "https://a/1", "content_hash": "h1",
             "chunk_index": 0},
            {**base, "text": "tender", "source_url": "https://a/tender-x",
             "content_hash": "h2", "chunk_index": 0},
        ],
    )
    cache_path = tmp_path / "c.sqlite"
    assert embed_run.main(["--dry-run", "--processed-root", str(root)]) == 0
    assert "kept:                      1" in capsys.readouterr().out
    assert not cache_path.exists()  # dry run writes nothing

    # The fake is 4-dim, so the final 1024-dim check fails: exit 2, cache still written.
    args = ["--processed-root", str(root), "--cache", str(cache_path)]
    assert embed_run.main(args, backend=FakeBackend()) == 2
    assert embed_run.main(["--processed-root", str(tmp_path / "empty")]) == 1


def test_selection_report_subtotals_add_up_to_kept(capsys):
    """017c-2 added a drop rule without teaching the report about it, so the printed drops no
    longer summed to `kept`. Built from every RULE_* constant, so a fifth rule that is not
    printed fails here instead of silently."""
    from rag import selection

    rules = [v for k, v in vars(selection).items() if k.startswith("RULE_")]
    assert len(rules) >= 4
    decisions = [selection.Decision({"source_url": "u", "text": "t"}, True)]
    for i, rule in enumerate(rules):
        n = i + 2  # a different count per rule, so a swapped or missing line cannot cancel out
        skip = "tender" if rule == selection.RULE_CLASS else None
        decisions += [
            selection.Decision({"source_url": f"u{i}", "text": "t"}, False, rule, skip)
        ] * n

    embed_run._print_selection(len(decisions), decisions)
    lines = capsys.readouterr().out.splitlines()
    # "dropped by class, total" already contains the per-class lines, which are not added again.
    dropped = sum(
        int(line.rsplit(":", 1)[1])
        for line in lines
        if line.startswith("dropped") and not line.startswith("dropped, class")
    )
    assert dropped + 1 == len(decisions)
    assert any(line.startswith("kept:") and line.endswith(" 1") for line in lines)
