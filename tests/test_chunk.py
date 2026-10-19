"""Offline tests for processing/chunk.py and chunk_run.py (step 012).

The tokenizer is replaced by a fake that counts whitespace-separated words, so the tests are fast
and need no model; the size constants are shrunk with monkeypatch so a short text exercises every
level of the split ladder. Text is generic filler, not government facts.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from processing import chunk, chunk_run
from processing.extract_run import ExtractionError


def words(s: str) -> int:
    return len(s.split())


@pytest.fixture
def small(monkeypatch):
    """TARGET 20 words, overlap 4, cap 40."""
    monkeypatch.setattr(chunk, "TARGET_TOKENS", 20)
    monkeypatch.setattr(chunk, "OVERLAP_TOKENS", 4)
    monkeypatch.setattr(chunk, "MAX_TOKENS", 40)
    monkeypatch.setattr(chunk, "ATOM_LIMIT", 36)  # MAX - OVERLAP, fixed at import time


def lines_text(n_lines: int = 40, width: int = 6) -> str:
    rows = (" ".join(f"शब्द{i}x{j}" for j in range(width)) for i in range(n_lines))
    return "\n".join(rows) + "\n"


def rebuild(chunks) -> str:
    """The round trip: drop each chunk's carried overlap and concatenate."""
    return "".join(c.text[c.overlap_chars :] for c in sorted(chunks, key=lambda c: c.index))


SENTENCES = " ".join(f"वाक्य {i} यहाँ छ।" if i % 2 else f"What is {i}? Yes." for i in range(40))

ROUND_TRIP_TEXTS = [
    lines_text(),
    "पहिलो खण्ड\nदोस्रो पङ्क्ति\n\n\nदोस्रो खण्ड " + "शब्द " * 30 + "\n\nअन्तिम\n",
    SENTENCES + " ",  # one long line: sentences, trailing space
    "no newline at the end " * 15,
    "\n\nleading blank lines\n" + "word " * 50,
]


@pytest.mark.parametrize("text", ROUND_TRIP_TEXTS)
def test_round_trip_reproduces_the_input_exactly(small, text):
    chunks = chunk.chunk_text(text, words)
    assert len(chunks) > 1
    assert rebuild(chunks) == text
    assert chunks[0].overlap_chars == 0
    assert [c.index for c in chunks] == list(range(len(chunks)))
    assert chunks[-1].split_reason == chunk.END_OF_RECORD


def test_round_trip_with_the_real_default_sizes():
    text = lines_text(400, 12)  # ~4,800 words
    chunks = chunk.chunk_text(text, words)
    assert rebuild(chunks) == text
    assert all(c.token_count <= chunk.MAX_TOKENS for c in chunks)


def test_danda_between_digits_is_not_a_sentence_end():
    # The danda is a numeric separator here: a fiscal year and a date.
    assert chunk._split_sentences("आर्थिक वर्ष २०८३।०८४ मा। अर्को") == [
        "आर्थिक वर्ष २०८३।०८४ मा। ",
        "अर्को",
    ]
    assert chunk._split_sentences("मिति २०८२।१२।०४ हो") == ["मिति २०८२।१२।०४ हो"]
    assert chunk._split_sentences("2083।084 ok") == ["2083।084 ok"]
    # A danda with a letter on one side still ends a sentence, and so do ? ! and ". ".
    assert chunk._split_sentences("छ।२०८३ x") == ["छ।", "२०८३ x"]
    assert chunk._split_sentences("a? b! c. d 2.5 e") == ["a? ", "b! ", "c. ", "d 2.5 e"]


