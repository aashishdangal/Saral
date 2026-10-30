"""Provider-agnostic LLM client.

Everything else in Saral talks to `get_client()` and `generate()`, never to a vendor SDK,
so switching provider (e.g. to Groq) means adding one class, not rewriting callers.
"""

from __future__ import annotations

import os
import random
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from typing import Protocol

from dotenv import load_dotenv


class ErrorKind(str, Enum):
    MISSING_CONFIG = "MISSING_CONFIG"
    INVALID_KEY = "INVALID_KEY"
    REGION_BLOCKED = "REGION_BLOCKED"
    MODEL_NOT_FOUND = "MODEL_NOT_FOUND"
    QUOTA_EXHAUSTED = "QUOTA_EXHAUSTED"
    UNKNOWN = "UNKNOWN"


# What the developer should do for each kind. Shown by check_llm and attached to LLMError.
FIXES: dict[ErrorKind, str] = {
    ErrorKind.MISSING_CONFIG: "Copy .env.example to .env and fill in LLM_PROVIDER, LLM_MODEL and LLM_API_KEY.",
    ErrorKind.INVALID_KEY: "The API key was rejected. Check that LLM_API_KEY in .env is a key created at "
    "aistudio.google.com/apikey, and not an OAuth token or a key from another service. A newly created key "
    "can take a minute or two to become active - if you just made it, wait and retry. If the error was 403 "
    "PERMISSION_DENIED, the key may be restricted, the Generative Language API may not be enabled for its "
    "project, or Google may have flagged the key as leaked.",
    ErrorKind.REGION_BLOCKED: "Google does not serve this location/network. Try another network or VPN to confirm, "
    "and consider a fallback provider.",
    ErrorKind.MODEL_NOT_FOUND: "The model name is not available. Check LLM_MODEL in .env against the model list in AI Studio.",
    ErrorKind.QUOTA_EXHAUSTED: "Free-tier rate limit or daily quota hit. Wait a minute and retry; check usage in AI Studio.",
    ErrorKind.UNKNOWN: "Unrecognised failure. This also covers network-level problems (DNS failure, timeout, "
    "connection reset, an ISP-level block): check your internet connection first - a slow or cold "
    "connection can stall for over a minute - before suspecting the key. See the detail line above.",
}


class LLMError(Exception):
    """An LLM failure with a machine-readable `kind` and a what-to-do message."""

    def __init__(self, kind: ErrorKind, detail: str = ""):
        self.kind = kind
        self.fix = FIXES[kind]
        message = f"{kind.value}: {detail + ' ' if detail else ''}{self.fix}"
        super().__init__(message)


def parse_temperature(raw: str | None) -> float:
    """LLM_TEMPERATURE text -> float. Unset/empty means 0.0.

    Why 0: the same citizen question should get the same answer, and evals need repeatable
    runs. 0 means "nearly always the same", NOT "correct": the model can still be wrong, and
    hosted models are not bit-for-bit deterministic. Gemini accepts [0, 2].
    The message names the variable but never echoes a secret (the value is not one)."""
    text = (raw or "").strip()
    if not text:
        return 0.0
    try:
        value = float(text)
    except ValueError:
        raise LLMError(ErrorKind.MISSING_CONFIG, "LLM_TEMPERATURE must be a number between 0 and 2.") from None
    # NaN fails every comparison, so test it by `not (lo <= v <= hi)`; that also rejects inf.
    if not (0.0 <= value <= 2.0):
        raise LLMError(ErrorKind.MISSING_CONFIG, "LLM_TEMPERATURE must be a number between 0 and 2.")
    return value


def temperature_from_env() -> float:
    """Just the temperature, for callers (the answer cache) that must not need an API key."""
    load_dotenv()
    return parse_temperature(os.getenv("LLM_TEMPERATURE"))


