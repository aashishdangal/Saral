"""Tests for rag/ask.py and eval/run_answers.py (step 016b-2). Offline: every model is a fake.

No test touches the network, the database or the real answer cache (data/cache/answers.sqlite):
hits are injected, the cache lives in tmp_path, retries never sleep.
Fixture content is fictional on purpose (CLAUDE.md: never invent government facts).
"""

from __future__ import annotations

import functools
import json
import traceback
from datetime import date, datetime

import pytest

from eval import run_answers
from rag import ask
from rag.answer import PROMPT_VERSION, Decision
from rag.answer_cache import AnswerCache, cache_key
from rag.ask import answer_question, main, normalise_question, render
from rag.language import QueryLanguage
from rag.llm import RETRY_MAX_ATTEMPTS, ErrorKind, LLMError, LLMResponse, RetryingProvider
from rag.search import Hit

QUESTION = "सेवा शुल्क कति लाग्छ?"
CHUNK_TEXT_1 = "सेवा शुल्क रु. १००० लाग्छ।\nआवेदन फारम बुझाउनुपर्छ।"
CHUNK_TEXT_2 = "आवश्यक कागजात: फोटो २ प्रति र परिचयपत्र।"


def make_hit(n: int, text: str, crawl: date) -> Hit:
    return Hit(
        chunk_id=n, score=0.5, text=text, source_url=f"https://example.invalid/{n}",
        citation_urls=None, crawl_date=crawl, office_name=f"नमुना कार्यालय {n} TODO_VERIFY",
        office_name_en=None, title=f"Sample page {n}", document_type="service", is_ocr=False,
        language="ne", chunk_index=0, token_count=None,
    )


def hits():
    return [
        make_hit(1, CHUNK_TEXT_1, date(2026, 10, 1)),
        make_hit(2, CHUNK_TEXT_2, date(2026, 9, 15)),
        make_hit(3, "यो कार्यालय आइतबारदेखि शुक्रबारसम्म खुल्छ।", date(2026, 8, 2)),
    ]


def claim(ids=(1,), span="सेवा शुल्क रु. १००० लाग्छ", text="सेवा शुल्क रु. १००० लाग्छ"):  # asserts its span's number (016c rule 7a)
    return {"text": text, "source_ids": list(ids), "span": span}


def answer_json(claims=None, **over):
    base = {"abstained": False, "language": "ne", "claims": claims or [claim()], "abstain_reason": None}
    base.update(over)
    return json.dumps(base, ensure_ascii=False)


class FakeProvider:
    def __init__(self, text="", error=None):
        self.text, self.error, self.calls = text, error, 0

    def generate(self, prompt):
        self.calls += 1
        if self.error is not None:
            raise self.error
        return LLMResponse(text=self.text, model="fake-model", prompt_tokens=None,
                           response_tokens=None, latency_ms=7)


class ExplodingProvider:
    def generate(self, prompt):
        raise AssertionError("the provider must not be called here")


class ExplodingCache:
    def get(self, *a, **k):
        raise AssertionError("the cache must not be touched here")

    put = get


@pytest.fixture(autouse=True)
def no_retry_sleep(monkeypatch):
    # RetryingProvider would really wait ~14 s on a quota error; swap in one that never sleeps.
    monkeypatch.setattr(ask, "RetryingProvider", functools.partial(RetryingProvider, sleep=lambda s: None))


@pytest.fixture
def cache(tmp_path):
    c = AnswerCache(tmp_path / "answers.sqlite")
    yield c
    c.close()


# ---------------------------------------------------------------- pipeline


