"""Step 016b-1: quota backoff and the answer cache. Offline: a stub provider, no network,
no real sleeping, no API key."""

import dataclasses
import sqlite3
from datetime import date

import pytest

from rag.answer import Decision
from rag.answer_cache import AnswerCache, cache_key
from rag.language import QueryLanguage
from rag.llm import (
    RETRY_BASE_DELAY_S,
    RETRY_MAX_ATTEMPTS,
    RETRY_MAX_DELAY_S,
    ErrorKind,
    LLMError,
    LLMResponse,
    RetryingProvider,
)
from rag.search import Hit

OK = LLMResponse(text="ok", model="m", prompt_tokens=1, response_tokens=1, latency_ms=1)


class StubProvider:
    """Raises the queued errors in order, then returns OK. Counts calls."""

    def __init__(self, *errors: LLMError):
        self.errors = list(errors)
        self.calls = 0

    def generate(self, prompt: str) -> LLMResponse:
        self.calls += 1
        if self.errors:
            raise self.errors.pop(0)
        return OK


def quota() -> LLMError:
    return LLMError(ErrorKind.QUOTA_EXHAUSTED)


def make(provider, sleeps, rand=lambda: 1.0, **kw):
    # rand=1.0 means "no jitter reduction": delays equal their exponential ceiling exactly.
    return RetryingProvider(provider, sleep=sleeps.append, rand=rand, **kw)


# ------------------------------------------------------------------ backoff


def test_quota_is_retried_with_exponential_delays():
    stub, sleeps = StubProvider(quota(), quota(), quota()), []
    assert make(stub, sleeps).generate("p") is OK
    assert stub.calls == 4
    # The exact sequence, not just "it retried": each wait doubles.
    assert sleeps == [2.0, 4.0, 8.0]
    assert sleeps == [RETRY_BASE_DELAY_S * 2**i for i in range(RETRY_MAX_ATTEMPTS - 1)]


def test_exhausted_attempts_raise_quota_and_do_not_sleep_after_last():
    stub, sleeps = StubProvider(*[quota() for _ in range(10)]), []
    with pytest.raises(LLMError) as ei:
        make(stub, sleeps).generate("p")
    assert ei.value.kind is ErrorKind.QUOTA_EXHAUSTED
    assert stub.calls == RETRY_MAX_ATTEMPTS  # bounded
    assert len(sleeps) == RETRY_MAX_ATTEMPTS - 1


def test_success_first_try_never_sleeps():
    stub, sleeps = StubProvider(), []
    make(stub, sleeps).generate("p")
    assert stub.calls == 1 and sleeps == []


def test_jitter_shrinks_delay_within_bounds():
    # rand=0 is the maximum reduction: half of the ceiling. Catches "jitter ignored".
    stub, sleeps = StubProvider(quota(), quota()), []
    make(stub, sleeps, rand=lambda: 0.0).generate("p")
    assert sleeps == [1.0, 2.0]


def test_real_jitter_stays_between_half_and_full_ceiling():
    p = RetryingProvider(StubProvider(), sleep=lambda s: None)
    for n in range(4):
        ceiling = RETRY_BASE_DELAY_S * 2**n
        for _ in range(50):
            assert ceiling / 2 <= p.delay_for(n) <= ceiling


def test_delay_is_capped():
    p = RetryingProvider(StubProvider(), sleep=lambda s: None, rand=lambda: 1.0)
    assert p.delay_for(20) == RETRY_MAX_DELAY_S


@pytest.mark.parametrize(
    "kind",
    [ErrorKind.INVALID_KEY, ErrorKind.REGION_BLOCKED, ErrorKind.MODEL_NOT_FOUND,
     ErrorKind.MISSING_CONFIG, ErrorKind.UNKNOWN],
)
def test_non_quota_kinds_are_not_retried(kind):
    stub, sleeps = StubProvider(LLMError(kind), quota()), []
    with pytest.raises(LLMError) as ei:
        make(stub, sleeps).generate("p")
    assert ei.value.kind is kind
    assert stub.calls == 1 and sleeps == []


def test_non_llm_errors_propagate_untouched():
    class Boom:
        def generate(self, prompt):
            raise RuntimeError("x")

    with pytest.raises(RuntimeError):
        make(Boom(), []).generate("p")


