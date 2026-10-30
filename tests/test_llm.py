"""LLM client tests. No network, no API key, and no real genai.Client is ever built."""

from types import SimpleNamespace

import pytest

from rag import check_llm, llm
from rag.check_llm import has_devanagari
from rag.llm import (
    ErrorKind,
    GeminiProvider,
    LLMConfig,
    LLMError,
    LLMResponse,
    classify_error,
    get_client,
)


@pytest.fixture(autouse=True)
def _no_dotenv(monkeypatch):
    # A developer's real .env must not influence results.
    monkeypatch.setattr(llm, "load_dotenv", lambda *a, **k: False)


@pytest.mark.parametrize("missing", ["LLM_PROVIDER", "LLM_MODEL", "LLM_API_KEY"])
@pytest.mark.parametrize("blank", [False, True])
def test_each_missing_setting_raises_missing_config(monkeypatch, missing, blank):
    # Every variable is validated, not just the key; unset and empty-string both count.
    for name in ("LLM_PROVIDER", "LLM_MODEL", "LLM_API_KEY"):
        monkeypatch.setenv(name, "x")
    if blank:
        monkeypatch.setenv(missing, "")
    else:
        monkeypatch.delenv(missing)
    with pytest.raises(LLMError) as info:
        LLMConfig.from_env()
    assert info.value.kind == ErrorKind.MISSING_CONFIG
    assert missing in str(info.value)


def test_unknown_provider_lists_supported():
    with pytest.raises(LLMError) as info:
        get_client(LLMConfig(provider="nope", model="m", api_key="k"))
    assert info.value.kind == ErrorKind.MISSING_CONFIG
    assert "gemini" in str(info.value)


class FakeSDKError(Exception):
    """Stands in for google.genai.errors.APIError (code/status/message attributes)."""

    def __init__(self, code=None, status="", message=""):
        super().__init__(f"{code} {status}. {message}")
        self.code, self.status, self.message = code, status, message


@pytest.mark.parametrize(
    ("exc", "kind"),
    [
        (FakeSDKError(400, "INVALID_ARGUMENT", "API key not valid. Please pass a valid API key."), ErrorKind.INVALID_KEY),
        (FakeSDKError(400, "INVALID_ARGUMENT", "API_KEY_INVALID"), ErrorKind.INVALID_KEY),
        (FakeSDKError(401, "", ""), ErrorKind.INVALID_KEY),
        (FakeSDKError(None, "UNAUTHENTICATED", ""), ErrorKind.INVALID_KEY),
        (FakeSDKError(None, "", "Request had invalid authentication credentials."), ErrorKind.INVALID_KEY),
        (FakeSDKError(400, "FAILED_PRECONDITION", "User location is not supported for the API use."), ErrorKind.REGION_BLOCKED),
        (FakeSDKError(404, "NOT_FOUND", "models/x is not found for API version v1beta"), ErrorKind.MODEL_NOT_FOUND),
        (FakeSDKError(429, "RESOURCE_EXHAUSTED", "You exceeded your current quota"), ErrorKind.QUOTA_EXHAUSTED),
        (FakeSDKError(403, "PERMISSION_DENIED", "API has not been enabled"), ErrorKind.INVALID_KEY),
        # A quota message that merely mentions the API key must not be misfiled as INVALID_KEY.
        (FakeSDKError(429, "RESOURCE_EXHAUSTED", "Quota exceeded for this API key"), ErrorKind.QUOTA_EXHAUSTED),
        (FakeSDKError(500, "INTERNAL", "boom"), ErrorKind.UNKNOWN),
        (RuntimeError("something odd"), ErrorKind.UNKNOWN),
    ],
)
def test_classify_error(exc, kind):
    err = classify_error(exc)
    assert err.kind == kind
    assert err.__cause__ is exc


def test_has_devanagari():
    assert has_devanagari("नेपाल")
    assert has_devanagari("mixed नेपाल text")
    assert not has_devanagari("Nepal")
    assert not has_devanagari("")


def test_config_repr_hides_key():
    cfg = LLMConfig(provider="gemini", model="m", api_key="SECRET-KEY-123")
    assert "SECRET-KEY-123" not in repr(cfg)
    assert "SECRET-KEY-123" not in str(cfg)


def _provider_with(fake_models):
    # Bypass __init__ so no real genai.Client is ever created.
    provider = object.__new__(GeminiProvider)
    provider._model = "fake-model"
    provider._temperature = 0.0
    provider._client = SimpleNamespace(models=fake_models)
    return provider


def test_generate_returns_text_model_and_token_counts():
    usage = SimpleNamespace(prompt_token_count=7, candidates_token_count=3)
    models = SimpleNamespace(generate_content=lambda **kw: SimpleNamespace(text="OK", usage_metadata=usage))
    resp = _provider_with(models).generate("hi")
    assert (resp.text, resp.model, resp.prompt_tokens, resp.response_tokens) == ("OK", "fake-model", 7, 3)
    assert resp.latency_ms >= 0


@pytest.mark.parametrize("usage", [None, SimpleNamespace(other=1)])
def test_generate_tolerates_missing_usage_metadata(usage):
    models = SimpleNamespace(generate_content=lambda **kw: SimpleNamespace(text=None, usage_metadata=usage))
    resp = _provider_with(models).generate("hi")
    assert resp.text == ""
    assert resp.prompt_tokens is None
    assert resp.response_tokens is None


def test_generate_wraps_sdk_errors():
    def boom(**kw):
        raise FakeSDKError(429, "RESOURCE_EXHAUSTED", "quota")

    with pytest.raises(LLMError) as info:
        _provider_with(SimpleNamespace(generate_content=boom)).generate("hi")
    assert info.value.kind == ErrorKind.QUOTA_EXHAUSTED


class FakeClient:
    def __init__(self, replies):
        self._replies = iter(replies)

    def generate(self, prompt):
        return LLMResponse(text=next(self._replies), model="m", prompt_tokens=1, response_tokens=1, latency_ms=5)


def _run_main(monkeypatch, replies):
    monkeypatch.setattr(
        check_llm.LLMConfig, "from_env", classmethod(lambda cls: LLMConfig("gemini", "m", "k" * 10))
    )
    monkeypatch.setattr(check_llm, "get_client", lambda config: FakeClient(replies))
    return check_llm.main()


def test_main_passes_with_good_replies(monkeypatch, capsys):
    assert _run_main(monkeypatch, ["OK", "नागरिकता प्रमाणपत्र पहिचानका लागि चाहिन्छ।"]) == 0
    assert "VERDICT: PASS" in capsys.readouterr().out


def test_main_fails_on_empty_english_reply(monkeypatch, capsys):
    assert _run_main(monkeypatch, ["   ", "नेपाली"]) == 1
    assert "no text" in capsys.readouterr().out


def test_main_fails_when_nepali_reply_has_no_devanagari(monkeypatch):
    assert _run_main(monkeypatch, ["OK", "citizenship"]) == 1