def test_split_reason_names_the_boundary_that_ended_the_chunk(small):
    # Blocks of 12 words: two never fit one chunk, so each chunk ends on a block boundary.
    block = " ".join(["शब्द"] * 12)
    chunks = chunk.chunk_text(f"{block}\n\n{block}\n\n{block}", words)
    assert [c.split_reason for c in chunks] == [chunk.BLOCK, chunk.BLOCK, chunk.END_OF_RECORD]
    # A single line of short sentences is cut at sentence ends.
    by_sentence = chunk.chunk_text(SENTENCES, words)
    assert [c.split_reason for c in by_sentence[:-1]] == [chunk.SENTENCE] * (len(by_sentence) - 1)
    assert by_sentence[-1].split_reason == chunk.END_OF_RECORD
    # 60 words with no sentence end (over the atom limit) become three 20-word hard windows.
    hard = chunk.chunk_text(" ".join(f"w{i}" for i in range(60)), words)
    assert [c.split_reason for c in hard] == [
        chunk.TOKEN_WINDOW,
        chunk.TOKEN_WINDOW,
        chunk.END_OF_RECORD,
    ]


def test_overlap_never_splits_a_word(small):
    text = lines_text(30, 7)  # 7-word lines are longer than the 4-token overlap
    chunks = chunk.chunk_text(text, words)
    assert any(c.overlap_chars for c in chunks), "the fixture must exercise the overlap"
    pos = 0
    for c in chunks:
        start = pos - c.overlap_chars
        if c.overlap_chars:
            assert text[start:pos] == c.text[: c.overlap_chars]
            # It begins at a word start: the text start, or right after whitespace.
            assert start == 0 or text[start - 1].isspace()
            assert not text[start].isspace()
            assert words(c.text[: c.overlap_chars]) <= chunk.OVERLAP_TOKENS
        pos += len(c.text) - c.overlap_chars


def test_overlap_is_aligned_to_a_line_when_the_window_holds_one(monkeypatch):
    monkeypatch.setattr(chunk, "TARGET_TOKENS", 12)
    monkeypatch.setattr(chunk, "OVERLAP_TOKENS", 5)
    text = "".join(f"a{i} b{i} c{i}\n" for i in range(12))  # 3-word lines
    chunks = chunk.chunk_text(text, words)
    for c in chunks[1:]:
        overlap = c.text[: c.overlap_chars]
        assert overlap.endswith("\n")
        assert overlap.startswith(("a", "b", "c")) and overlap.count("\n") == 1  # one whole line
    assert rebuild(chunks) == text


def test_hard_windows_stay_within_the_target_and_end_between_words(small):
    pathological = " ".join(f"w{i}" for i in range(500))  # one 500-word "sentence"
    chunks = chunk.chunk_text(pathological, words)
    assert rebuild(chunks) == pathological
    assert all(c.windowed and not c.over_cap for c in chunks)
    assert all(c.token_count <= chunk.MAX_TOKENS for c in chunks)
    assert all(c.text.endswith(" ") for c in chunks[:-1])  # cut after a word, never inside one


@pytest.mark.parametrize("text", ["   " + "alpha " * 100, "head line\n    " + "alpha " * 100])
def test_hard_windows_keep_leading_whitespace(small, text):
    # findall used to skip a leading run of spaces, which shifted every later offset.
    assert "".join(chunk._hard_windows(text, words)) == text
    assert rebuild(chunk.chunk_text(text, words)) == text


def test_an_empty_window_list_does_not_crash(small, monkeypatch):
    monkeypatch.setattr(chunk, "_hard_windows", lambda text, count: [])
    chunk.chunk_text(" ".join(f"w{i}" for i in range(60)), words)  # must not raise IndexError