def test_happy_path_answers_and_renders_sources(cache):
    provider = FakeProvider(answer_json([claim([2, 1]), claim([2], span="फोटो २ प्रति र परिचयपत्र", text="फोटो २ प्रति")]))
    res = answer_question(QUESTION, hits=hits(), provider=provider, cache=cache)
    assert res.status == "answered" and not res.from_cache
    assert res.model == "fake-model" and res.latency_ms == 7
    assert res.lang is QueryLanguage.NE
    text = render(res)
    assert "सेवा शुल्क रु. १००० लाग्छ" in text
    assert "https://example.invalid/1" in text and "https://example.invalid/2" in text
    assert "https://example.invalid/3" not in text  # retrieved but never cited
    assert "2026-10-01" in text and "2026-09-15" in text
    assert provider.calls == 1 and cache.count() == 1


def test_model_abstention_is_abstained_with_its_reason(cache):
    raw = json.dumps({"abstained": True, "language": "ne", "claims": [], "abstain_reason": "स्रोतमा जानकारी छैन"},
                     ensure_ascii=False)
    res = answer_question(QUESTION, hits=hits(), provider=FakeProvider(raw), cache=cache)
    assert res.status == "abstained"
    assert res.decision.reason == "स्रोतमा जानकारी छैन"
    assert "स्रोतमा जानकारी छैन" in render(res)
    assert "https://example.invalid/1" in render(res)  # still points somewhere
    assert cache.count() == 0


def test_ungrounded_answer_abstains_and_is_not_cached(cache):
    provider = FakeProvider(answer_json([claim(span="यो वाक्य कुनै स्रोतमा छैन")]))
    res = answer_question(QUESTION, hits=hits(), provider=provider, cache=cache)
    assert res.status == "abstained"
    assert "span_not_in_cited" in [p.rule for p in res.decision.problems]
    assert "span_not_in_cited" in render(res)
    assert provider.calls == 2  # one repair call (017l), then the normal abstention
    assert cache.count() == 0


def test_cached_answer_that_no_longer_validates_is_not_served(cache):
    h = hits()
    stale = json.loads(answer_json([claim(span="यो वाक्य कुनै स्रोतमा छैन")]))
    # Forge the entry under the live key. put() only checks decision.serve, so it stores this.
    cache.put(QUESTION, QueryLanguage.NE, h, Decision(True, stale, "", []), "old-model")
    assert cache.get(QUESTION, QueryLanguage.NE, h) == stale  # the bad entry really is there

    provider = FakeProvider(answer_json())
    res = answer_question(QUESTION, hits=h, provider=provider, cache=cache)
    assert provider.calls == 1  # treated as a miss: the live provider WAS called
    assert res.status == "answered" and not res.from_cache
    assert res.decision.answer != stale  # and the stale answer was not what came back


def test_valid_cache_hit_serves_without_calling_provider(cache):
    first = answer_question(QUESTION, hits=hits(), provider=FakeProvider(answer_json()), cache=cache)
    second = answer_question(QUESTION, hits=hits(), provider=ExplodingProvider(), cache=cache)
    assert first.status == second.status == "answered"
    assert second.from_cache and second.latency_ms is None
    assert render(second) == render(first)


def test_quota_exhausted_is_unavailable_and_leaks_nothing(cache, monkeypatch, capsys):
    provider = FakeProvider(error=LLMError(ErrorKind.QUOTA_EXHAUSTED))
    res = answer_question(QUESTION, hits=hits(), provider=provider, cache=cache)
    assert res.status == "unavailable"
    assert provider.calls == RETRY_MAX_ATTEMPTS  # retries are RetryingProvider's business

    monkeypatch.setattr(ask, "retrieve", lambda *a, **k: hits())
    monkeypatch.setattr(ask, "AnswerCache", lambda: cache)
    monkeypatch.setattr(ask, "get_client", lambda: FakeProvider(error=LLMError(ErrorKind.QUOTA_EXHAUSTED)))
    monkeypatch.setattr(cache, "close", lambda: None)  # main closes it; the fixture owns it here
    code = main([QUESTION, "--no-cache"])
    out = capsys.readouterr()
    assert code == 3
    everything = out.out + out.err
    assert QUESTION not in everything
    assert CHUNK_TEXT_1 not in everything and CHUNK_TEXT_2 not in everything
    assert "धेरै अनुरोध" in out.out and "https://example.invalid/1" in out.out


