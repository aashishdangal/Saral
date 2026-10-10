"""Smoke test for the LLM setup: python -m rag.check_llm

Proves from this machine that the key is valid, the region is allowed, the model name
resolves, and Nepali text survives a round trip. Exit code 0 = all good, 1 = something broke.
"""

from __future__ import annotations

import sys

from rag.llm import LLMConfig, LLMError, LLMResponse, get_client


def has_devanagari(text: str) -> bool:
    """True if text contains any character in the Devanagari block (U+0900-U+097F)."""
    # Devanagari block is U+0900-U+097F; written as code points because the raw characters are near-invisible.
    return any(chr(0x0900) <= ch <= chr(0x097F) for ch in text)


def _report(label: str, resp: LLMResponse) -> None:
    print(f"[{label}] {resp.latency_ms} ms, prompt tokens={resp.prompt_tokens}, "
          f"response tokens={resp.response_tokens}")
    print(f"[{label}] reply: {resp.text.strip()[:200]}")


def main() -> int:
    # Why: the Windows console defaults to a legacy code page that garbles Devanagari.
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, OSError, ValueError):  # cosmetic only; carry on
        pass

    worked: list[str] = []
    config = None
    try:
        config = LLMConfig.from_env()
        print(f"provider: {config.provider}")
        print(f"model:    {config.model}")
        print(f"api key:  set ({len(config.api_key)} chars)")
        client = get_client(config)
        worked.append("config loaded")

        english = client.generate("Reply with exactly: OK")
        _report("english", english)
        # Why: a safety block or truncation yields empty text; that must not count as a pass.
        if not english.text.strip():
            print("\nVERDICT: FAIL - the English call returned no text (blocked or truncated reply).")
            return 1
        worked.append("key valid, region allowed, model resolves")

        nepali = client.generate("नेपालीमा एक वाक्यमा भन्नुहोस्: नागरिकता प्रमाणपत्र किन चाहिन्छ?")
        _report("nepali", nepali)
        if not has_devanagari(nepali.text):
            print("\nVERDICT: FAIL - the Nepali reply contained no Devanagari characters.")
            return 1
        worked.append("Nepali round trip")
    except LLMError as err:
        print("\nVERDICT: FAIL")
        print(f"  worked so far: {', '.join(worked) or 'nothing'}")
        print(f"  kind: {err.kind.value}")
        print(f"  fix:  {err.fix}")
        cause = err.__cause__
        if cause is not None:
            detail = f"{type(cause).__name__}: {cause}"
            if config and config.api_key:
                detail = detail.replace(config.api_key, "<hidden>")
            print(f"  detail: {detail[:500]}")
        return 1

    print("\nVERDICT: PASS")
    for item in worked:
        print(f"  ok: {item}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