def test_overlap_is_dropped_when_it_would_push_a_chunk_over_the_cap(monkeypatch):
    monkeypatch.setattr(chunk, "TARGET_TOKENS", 20)
    monkeypatch.setattr(chunk, "OVERLAP_TOKENS", 6)
    monkeypatch.setattr(chunk, "MAX_TOKENS", 24)
    monkeypatch.setattr(chunk, "ATOM_LIMIT", 18)

    def count(s: str) -> int:
        # Not additive on purpose: a string holding two newlines costs 10 extra, as real
        # tokenizer counts of joined pieces can differ from the sum of the pieces.
        return len(s.split()) + (10 if s.count("\n") >= 2 else 0)

    text = "".join(" ".join(f"l{i}w{j}" for j in range(12)) + "\n" for i in range(3))
    chunks = chunk.chunk_text(text, count)
    assert rebuild(chunks) == text
    # Overlap + the next line would count 28 > 24, so the overlap is dropped and the chunk is
    # just the line (12 tokens), not flagged as over the cap.
    assert [c.overlap_chars for c in chunks] == [0, 0, 0]
    assert [c.token_count for c in chunks] == [12, 12, 12]
    assert not any(c.over_cap for c in chunks)


def test_overlap_never_starts_before_the_previous_chunks_own_text(small):
    big = " ".join(f"b{i}" for i in range(18))
    short = "s0 s1 s2"
    text = f"{big}\n{short}\n{big}\n"
    chunks = chunk.chunk_text(text, words)
    assert [c.text[c.overlap_chars :] for c in chunks][:2] == [f"{big}\n", f"{short}\n"]
    new_start = pos = 0
    for c in chunks:
        start = pos - c.overlap_chars
        assert start >= new_start  # the floor: never into the overlap before it
        new_start, pos = pos, pos + len(c.text) - c.overlap_chars
    # The chunk after the short one carries at most the short line, though 4 tokens would fit more:
    # the rest would be the big line's tail, which the previous overlap already covered.
    assert chunks[2].text[: chunks[2].overlap_chars] == f"{short}\n"


def test_a_single_word_longer_than_the_cap_is_kept_whole_and_flagged(small):
    word = "z" * 100
    chunks = chunk.chunk_text(word, len)  # here 1 character = 1 token
    assert [c.text for c in chunks] == [word]
    assert chunks[0].over_cap


# ----------------------------------------------------------------------------- chunk_all ----------


def plan_entry(url: str, **over) -> dict:
    entry = {
        "url": url,
        "title_hint": "Some title",
        "authoritative_text": "text",
        "include_in_chunking": True,
        "reason": "unique_text",
        "holds_shared_body": False,
        "strip_block_shas": [],
        "duplicate_urls": [],
        "shared_body_carrier_urls": [],
    }
    entry.update(over)
    return entry


def tag_for(sha: str, url: str, **over) -> dict:
    tag = {
        "content_hash": sha,
        "source_url": url,
        "title": "Some title",
        "crawl_date": "2026-01-01T00:00:00+00:00",
        "office_name_ne": "TODO_VERIFY_ne",
        "office_name_en": "TODO_VERIFY_en",
        "government_level": "federal",
        "province": None,
        "district": None,
        "local_level": None,
        "language": "ne",
        "is_ocr": False,
        "document_type": None,
    }
    tag.update(over)
    return tag


def make_plan(entries: dict[str, dict]) -> dict:
    return {"counts": {"reasons": {e["reason"]: 1 for e in entries.values()}}, "records": entries}


LONG = lines_text(30, 7)