@pytest.mark.parametrize("flags", [[], ["--json"]])
def test_canary_in_error_cause_never_reaches_output(monkeypatch, capsys, flags):
    canary = "CANARY-9f3b-do-not-print"
    err = LLMError(ErrorKind.UNKNOWN)
    err.__cause__ = RuntimeError(f"echoed request: {canary}")
    # Prove the canary IS reachable the way a careless handler would reach it. Without this the
    # test could pass for the wrong reason.
    assert canary in "".join(traceback.format_exception(err))
    assert canary in str(err.__cause__)

    monkeypatch.setattr(ask, "retrieve", lambda *a, **k: hits())
    monkeypatch.setattr(ask, "get_client", lambda: FakeProvider(error=err))
    code = main([QUESTION, "--no-cache", *flags])
    out = capsys.readouterr()
    assert code == 1
    assert canary not in out.out + out.err
    assert "UNKNOWN" in out.err  # the kind is reported


@pytest.mark.parametrize("bad", ["\ud800", "abc\udfffdef", "", "   \n\t"])
def test_bad_questions_are_refused_before_cache_or_provider(bad):
    with pytest.raises(ValueError):
        normalise_question(bad)
    with pytest.raises(ValueError):
        answer_question(bad, hits=hits(), provider=ExplodingProvider(), cache=ExplodingCache())


def test_normalise_question_applies_nfc_and_strips():
    assert normalise_question("  é ?\n") == "é ?"  # NFC composes, padding stripped


def test_zero_hits_abstains_without_calling_provider(cache):
    res = answer_question(QUESTION, hits=[], provider=ExplodingProvider(), cache=cache)
    assert res.status == "abstained"
    assert "retrieval found nothing" in res.decision.reason


# ---------------------------------------------------------------- rendering


def test_citations_listed_once_ascending(cache):
    provider = FakeProvider(answer_json([claim([2, 1]), claim([2], span="फोटो २ प्रति र परिचयपत्र", text="फोटो २ प्रति")]))
    res = answer_question(QUESTION, hits=hits(), provider=provider, cache=cache)
    assert [i for i, _ in ask.cited_sources(res)] == [1, 2]
    block = render(res).split("Sources:")[1]
    assert block.count("https://example.invalid/2") == 1
    assert block.index("https://example.invalid/1") < block.index("https://example.invalid/2")


def test_render_survives_out_of_range_id():
    # validate_grounding rejects this before it can happen; the render guard is the second line.
    forged = Decision(True, json.loads(answer_json([claim([1, 99])])), "", [])
    res = ask.AskResult(QUESTION, QueryLanguage.NE, hits(), forged, "answered", False, "m", None)
    assert [i for i, _ in ask.cited_sources(res)] == [1]
    assert "https://example.invalid/1" in render(res)


# ---------------------------------------------------------------- CLI


