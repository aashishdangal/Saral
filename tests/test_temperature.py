"""Temperature setting (step 017k-0). Offline: no network, no real client, no real .env."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from eval import run_answers
from rag import llm
from rag.answer_cache import cache_key
from rag.language import QueryLanguage
from rag.llm import ErrorKind, GeminiProvider, LLMConfig, LLMError
from tests.test_ask import QUESTION, FakeProvider, answer_json, hits, write_questions


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setattr(llm, "load_dotenv", lambda *a, **k: False)  # a real .env must not leak in
    for name, value in (("LLM_PROVIDER", "gemini"), ("LLM_MODEL", "m"), ("LLM_API_KEY", "k")):
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("LLM_TEMPERATURE", raising=False)


def test_unset_and_empty_default_to_zero(monkeypatch):
    assert LLMConfig.from_env().temperature == 0.0
    monkeypatch.setenv("LLM_TEMPERATURE", "")
    assert LLMConfig.from_env().temperature == 0.0


def test_value_is_parsed(monkeypatch):
    monkeypatch.setenv("LLM_TEMPERATURE", "0.7")
    cfg = LLMConfig.from_env()
    assert cfg.temperature == 0.7
    assert "0.7" in repr(cfg)


@pytest.mark.parametrize("bad", ["abc", "-1", "3", "nan", "inf"])
def test_bad_value_is_a_config_error(monkeypatch, bad):
    monkeypatch.setenv("LLM_TEMPERATURE", bad)
    with pytest.raises(LLMError) as info:
        LLMConfig.from_env()
    assert info.value.kind == ErrorKind.MISSING_CONFIG
    assert "LLM_TEMPERATURE" in str(info.value)


def test_gemini_passes_temperature_to_generate_content():
    captured = {}

    def fake_generate_content(**kw):
        captured.update(kw)
        return SimpleNamespace(text="OK", usage_metadata=None)

    provider = object.__new__(GeminiProvider)  # skip __init__: no real genai.Client
    provider._model, provider._temperature = "fake-model", 0.4
    provider._client = SimpleNamespace(models=SimpleNamespace(generate_content=fake_generate_content))
    provider.generate("hi")
    assert captured["config"].temperature == 0.4
    assert captured["model"] == "fake-model" and captured["contents"] == "hi"


def test_cache_keys_differ_by_temperature():
    h = hits()
    args = (QUESTION, QueryLanguage.NE, "answer_v1", h)
    assert cache_key(*args, 0.0) != cache_key(*args, 0.7)
    assert cache_key(*args, 0) == cache_key(*args, 0.0)  # int and float spell the same value


def test_no_cache_never_builds_or_uses_a_cache_and_records_temperature(tmp_path, monkeypatch):
    qfile, out = tmp_path / "q.jsonl", tmp_path / "out.jsonl"
    write_questions(qfile, ids=("q01", "q02"))
    monkeypatch.setattr(run_answers, "retrieve", lambda *a, **k: hits())
    monkeypatch.setattr(run_answers, "AnswerCache", lambda *a, **k: pytest.fail("cache constructed"))
    monkeypatch.setenv("LLM_TEMPERATURE", "0.3")
    provider = FakeProvider(answer_json())
    # The same question twice: with a cache the second would be a hit; without, both are live.
    assert run_answers.main(["--questions", str(qfile), "--out", str(out), "--no-cache"],
                            provider=provider) == 0
    recs = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert provider.calls == 2
    assert [r["from_cache"] for r in recs] == [False, False]
    assert [r["temperature"] for r in recs] == [0.3, 0.3]


def test_records_carry_default_temperature(tmp_path, monkeypatch):
    qfile, out = tmp_path / "q.jsonl", tmp_path / "out.jsonl"
    write_questions(qfile, ids=("q01",))
    monkeypatch.setattr(run_answers, "retrieve", lambda *a, **k: hits())
    run_answers.main(["--questions", str(qfile), "--out", str(out), "--no-cache"],
                     provider=FakeProvider(answer_json()))
    assert json.loads(out.read_text(encoding="utf-8").splitlines()[0])["temperature"] == 0.0