def test_shared_body_chunks_carry_every_carrier_url(small):
    carriers = ["https://x.test/c2", "https://x.test/c1"]
    plan = make_plan(
        {
            "a": plan_entry(
                "https://x.test/owner",
                holds_shared_body=True,
                duplicate_urls=["https://x.test/dup"],
                shared_body_carrier_urls=carriers,
            ),
            "b": plan_entry("https://x.test/c1"),
        }
    )
    tags = {"a": tag_for("a", "https://x.test/owner"), "b": tag_for("b", "https://x.test/c1")}
    rows, skipped, review, _ = chunk.chunk_all(plan, tags, {"a": LONG, "b": LONG}, words)
    owner = [r for r in rows if r["content_hash"] == "a"]
    other = [r for r in rows if r["content_hash"] == "b"]
    assert len(owner) > 1 and not skipped and not review
    expected = sorted(["https://x.test/owner", "https://x.test/dup", *carriers])
    assert all(r["citation_urls"] == expected and r["from_shared_body"] for r in owner)
    # A carrier cites only its own page, and its chunks are not "from the shared body".
    assert all(r["citation_urls"] == ["https://x.test/c1"] for r in other)
    assert not any(r["from_shared_body"] for r in other)
    # Ordered by (content_hash, chunk_index); metadata copied verbatim; text is never prefixed.
    keys = [(r["content_hash"], r["chunk_index"]) for r in rows]
    assert keys == sorted(keys)
    assert owner[0]["embed_prefix"] == "Some title — TODO_VERIFY_ne"
    assert owner[0]["text"].startswith("शब्द0x0")
    assert owner[0]["office_name_en"] == "TODO_VERIFY_en" and owner[0]["province"] is None


def test_no_title_means_no_embed_prefix(small):
    plan = make_plan({"a": plan_entry("https://x.test/a", title_hint=None)})
    tags = {"a": tag_for("a", "https://x.test/a", title=None)}
    rows, _, _, _ = chunk.chunk_all(plan, tags, {"a": LONG}, words)
    assert rows[0]["embed_prefix"] is None


def test_record_below_the_letter_floor_makes_no_chunk_and_is_skipped(small):
    plan = make_plan(
        {
            "stub": plan_entry("https://x.test/stub"),
            "blank": plan_entry("https://x.test/blank"),
            "out": plan_entry(
                "https://x.test/out", include_in_chunking=False, reason="quarantined"
            ),
            "ok": plan_entry("https://x.test/ok"),
        }
    )
    tags = {s: tag_for(s, f"https://x.test/{s}") for s in ("stub", "blank", "ok")}
    texts = {"stub": "No contents found.", "blank": " \n\n ", "ok": LONG}
    rows, skipped, review, _ = chunk.chunk_all(plan, tags, texts, words)
    assert {r["content_hash"] for r in rows} == {"ok"}
    assert skipped == {
        "stub": {"source_url": "https://x.test/stub", "reason": "below_letter_floor"},
        "blank": {"source_url": "https://x.test/blank", "reason": "empty_after_strip"},
        "out": {"source_url": "https://x.test/out", "reason": "quarantined"},
    }
    assert review == []
    index = chunk.build_index(rows, skipped)
    assert index["counts"]["records_skipped_by_reason"] == {
        "below_letter_floor": 1,
        "empty_after_strip": 1,
        "quarantined": 1,
    }
    assert index["counts"]["estimated_vector_bytes"] == len(rows) * 2048


def test_a_planned_record_without_tags_raises_instead_of_defaulting(small):
    plan = make_plan({"a": plan_entry("https://x.test/a")})
    with pytest.raises(chunk.ChunkError, match="tags.json"):
        chunk.chunk_all(plan, {}, {"a": LONG}, words)
    broken = tag_for("a", "https://x.test/a")
    del broken["crawl_date"]
    with pytest.raises(chunk.ChunkError, match="crawl_date"):
        chunk.chunk_all(plan, {"a": broken}, {"a": LONG}, words)


def test_a_plan_with_pipeline_gaps_is_refused(small):
    plan = make_plan(
        {"a": plan_entry("https://x.test/a", include_in_chunking=False, reason="ocr_missing")}
    )
    with pytest.raises(chunk.ChunkError, match="ocr_missing"):
        chunk.chunk_all(plan, {}, {}, words)


# --------------------------------------------------------------------------------- the CLI ----------