@dataclass
class LLMConfig:
    provider: str
    model: str
    api_key: str
    temperature: float = 0.0

    @classmethod
    def from_env(cls) -> LLMConfig:
        load_dotenv()
        provider = os.getenv("LLM_PROVIDER", "").strip()
        model = os.getenv("LLM_MODEL", "").strip()
        api_key = os.getenv("LLM_API_KEY", "").strip()
        missing = [n for n, v in (("LLM_PROVIDER", provider), ("LLM_MODEL", model), ("LLM_API_KEY", api_key)) if not v]
        if missing:
            raise LLMError(ErrorKind.MISSING_CONFIG, f"Not set: {', '.join(missing)}.")
        temperature = parse_temperature(os.getenv("LLM_TEMPERATURE"))
        return cls(provider=provider, model=model, api_key=api_key, temperature=temperature)

    def __repr__(self) -> str:
        # Why: dataclass's default repr would print the key into logs and tracebacks.
        return (f"LLMConfig(provider={self.provider!r}, model={self.model!r}, "
                f"temperature={self.temperature!r}, api_key=<hidden>)")


@dataclass
class LLMResponse:
    text: str
    model: str
    prompt_tokens: int | None
    response_tokens: int | None
    latency_ms: int


class LLMProvider(Protocol):
    def generate(self, prompt: str) -> LLMResponse: ...


def classify_error(exc: Exception) -> LLMError:
    """Map a raw SDK exception to an LLMError kind.

    Why: "it failed" is useless when five different things can break (key, region, model
    name, quota, ...). Each has a different fix. We decide on status code / status string first and
    message text only as a fallback, never on SDK exception classes because those move between SDK versions.
    """
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    status = str(getattr(exc, "status", "") or "").upper()
    lower = f"{getattr(exc, 'message', '')} {exc}".lower()

    # Structured signals (numeric code, status string) first: they are stable. Message text
    # is only a fallback because wording changes and can mention unrelated words.
    if status == "FAILED_PRECONDITION" or (code == 403 and "location" in lower):
        kind = ErrorKind.REGION_BLOCKED
    elif code in (401, 403) or status in ("UNAUTHENTICATED", "PERMISSION_DENIED"):
        kind = ErrorKind.INVALID_KEY
    elif code == 429 or status == "RESOURCE_EXHAUSTED":
        kind = ErrorKind.QUOTA_EXHAUSTED
    elif code == 404 or status == "NOT_FOUND":
        kind = ErrorKind.MODEL_NOT_FOUND
    elif any(t in lower for t in ("api_key_invalid", "api key not valid", "unauthenticated",
                                  "invalid authentication credentials")):
        kind = ErrorKind.INVALID_KEY
    elif "user location" in lower or "failed_precondition" in lower:
        kind = ErrorKind.REGION_BLOCKED
    elif "resource_exhausted" in lower or "quota" in lower:
        kind = ErrorKind.QUOTA_EXHAUSTED
    elif "not found" in lower or "not_found" in lower:
        kind = ErrorKind.MODEL_NOT_FOUND
    else:
        kind = ErrorKind.UNKNOWN
    err = LLMError(kind)
    err.__cause__ = exc
    return err


class GeminiProvider:
    def __init__(self, config: LLMConfig):
        # Imported here so modules that only need the config/error types don't pay the SDK import.
        from google import genai

        self._model = config.model
        self._temperature = config.temperature
        self._client = genai.Client(api_key=config.api_key)

    def generate(self, prompt: str) -> LLMResponse:
        from google.genai import types

        start = time.perf_counter()
        try:
            # Temperature lives in config, not in generate(prompt), so the Provider protocol
            # stays vendor-neutral.
            resp = self._client.models.generate_content(
                model=self._model,
                contents=prompt,
                config=types.GenerateContentConfig(temperature=self._temperature),
            )
        except Exception as exc:  # classified and re-raised as LLMError
            raise classify_error(exc) from exc
        usage = getattr(resp, "usage_metadata", None)
        return LLMResponse(
            text=resp.text or "",
            model=self._model,
            prompt_tokens=getattr(usage, "prompt_token_count", None),
            response_tokens=getattr(usage, "candidates_token_count", None),
            latency_ms=int((time.perf_counter() - start) * 1000),
        )