def test_max_attempts_must_be_positive():
    with pytest.raises(ValueError):
        RetryingProvider(StubProvider(), max_attempts=0)


CANARY = "CANARY-PROMPT-ECHO-7f3a"


def _exhaust_with_echoing_provider() -> LLMError:
    """A provider whose quota errors echo the request back, as a raw SDK error can."""
    errors = [LLMError(ErrorKind.QUOTA_EXHAUSTED, f"request was: {CANARY}") for _ in range(9)]
    with pytest.raises(LLMError) as ei:
        make(StubProvider(*errors), []).generate(CANARY)
    return ei.value


def test_retry_error_message_does_not_echo_provider_detail():
    err = _exhaust_with_echoing_provider()
    assert CANARY not in str(err)
    assert CANARY not in repr(err)


def test_retry_error_cause_chain_does_not_carry_provider_detail():
    # A traceback printed to a log walks __cause__/__context__, so a leak would live there.
    err = _exhaust_with_echoing_provider()
    seen, link = [], err
    while link is not None and link not in seen:
        seen.append(link)
        assert CANARY not in str(link) and CANARY not in repr(link)
        link = link.__cause__ or link.__context__


# ------------------------------------------------------------------ cache


def hit(url="https://a.gov.np/x", idx=0, chunk_id=1, **kw) -> Hit:
    base = Hit(
        chunk_id=chunk_id, score=0.5, text="t", source_url=url, citation_urls=None,
        crawl_date=date(2026, 1, 1), office_name="o", office_name_en=None, title=None,
        document_type=None, is_ocr=False, language="en", chunk_index=idx, token_count=None,
    )
    return dataclasses.replace(base, **kw)


SERVED = Decision(True, {"abstained": False, "claims": [{"text": "c"}]}, "")
ABSTAIN = Decision(False, None, "no sources")
Q = "How do I renew a passport?"


@pytest.fixture
def cache(tmp_path):
    c = AnswerCache(tmp_path / "c" / "a.sqlite", prompt_version="v1")
    yield c
    c.close()


def test_roundtrip(cache):
    hits = [hit(idx=0), hit(url="https://b.gov.np/y", idx=3)]
    assert cache.get(Q, "en", hits) is None
    assert cache.put(Q, "en", hits, SERVED, "model-x") is True
    assert cache.get(Q, "en", hits) == SERVED.answer


def test_hit_when_only_chunk_id_differs(cache):
    cache.put(Q, "en", [hit(chunk_id=1)], SERVED, "m")
    # A reload reassigned the surrogate id; the chunk is the same chunk.
    assert cache.get(Q, "en", [hit(chunk_id=999)]) == SERVED.answer


def test_hit_ignores_non_identity_hit_fields(cache):
    cache.put(Q, "en", [hit()], SERVED, "m")
    # One assertion per field that must NOT be in the key: each is metadata that does not
    # change what the right answer is. This pins "the most that can change and still hit"
    # so nobody adds one to the key by accident.
    variants = {
        "score": 0.1,
        "title": "other",
        "office_name": "x",
        "office_name_en": "y",
        "citation_urls": ["https://z.gov.np/"],
        "document_type": "form",
        "is_ocr": True,
        "language": "ne",
        "token_count": 999,
        "crawl_date": date(2020, 1, 1),
        "chunk_id": 12345,
    }
    base = hit()
    assert set(variants) | {"text", "source_url", "chunk_index"} == {f.name for f in dataclasses.fields(Hit)}
    for field, value in variants.items():
        changed = dataclasses.replace(base, **{field: value})
        assert cache.get(Q, "en", [changed]) is not None, field


@pytest.mark.parametrize(
    "q,lang,hits",
    [
        ("A different question?", "en", [hit()]),
        (Q, "ne", [hit()]),
        (Q, "en", [hit(idx=1)]),  # chunk_index changed
        (Q, "en", [hit(url="https://a.gov.np/other")]),  # source_url changed
        (Q, "en", [hit(), hit(idx=1)]),  # a chunk added
        (Q, "en", []),  # all chunks gone
    ],
)
def test_miss_on_any_key_component(cache, q, lang, hits):
    cache.put(Q, "en", [hit()], SERVED, "m")
    assert cache.get(q, lang, hits) is None