def fake_run(tmp_path: Path, tags_records: dict) -> Path:
    run_dir = tmp_path / "processed" / "x.gov.test" / "2026-01-01T000000Z"
    (run_dir / "dedup").mkdir(parents=True)
    (run_dir / "metadata").mkdir()
    plan = make_plan({"a": plan_entry("https://x.test/a")})
    (run_dir / "dedup" / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    (run_dir / "metadata" / "tags.json").write_text(
        json.dumps({"records": tags_records}), encoding="utf-8"
    )
    return run_dir


def test_cli_writes_deterministic_files(small, tmp_path, monkeypatch):
    run_dir = fake_run(tmp_path, {"a": tag_for("a", "https://x.test/a")})
    monkeypatch.setattr(chunk_run, "authoritative_texts", lambda *a: {"a": LONG})
    root, raw = tmp_path / "processed", tmp_path / "raw"
    chunks_dir, index, review = chunk_run.run(run_dir, root, raw, words)
    first = (chunks_dir / "chunks.jsonl").read_bytes()
    chunk_run.run(run_dir, root, raw, words)
    assert (chunks_dir / "chunks.jsonl").read_bytes() == first
    rows = [json.loads(line) for line in first.decode("utf-8").splitlines()]
    rebuilt = "".join(r["text"][r["overlap_chars"] :] for r in rows)
    assert rebuilt == LONG
    assert index["counts"]["chunks"] == len(rows) and review == []
    assert {p.name for p in chunks_dir.iterdir()} == {"chunks.jsonl", "skipped.json", "index.json"}


def test_cli_exit_1_writes_no_chunks_dir_when_tags_are_missing(
    small, tmp_path, monkeypatch, capsys
):
    run_dir = fake_run(tmp_path, {})
    monkeypatch.setattr(chunk_run, "authoritative_texts", lambda *a: {"a": LONG})
    monkeypatch.setattr(chunk_run, "processed_root", lambda: tmp_path / "processed")
    assert chunk_run.main([str(run_dir)]) == 1
    assert not (run_dir / "chunks").exists()
    assert "tags.json" in capsys.readouterr().err


def test_cli_refuses_a_run_directory_outside_the_processed_root(small, tmp_path):
    run_dir = fake_run(tmp_path, {})
    with pytest.raises(ExtractionError) as err:
        chunk_run.run(run_dir, tmp_path / "elsewhere", tmp_path / "raw", words)
    # Names both the directory given and the one it would have worked on.
    assert str(run_dir.resolve()) in str(err.value)
    assert str(tmp_path / "elsewhere") in str(err.value)


def run_main(tmp_path, monkeypatch, text, counter):
    run_dir = fake_run(tmp_path, {"a": tag_for("a", "https://x.test/a")})
    monkeypatch.setattr(chunk_run, "authoritative_texts", lambda *a: {"a": text})
    monkeypatch.setattr(chunk_run, "processed_root", lambda: tmp_path / "processed")
    monkeypatch.setattr(chunk_run, "bge_m3_token_counter", lambda: counter)
    return chunk_run.main([str(run_dir)]), run_dir


def test_main_exits_0_and_reports_windowing_as_data(small, tmp_path, monkeypatch, capsys):
    text = " ".join(f"w{i}" for i in range(60))  # uses the hard window, which is not an error
    code, run_dir = run_main(tmp_path, monkeypatch, text, words)
    assert code == 0
    index = json.loads((run_dir / "chunks" / "index.json").read_text(encoding="utf-8"))
    assert index["counts"]["records_with_token_window"] == 1
    assert index["counts"]["chunks_from_token_window"] == 3
    assert index["token_window_records"]["a"]["source_url"] == "https://x.test/a"
    assert "hard token window used by 1" in capsys.readouterr().out


def test_main_exits_2_only_when_a_chunk_is_over_the_cap(small, tmp_path, monkeypatch, capsys):
    code, run_dir = run_main(tmp_path, monkeypatch, "z" * 100, len)  # one unbreakable word
    assert code == 2
    assert (run_dir / "chunks" / "chunks.jsonl").is_file()  # still written
    assert "more than 40 tokens" in capsys.readouterr().out