# --- retry on quota errors -------------------------------------------------------------
# Retry tuning is not a secret and nobody needs to change it per machine, so these are
# module constants rather than env vars. 4 attempts = 3 waits of ~2, 4, 8 s (about 14 s
# worst case): long enough to ride out a per-minute burst limit, short enough that a
# citizen is not left staring at a spinner. A daily quota will not clear in 14 s; that is
# what the answer cache and the friendly message are for.
RETRY_MAX_ATTEMPTS = 4
RETRY_BASE_DELAY_S = 2.0
RETRY_MAX_DELAY_S = 30.0
# Jitter shrinks each wait to between (1 - RETRY_JITTER) and 1.0 of its ceiling, so many
# clients that were rejected together do not all come back at the same instant.
RETRY_JITTER = 0.5


class RetryingProvider:
    """Wrap ANY LLMProvider and retry it when it reports QUOTA_EXHAUSTED.

    Why a wrapper and not code inside GeminiProvider: the rule is about rate limits, not
    about Gemini, and a future Groq provider should get it for free.

    Only QUOTA_EXHAUSTED is retried. INVALID_KEY / REGION_BLOCKED / MODEL_NOT_FOUND /
    MISSING_CONFIG cannot be fixed by waiting, and re-sending a rejected key is behaviour
    we do not want. UNKNOWN (which includes network blips) is deliberately NOT retried
    either: CLAUDE.md names only 429 / RESOURCE_EXHAUSTED. Whether to retry UNKNOWN is an
    open question carried forward.
    """

    def __init__(
        self,
        provider: LLMProvider,
        max_attempts: int = RETRY_MAX_ATTEMPTS,
        base_delay_s: float = RETRY_BASE_DELAY_S,
        max_delay_s: float = RETRY_MAX_DELAY_S,
        sleep: Callable[[float], None] = time.sleep,  # injectable so tests never wait
        rand: Callable[[], float] = random.random,  # injectable so jitter is testable
    ):
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        self._provider = provider
        self._max_attempts = max_attempts
        self._base = base_delay_s
        self._max = max_delay_s
        self._sleep = sleep
        self._rand = rand

    def delay_for(self, retry_number: int) -> float:
        """Wait before retry number `retry_number` (0 = the first retry): base * 2**n, capped,
        then shrunk by jitter."""
        ceiling = min(self._max, self._base * (2**retry_number))
        return ceiling * (1.0 - RETRY_JITTER * (1.0 - self._rand()))

    def generate(self, prompt: str) -> LLMResponse:
        for attempt in range(self._max_attempts):
            try:
                return self._provider.generate(prompt)
            except LLMError as exc:
                if exc.kind is not ErrorKind.QUOTA_EXHAUSTED:
                    raise  # waiting cannot help: surface it at once
                if attempt < self._max_attempts - 1:
                    self._sleep(self.delay_for(attempt))
                    continue
            # Out of attempts: the caller falls back to the answer cache. Raised OUTSIDE the
            # except block and without `from`, so the provider's exception is NOT chained on:
            # a raw SDK error can echo the request (question + retrieved chunks), and a
            # traceback logged later would print that chain. The detail names only the count.
            raise LLMError(ErrorKind.QUOTA_EXHAUSTED, f"Still rate-limited after {self._max_attempts} attempts.")
        raise AssertionError("unreachable")  # the loop always returns or raises


# Add new providers here (e.g. "groq": GroqProvider).
PROVIDERS: dict[str, type] = {"gemini": GeminiProvider}


def get_client(config: LLMConfig | None = None) -> LLMProvider:
    config = config or LLMConfig.from_env()
    provider_cls = PROVIDERS.get(config.provider.lower())
    if provider_cls is None:
        supported = ", ".join(sorted(PROVIDERS))
        raise LLMError(
            ErrorKind.MISSING_CONFIG,
            f"Unknown LLM_PROVIDER {config.provider!r}. Supported: {supported}.",
        )
    return provider_cls(config)
