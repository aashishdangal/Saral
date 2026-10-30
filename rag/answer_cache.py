"""SQLite cache of SERVED answers, so a repeated question costs no LLM call.

Why: free-tier Gemini has rate limits (CLAUDE.md). When retries are exhausted the caller can
serve a cached answer instead of failing. Same shape as embed_run.VectorCache: one SQLite
file under gitignored data/, WAL, one table, writes in a transaction.

The cache key is the part that matters. See `cache_key`.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import unicodedata
from collections.abc import Sequence
from datetime import UTC, datetime
from enum import Enum
from pathlib import Path
from typing import Any

from rag.answer import PROMPT_VERSION, REPAIR_PROMPT_VERSION, Decision
from rag.search import Hit

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "data" / "cache" / "answers.sqlite"


def _norm_question(q: str) -> str:
    """NFC + collapsed whitespace, so a stray double space or a decomposed Devanagari
    sequence does not cause a pointless miss. Case is NOT folded: we cannot be sure it never
    matters, and a miss only costs one call."""
    return " ".join(unicodedata.normalize("NFC", q).split())


def _text_hash(text: str) -> str:
    """sha256 of the NFC-normalised chunk text (content-addressed, like the embedding cache)."""
    return hashlib.sha256(unicodedata.normalize("NFC", text).encode("utf-8")).hexdigest()


def temperature_text(temperature: float) -> str:
    """Stable text form of a temperature for the key: repr(float(t)), so 0, 0.0 and "0" all
    give '0.0' and 0.7 always gives '0.7'."""
    return repr(float(temperature))


def cache_key(question: str, lang: Enum | str, prompt_version: str, hits: Sequence[Hit],
              temperature: float = 0.0, repair_version: str = REPAIR_PROMPT_VERSION) -> str:
    """sha256 over question, language, prompt version and the retrieved chunks' identity.

    Each part protects against a specific failure:
    - question, lang: a different question or answer language needs a different answer.
    - prompt_version: after a prompt fix, old-prompt answers must not keep being served.
    - temperature: an answer made at another temperature is a different sample and must not
      be replayed. Adding it changed every key, so rows written before 017k-0 simply stop
      matching (they are not deleted; they are just never hit again).
    - repair_version (017l): the pipeline now makes a corrective second call on a rejection, so
      the same question can produce a different final answer than before. Changing the repair
      prompt must not replay answers made under the old one.
    - (source_url, chunk_index) per hit, IN ORDER: after a corpus reload that removes or
      changes chunks, an answer built on chunks that are gone must miss. We do NOT use
      chunk_id: db/load_chunks.py TRUNCATEs and reloads, which reassigns it, so it would
      miss on every reload for no reason. Order matters because the answer cites sources
      by position ([1], [2]...): the same chunks in another order is a different answer.

    - hash of each chunk's text: a re-crawl that edits a page in place (a changed fee) keeps
      the same (source_url, chunk_index), so the pair alone would serve the old fee.
    - crawl_date is deliberately NOT in the key: identical text means the answer is still
      grounded, so a re-crawl that changed nothing should not force a new LLM call. The
      displayed crawl date stays accurate because citations are rendered from the LIVE hits,
      not from the cached row (the cache holds only the answer JSON; source ids resolve
      against current retrieval). Do not "fix" this by adding the date.

    JSON encodes the parts, so no choice of characters in a question or URL can make two
    different inputs produce the same string (as a naive "a|b|c" join could).
    """
    lang_value = lang.value if isinstance(lang, Enum) else str(lang)
    payload = [
        _norm_question(question),
        lang_value,
        prompt_version,
        temperature_text(temperature),
        repair_version,
        [[h.source_url, h.chunk_index, _text_hash(h.text)] for h in hits],
    ]
    blob = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


class AnswerCache:
    def __init__(self, path: Path = DEFAULT_PATH, prompt_version: str = PROMPT_VERSION,
                 temperature: float = 0.0):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.prompt_version = prompt_version
        self.temperature = temperature
        self.db = sqlite3.connect(path)
        # WAL: a kill mid-write leaves the last committed state intact, never a torn row.
        self.db.execute("PRAGMA journal_mode=WAL")
        # model / prompt_version / created_at are not part of the lookup (prompt_version is
        # inside the key); they are stored so a later reader can judge how old and how
        # trustworthy an entry is.
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS answers ("
            "key TEXT PRIMARY KEY, question TEXT NOT NULL, lang TEXT NOT NULL, "
            "model TEXT NOT NULL, prompt_version TEXT NOT NULL, created_at TEXT NOT NULL, "
            "answer_json TEXT NOT NULL)"
        )
        self.db.commit()

    def get(self, question: str, lang: Enum | str, hits: Sequence[Hit]) -> dict[str, Any] | None:
        key = cache_key(question, lang, self.prompt_version, hits, self.temperature)
        row = self.db.execute("SELECT answer_json FROM answers WHERE key = ?", (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def put(self, question: str, lang: Enum | str, hits: Sequence[Hit], decision: Decision, model: str) -> bool:
        """Store a SERVED answer. Returns False (and stores nothing) for an abstention.

        Why: an abstention is a failure we may fix with a better prompt or corpus; caching it
        would deny the question a fresh chance."""
        if not decision.serve or decision.answer is None:
            return False
        key = cache_key(question, lang, self.prompt_version, hits, self.temperature)
        lang_value = lang.value if isinstance(lang, Enum) else str(lang)
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO answers "
                "(key, question, lang, model, prompt_version, created_at, answer_json) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    key,
                    question,
                    lang_value,
                    model,
                    self.prompt_version,
                    datetime.now(UTC).isoformat(timespec="seconds"),
                    json.dumps(decision.answer, ensure_ascii=False),
                ),
            )
        return True

    def count(self) -> int:
        return self.db.execute("SELECT COUNT(*) FROM answers").fetchone()[0]

    def close(self) -> None:
        self.db.close()