def test_miss_when_chunk_text_rewritten_with_same_identity(cache):
    cache.put(Q, "en", [hit(text="वडा कार्यालयमा आवेदन दिनुहोस्")], SERVED, "m")
    rewritten = hit(text="जिल्ला कार्यालयमा आवेदन दिनुहोस् शुल्क रू. ५००")
    assert cache.get(Q, "en", [rewritten]) is None


def test_miss_on_one_character_text_change(cache):
    cache.put(Q, "en", [hit(text="Fee is Rs. 500")], SERVED, "m")
    assert cache.get(Q, "en", [hit(text="Fee is Rs. 501")]) is None
    assert cache.get(Q, "en", [hit(text="Fee is Rs. 500")]) is not None


def test_hit_when_only_crawl_date_differs(cache):
    cache.put(Q, "en", [hit()], SERVED, "m")
    assert cache.get(Q, "en", [hit(crawl_date=date(2026, 9, 9))]) == SERVED.answer


def test_miss_when_any_one_of_several_pairs_changes(cache):
    base = [hit(idx=0), hit(url="https://b.gov.np/y", idx=3), hit(url="https://c.gov.np/z", idx=7)]
    cache.put(Q, "en", base, SERVED, "m")
    for i in range(3):
        changed = list(base)
        changed[i] = dataclasses.replace(base[i], chunk_index=base[i].chunk_index + 1)
        assert cache.get(Q, "en", changed) is None
    assert cache.get(Q, "en", list(reversed(base))) is None  # order = citation numbering


def test_miss_on_prompt_version_change(tmp_path):
    path = tmp_path / "a.sqlite"
    old = AnswerCache(path, prompt_version="v1")
    old.put(Q, "en", [hit()], SERVED, "m")
    new = AnswerCache(path, prompt_version="v2")
    assert new.get(Q, "en", [hit()]) is None
    assert old.get(Q, "en", [hit()]) is not None
    old.close()
    new.close()


def test_language_enum_and_string_share_an_entry(cache):
    cache.put(Q, QueryLanguage.EN, [hit()], SERVED, "m")
    assert cache.get(Q, "en", [hit()]) is not None


def test_whitespace_and_unicode_form_do_not_cause_misses():
    a = cache_key("  How  do I\trenew? ", "en", "v1", [hit()])
    assert a == cache_key("How do I renew?", "en", "v1", [hit()])
    # NFC vs decomposed: e + combining acute is the same text as the single code point.
    assert cache_key("café", "en", "v1", []) == cache_key("café", "en", "v1", [])


def test_key_has_no_delimiter_collisions():
    # A naive "a|b" join would make these equal.
    assert cache_key("a|en", "x", "v1", []) != cache_key("a", "en|x", "v1", [])
    assert cache_key(Q, "en", "v1", [hit(url="u,1", idx=2)]) != cache_key(Q, "en", "v1", [hit(url="u", idx=12)])


def test_abstention_is_not_cached(cache):
    assert cache.put(Q, "en", [hit()], ABSTAIN, "m") is False
    assert cache.count() == 0 and cache.get(Q, "en", [hit()]) is None


def test_serve_true_without_answer_is_not_cached(cache):
    assert cache.put(Q, "en", [hit()], Decision(True, None, ""), "m") is False
    assert cache.count() == 0


def test_row_records_model_prompt_version_and_timestamp(cache):
    cache.put(Q, "en", [hit()], SERVED, "model-x")
    row = sqlite3.connect(cache.path).execute(
        "SELECT model, prompt_version, created_at FROM answers"
    ).fetchone()
    assert row[0] == "model-x" and row[1] == "v1"
    assert row[2].startswith("20") and "T" in row[2]


def test_nepali_answer_roundtrips_as_utf8(cache):
    dec = Decision(True, {"abstained": False, "claims": [{"text": "राहदानी नवीकरण"}]}, "")
    cache.put("राहदानी कसरी?", "ne", [hit()], dec, "m")
    assert cache.get("राहदानी कसरी?", "ne", [hit()]) == dec.answer


def test_persists_across_reopen(tmp_path):
    p = tmp_path / "a.sqlite"
    c = AnswerCache(p, prompt_version="v1")
    c.put(Q, "en", [hit()], SERVED, "m")
    c.close()
    c2 = AnswerCache(p, prompt_version="v1")
    assert c2.get(Q, "en", [hit()]) == SERVED.answer
    c2.close()