def test_json_output_parses_and_carries_status(monkeypatch, capsys, cache):
    monkeypatch.setattr(ask, "retrieve", lambda *a, **k: hits())
    monkeypatch.setattr(ask, "AnswerCache", lambda **kw: cache)
    monkeypatch.setattr(cache, "close", lambda: None)
    monkeypatch.setattr(ask, "get_client", lambda: FakeProvider(answer_json()))
    assert main([QUESTION, "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["status"] == "answered" and data["lang"] == "ne"
    assert data["sources"][0]["crawl_date"] == "2026-10-01"
    assert cache.count() == 1


def test_main_rejects_bad_input_with_exit_1(capsys):
    assert main(["   "]) == 1
    assert main(["\ud800"]) == 1
    assert main([QUESTION, "--k", "0"]) == 1
    assert capsys.readouterr().err.count("error:") == 3


def test_empty_chunks_table_exits_1(monkeypatch, capsys, cache):
    def empty(*a, **k):
        raise ask.EmptyCorpusError("the chunks table is empty; nothing to search")

    monkeypatch.setattr(ask, "retrieve", empty)
    assert main([QUESTION, "--no-cache"]) == 1
    assert "empty" in capsys.readouterr().err


# ---------------------------------------------------------------- eval/run_answers.py


def write_questions(path, ids=("q01", "q02", "q03")):
    rows = [{"id": i, "question": QUESTION, "lang": "ne", "expect": "answerable"} for i in ids]
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")


def test_dry_run_makes_no_calls_and_writes_no_report(tmp_path, monkeypatch, capsys):
    qfile, out = tmp_path / "q.jsonl", tmp_path / "out.jsonl"
    write_questions(qfile)
    monkeypatch.setattr(run_answers, "retrieve", lambda *a, **k: hits())
    monkeypatch.setattr(run_answers, "answer_question", lambda *a, **k: pytest.fail("model path reached"))
    monkeypatch.setattr(run_answers, "get_client", lambda: pytest.fail("client built in dry run"))
    assert run_answers.main(["--dry-run", "--questions", str(qfile), "--out", str(out)]) == 0
    text = capsys.readouterr().out
    assert text.count("no call made") == 3 and "prompt" in text
    assert not out.exists()


def test_one_raising_question_does_not_stop_the_rest(tmp_path, monkeypatch, capsys, cache):
    qfile, out = tmp_path / "q.jsonl", tmp_path / "out.jsonl"
    write_questions(qfile)
    monkeypatch.setattr(run_answers, "retrieve", lambda *a, **k: hits())
    calls = []
    real = answer_question

    def flaky(question, **kw):
        calls.append(question)
        if len(calls) == 2:
            raise RuntimeError("SECRET-MESSAGE-echoing-the-request")
        return real(question, **kw)

    monkeypatch.setattr(run_answers, "answer_question", flaky)
    provider = FakeProvider(answer_json())
    code = run_answers.main(["--questions", str(qfile), "--out", str(out)], provider=provider, cache=cache)
    assert code == 0
    recs = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert [r["status"] for r in recs] == ["answered", "error", "answered"]
    assert recs[1]["error_type"] == "RuntimeError"
    assert "SECRET-MESSAGE" not in out.read_text(encoding="utf-8") + capsys.readouterr().out
    assert recs[0]["prompt_version"] == PROMPT_VERSION and recs[0]["classified_lang"] == "ne"
    assert recs[0]["sources"][0]["crawl_date"] == "2026-10-01"
    assert recs[2]["from_cache"] is True  # same question + hits: the shared cache served it
    assert provider.calls == 1


# ---------------------------------------------------------------- fix round (016b-2)


def test_render_puts_citation_markers_on_each_claim_line(cache):
    provider = FakeProvider(answer_json([
        claim([1]),
        claim([2, 1], span="फोटो २ प्रति र परिचयपत्र", text="फोटो २ प्रति"),
    ]))
    res = answer_question(QUESTION, hits=hits(), provider=provider, cache=cache)
    lines = render(res).splitlines()
    assert lines[0].endswith("[1]") and "[2]" not in lines[0]
    assert lines[1].endswith("[1] [2]")


def test_corrupt_cache_row_is_a_miss_not_a_crash(cache):
    h = hits()
    key = cache_key(QUESTION, QueryLanguage.NE, PROMPT_VERSION, h)
    with cache.db:
        cache.db.execute(
            "INSERT INTO answers VALUES (?, ?, ?, ?, ?, ?, ?)",
            (key, QUESTION, "ne", "m", PROMPT_VERSION, "2026-10-21T00:00:00+00:00", "{not json"),
        )
    provider = FakeProvider(answer_json())
    res = answer_question(QUESTION, hits=h, provider=provider, cache=cache)
    assert provider.calls == 1
    assert res.status == "answered" and not res.from_cache


def test_hits_list_is_the_same_object_everywhere(cache, monkeypatch):
    h = hits()
    seen = []
    real = ask.build_prompt
    monkeypatch.setattr(ask, "build_prompt", lambda q, hs, lang, *a: (seen.append(hs), real(q, hs, lang, *a))[1])
    res = answer_question(QUESTION, hits=h, provider=FakeProvider(answer_json()), cache=cache)
    # `is`, not ==: equality would still pass if something rebuilt the list in another order.
    assert res.hits is h
    assert seen[0] is h


def test_quota_failure_never_writes_to_cache(cache):
    cache.put(QUESTION + " other", QueryLanguage.NE, hits(), Decision(True, json.loads(answer_json()), "", []), "m")
    before = cache.count()
    provider = FakeProvider(error=LLMError(ErrorKind.QUOTA_EXHAUSTED))
    res = answer_question(QUESTION, hits=hits(), provider=provider, cache=cache)
    assert res.status == "unavailable"
    assert cache.count() == before


def test_batch_stops_after_three_unavailable_and_records_skips(tmp_path, monkeypatch, cache):
    qfile, out = tmp_path / "q.jsonl", tmp_path / "out.jsonl"
    write_questions(qfile, ids=("q01", "q02", "q03", "q04", "q05"))
    monkeypatch.setattr(run_answers, "retrieve", lambda *a, **k: hits())
    provider = FakeProvider(error=LLMError(ErrorKind.QUOTA_EXHAUSTED))
    assert run_answers.main(["--questions", str(qfile), "--out", str(out)], provider=provider, cache=cache) == 0
    recs = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert [r["status"] for r in recs] == ["unavailable"] * 3 + ["skipped"] * 2
    assert [r["id"] for r in recs] == ["q01", "q02", "q03", "q04", "q05"]
    assert provider.calls == 3 * RETRY_MAX_ATTEMPTS  # q04 and q05 never reached the provider
    assert "skipped=2" in capsys_text(out)


def capsys_text(out):  # the summary is not in the file; re-derive it from the records
    recs = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    return run_answers.summarise(recs)


def test_error_row_carries_llm_error_kind_but_no_message(tmp_path, monkeypatch, cache):
    qfile, out = tmp_path / "q.jsonl", tmp_path / "out.jsonl"
    write_questions(qfile, ids=("q01",))
    err = LLMError(ErrorKind.UNKNOWN)
    err.__cause__ = RuntimeError("CANARY-echoed-request")
    monkeypatch.setattr(run_answers, "retrieve", lambda *a, **k: hits())
    run_answers.main(["--questions", str(qfile), "--out", str(out)], provider=FakeProvider(error=err), cache=cache)
    raw = out.read_text(encoding="utf-8")
    rec = json.loads(raw)
    assert rec["status"] == "error" and rec["error_type"] == "LLMError"
    assert rec["error_kind"] == "UNKNOWN"
    assert "CANARY" not in raw


# ---------------------------------------------------------------- fix round 2 (016b-2)


@pytest.mark.parametrize("stamp", [
    datetime(2026, 10, 17, 0, 31, 2, 198147),
    date(2026, 10, 17),
])
def test_crawl_date_renders_as_a_plain_day(cache, stamp):
    # The database hands back a datetime although Hit annotates `date`; both must show the day.
    h = hits()
    h[0] = make_hit(1, CHUNK_TEXT_1, stamp)
    res = answer_question(QUESTION, hits=h, provider=FakeProvider(answer_json()), cache=cache)
    text = render(res)
    assert "crawled: 2026-10-17\n" in text + "\n"
    assert "T00" not in text and "198147" not in text
    assert res.to_dict()["sources"][0]["crawl_date"] == "2026-10-17"
    assert len(res.to_dict()["sources"][0]["crawl_date"]) == 10


def _run_one_report(tmp_path, monkeypatch, cache, raw):
    qfile, out = tmp_path / "q.jsonl", tmp_path / "out.jsonl"
    write_questions(qfile, ids=("q01",))
    monkeypatch.setattr(run_answers, "retrieve", lambda *a, **k: hits())
    run_answers.main(["--questions", str(qfile), "--out", str(out)], provider=FakeProvider(raw), cache=cache)
    return json.loads(out.read_text(encoding="utf-8"))


def test_validation_failure_row_carries_rejected_raw_and_details(tmp_path, monkeypatch, cache):
    raw = answer_json([claim(span="यो वाक्य कुनै स्रोतमा छैन")])
    rec = _run_one_report(tmp_path, monkeypatch, cache, raw)
    assert rec["status"] == "abstained"
    assert rec["problem_codes"] == ["span_not_in_cited"]
    assert "claim 0" in rec["problem_details"][0]
    assert rec["rejected_raw"] == raw


def test_clean_model_abstention_row_has_no_rejected_raw(tmp_path, monkeypatch, cache):
    raw = json.dumps({"abstained": True, "language": "ne", "claims": [], "abstain_reason": "स्रोतमा जानकारी छैन"},
                     ensure_ascii=False)
    rec = _run_one_report(tmp_path, monkeypatch, cache, raw)
    assert rec["status"] == "abstained" and rec["problem_codes"] == []
    assert "rejected_raw" not in rec


def test_raw_text_is_none_without_a_live_call(cache):
    answer_question(QUESTION, hits=hits(), provider=FakeProvider(answer_json()), cache=cache)
    assert answer_question(QUESTION, hits=hits(), provider=ExplodingProvider(), cache=cache).raw_text is None
    assert answer_question(QUESTION, hits=[], provider=ExplodingProvider()).raw_text is None


# ---------------------------------------------------------------- --delay throttle


def _delay_run(tmp_path, monkeypatch, cache, questions, extra):
    qfile, out = tmp_path / "q.jsonl", tmp_path / "out.jsonl"
    rows = [{"id": f"q{i}", "question": q, "lang": "ne", "expect": "answerable"} for i, q in enumerate(questions)]
    qfile.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    monkeypatch.setattr(run_answers, "retrieve", lambda *a, **k: hits())
    waits = []
    provider = FakeProvider(answer_json())
    run_answers.main(["--questions", str(qfile), "--out", str(out), *extra],
                     provider=provider, cache=cache, sleep=waits.append)
    return waits, provider


def test_delay_spaces_live_calls_but_not_cache_hits_or_the_first(tmp_path, monkeypatch, cache):
    # live, cache hit, live: the first call never waits and the cache hit costs no request.
    waits, provider = _delay_run(tmp_path, monkeypatch, cache, [QUESTION, QUESTION, QUESTION + " २"], ["--delay", "5"])
    assert provider.calls == 2 and waits == [5.0]


def test_delay_waits_once_per_live_call_after_the_first(tmp_path, monkeypatch, cache):
    # live, cache hit, live, live: two live calls follow the first, so exactly two waits.
    qs = [QUESTION, QUESTION, QUESTION + " २", QUESTION + " ३"]
    waits, provider = _delay_run(tmp_path, monkeypatch, cache, qs, ["--delay", "5"])
    assert provider.calls == 3 and waits == [5.0, 5.0]


def test_zero_delay_never_sleeps(tmp_path, monkeypatch, cache):
    waits, provider = _delay_run(tmp_path, monkeypatch, cache, [QUESTION, QUESTION + " २"], [])
    assert provider.calls == 2 and waits == []


def test_dry_run_never_sleeps(tmp_path, monkeypatch, cache):
    waits, provider = _delay_run(tmp_path, monkeypatch, cache, [QUESTION, QUESTION + " २"], ["--delay", "5", "--dry-run"])
    assert provider.calls == 0 and waits == []


def test_report_row_records_all_retrieved_hits_after_the_existing_keys(tmp_path, monkeypatch, cache):
    """016c pass F: `retrieved` holds every hit in rank order, even when `sources` is empty."""
    qfile, out = tmp_path / "q.jsonl", tmp_path / "out.jsonl"
    write_questions(qfile, ids=("q01",))
    monkeypatch.setattr(run_answers, "retrieve", lambda *a, **k: hits())
    # Not JSON: the answer is rejected, so no source is cited and `sources` comes out empty.
    run_answers.main(["--questions", str(qfile), "--out", str(out)],
                     provider=FakeProvider("not json"), cache=cache)
    rec = json.loads(out.read_text(encoding="utf-8").splitlines()[0])
    assert rec["sources"] == []
    assert [h["source_id"] for h in rec["retrieved"]] == [1, 2, 3]
    assert rec["retrieved"][0]["source_url"] == "https://example.invalid/1"
    keys = list(rec)
    assert keys.index("sources") < keys.index("retrieved")


def test_every_report_row_records_mode_and_k(tmp_path, monkeypatch, cache):
    qfile, out = tmp_path / "q.jsonl", tmp_path / "out.jsonl"
    write_questions(qfile, ids=("q01", "q02", "q03", "q04", "q05"))
    monkeypatch.setattr(run_answers, "retrieve", lambda *a, **k: hits())
    real = answer_question

    def second_raises(question, **kw):
        if question == QUESTION and not getattr(second_raises, "n", 0):
            second_raises.n = 1
            raise RuntimeError("x")
        return real(question, **kw)

    monkeypatch.setattr(run_answers, "answer_question", second_raises)
    provider = FakeProvider(error=LLMError(ErrorKind.QUOTA_EXHAUSTED))
    run_answers.main(["--questions", str(qfile), "--out", str(out), "--mode", "alias", "--k", "4"],
                     provider=provider, cache=cache)
    recs = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert {r["status"] for r in recs} >= {"error", "skipped"}
    assert all(r["mode"] == "alias" and r["k"] == 4 for r in recs)


def test_answered_row_records_mode_and_k(tmp_path, monkeypatch, cache):
    qfile, out = tmp_path / "q.jsonl", tmp_path / "out.jsonl"
    write_questions(qfile, ids=("q01",))
    monkeypatch.setattr(run_answers, "retrieve", lambda *a, **k: hits())
    run_answers.main(["--questions", str(qfile), "--out", str(out)],
                     provider=FakeProvider(answer_json()), cache=cache)
    rec = json.loads(out.read_text(encoding="utf-8").splitlines()[0])
    assert rec["status"] == "answered" and rec["mode"] == "vector" and rec["k"] == 5


# ---------------------------------------------------------------- prompt version selection (017k-1)


def test_run_answers_records_the_chosen_prompt_version(tmp_path, monkeypatch):
    qfile, out = tmp_path / "q.jsonl", tmp_path / "out.jsonl"
    write_questions(qfile, ids=("q01",))
    monkeypatch.setattr(run_answers, "retrieve", lambda *a, **k: hits())
    c = AnswerCache(tmp_path / "v2.sqlite", prompt_version="answer_v2")
    try:
        code = run_answers.main(["--questions", str(qfile), "--out", str(out),
                                 "--prompt-version", "answer_v2"],
                                provider=FakeProvider(answer_json()), cache=c)
    finally:
        c.close()
    assert code == 0
    rec = json.loads(out.read_text(encoding="utf-8").splitlines()[0])
    assert rec["prompt_version"] == "answer_v2" and rec["status"] == "answered"


def test_cache_keys_differ_between_prompt_versions():
    h = hits()
    assert (cache_key(QUESTION, QueryLanguage.NE, "answer_v1", h)
            != cache_key(QUESTION, QueryLanguage.NE, "answer_v2", h))


def test_cache_built_for_another_version_is_refused(cache):
    with pytest.raises(ValueError):
        answer_question(QUESTION, hits=hits(), provider=FakeProvider(answer_json()),
                        cache=cache, prompt_version="answer_v1")  # cache is built for the default (v2)
