"""Tests for the one-shot repair call (step 017l). Offline: the model is a scripted fake.

Fixture content is fictional on purpose (CLAUDE.md: never invent government facts).
"""

from __future__ import annotations

import functools
import json

import pytest

from rag import ask
from rag.answer import REPAIR_PROMPT_VERSION, Problem, build_repair_prompt
from rag.answer_cache import AnswerCache, cache_key
from rag.ask import answer_question
from rag.llm import ErrorKind, LLMError, LLMResponse, RetryingProvider
from tests.test_ask import QUESTION, answer_json, claim, hits

BAD = answer_json([claim(span="यो वाक्यांश कुनै स्रोतमा छैन")])  # span not in any source
GOOD = answer_json()
ABSTAIN = json.dumps({"abstained": True, "language": "ne", "claims": [],
                      "abstain_reason": "स्रोतले समेटेको छैन।"}, ensure_ascii=False)


class ScriptedProvider:
    """Returns (or raises) the scripted items in order and records every prompt it was given."""

    def __init__(self, *items):
        self.items, self.prompts = list(items), []

    def generate(self, prompt):
        self.prompts.append(prompt)
        # The last item repeats, so a quota error survives RetryingProvider's own retries.
        item = self.items[min(len(self.prompts), len(self.items)) - 1]
        if isinstance(item, Exception):
            raise item
        return LLMResponse(text=item, model="fake-model", prompt_tokens=None,
                           response_tokens=None, latency_ms=5)


@pytest.fixture(autouse=True)
def no_retry_sleep(monkeypatch):
    monkeypatch.setattr(ask, "RetryingProvider", functools.partial(RetryingProvider, sleep=lambda s: None))


def run(provider, cache=None):
    return answer_question(QUESTION, hits=hits(), provider=provider, cache=cache)


def test_served_answer_is_never_repaired():
    p = ScriptedProvider(GOOD)
    res = run(p)
    assert res.status == "answered" and res.attempts == 1 and len(p.prompts) == 1
    assert res.first_problem_codes == []


def test_clean_abstention_is_never_repaired():
    p = ScriptedProvider(ABSTAIN)
    res = run(p)
    assert res.status == "abstained" and res.attempts == 1 and len(p.prompts) == 1


def test_rejection_triggers_one_repair_that_can_pass():
    p = ScriptedProvider(BAD, GOOD)
    res = run(p)
    assert res.status == "answered" and res.attempts == 2 and len(p.prompts) == 2
    assert res.first_problem_codes  # the codes of attempt 1
    assert res.first_raw_text == BAD and res.raw_text == GOOD
    # The repair prompt carries the previous answer, the problem text and the original prompt.
    assert BAD in p.prompts[1]
    assert res.first_problem_codes[0] in p.prompts[1]
    assert p.prompts[0] in p.prompts[1]


def test_unparseable_reply_is_repaired():
    p = ScriptedProvider("not json at all", GOOD)
    res = run(p)
    assert res.status == "answered" and res.attempts == 2
    assert res.first_problem_codes == ["unparseable"]


def test_failed_repair_abstains_and_there_is_no_third_call():
    p = ScriptedProvider(BAD, BAD, GOOD)
    res = run(p)
    assert res.status == "abstained" and res.attempts == 2 and len(p.prompts) == 2
    assert res.decision.problems


def test_repair_that_abstains_cleanly_is_an_abstention():
    p = ScriptedProvider(BAD, ABSTAIN)
    res = run(p)
    assert res.status == "abstained" and res.attempts == 2 and not res.decision.problems


@pytest.mark.parametrize("kind", [ErrorKind.QUOTA_EXHAUSTED, ErrorKind.UNKNOWN])
def test_llm_error_on_repair_abstains_instead_of_raising(kind):
    p = ScriptedProvider(BAD, LLMError(kind, "x"))
    res = run(p)
    assert res.status == "abstained" and res.attempts == 2
    assert res.decision.problems  # the first rejection is kept


def test_quota_error_on_repair_is_one_attempt_with_no_backoff(monkeypatch):
    sleeps = []
    monkeypatch.setattr(ask, "RetryingProvider", functools.partial(RetryingProvider, sleep=sleeps.append))
    p = ScriptedProvider(BAD, LLMError(ErrorKind.QUOTA_EXHAUSTED, "x"))
    res = run(p)
    assert len(p.prompts) == 2 and sleeps == []  # one repair attempt, never slept
    assert res.status == "abstained" and res.attempts == 2 and res.decision.problems


def test_first_call_still_retries_quota_errors(monkeypatch):
    sleeps = []
    monkeypatch.setattr(ask, "RetryingProvider", functools.partial(RetryingProvider, sleep=sleeps.append))
    p = ScriptedProvider(LLMError(ErrorKind.QUOTA_EXHAUSTED, "x"), GOOD)
    res = run(p)
    assert res.status == "answered" and len(sleeps) == 1


def test_repair_prompt_truncates_long_problem_detail():
    out = build_repair_prompt("ORIG", "prev", [Problem("unparseable", "Z" * 5000)])
    assert "Z" * 200 in out and "Z" * 201 not in out


def test_served_repair_is_cached_and_rejection_is_not(tmp_path):
    cache = AnswerCache(tmp_path / "a.sqlite")
    try:
        run(ScriptedProvider(BAD, BAD), cache)
        assert cache.count() == 0
        run(ScriptedProvider(BAD, GOOD), cache)
        assert cache.count() == 1
    finally:
        cache.close()


def test_cache_key_depends_on_repair_version():
    h = hits()
    a = cache_key(QUESTION, "ne", "answer_v1", h, 0.0, repair_version=REPAIR_PROMPT_VERSION)
    b = cache_key(QUESTION, "ne", "answer_v1", h, 0.0, repair_version="repair_v2")
    assert a != b


def test_repair_prompt_does_not_substitute_twice():
    # A previous answer that contains a placeholder must be inserted literally.
    out = build_repair_prompt("ORIG", "{{PROBLEMS}}", [Problem("r", "d")])
    assert "{{PROBLEMS}}" in out and "- r: d" in out
    assert "pass" not in out.lower().replace("passes", "")  # never asks to "pass the check"
