"""Swappable text-embedding backends.

Everything else in Saral calls `get_backend()` and `.embed()`, never sentence-transformers
directly. A future GPU backend (ROCm, DirectML, ONNX) is one new class plus one line in
BACKENDS. Documents and queries must always be embedded with the same model.

The model is deliberately hardcoded (MODEL_NAME), not read from the environment: an env
override would make it easy to embed documents with one model and queries with another,
which silently ruins retrieval.

Caveat: a future ONNX or DirectML backend will produce slightly different float values from
this PyTorch CPU one for the same text, so mixing backends between documents and queries is
only approximately safe. Re-embed everything if the backend changes.

Importing this module is cheap on purpose: torch and the ~2 GB model are loaded only when
`embed()` is first called (same idea as the deferred google.genai import in rag/llm.py).
"""

from __future__ import annotations

import math
import os
import sys
import warnings
from collections.abc import Callable
from pathlib import Path
from typing import Protocol, runtime_checkable

from dotenv import load_dotenv

MODEL_NAME = "BAAI/bge-m3"
# Pinned for the same reason MODEL_NAME is hardcoded: vectors are only comparable if the
# weights are identical. The local cache holds two different snapshots of this repo (one
# pytorch_model.bin, one model.safetensors); without a pin a future re-embed could silently
# load different weights than the ones behind the stored vectors.
MODEL_REVISION = "5617a9f61b028005a4858fdac845db406aefb181"
EMBEDDING_DIM = 1024
DEFAULT_BATCH_SIZE = 16


@runtime_checkable
class EmbeddingBackend(Protocol):
    """What every backend must provide. Vectors are 1024-dim and L2-normalized.

    Normalization lets cosine similarity be computed as a plain dot product, which is
    cheaper. It is NOT required by pgvector's cosine operator (<=>); only the inner-product
    operator (<#>) needs unit vectors. We will choose the operator deliberately in step 004.
    Note the vectors are stored as halfvec(1024), so the ~1e-7 norm accuracy measured in
    memory will not survive storage (half precision). That is expected, not a bug.
    """

    name: str
    model_name: str  # stored next to each vector later, so we can detect model mismatches
    dim: int
    device: str

    def embed(self, texts: list[str], batch_size: int | None = None) -> list[list[float]]: ...


def cosine(a: list[float], b: list[float]) -> float:
    """Cosine similarity. Returns 0.0 if either vector is all zeros (undefined otherwise)."""
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(x * x for x in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return sum(x * y for x, y in zip(a, b, strict=True)) / (norm_a * norm_b)


def l2_norm(v: list[float]) -> float:
    return math.sqrt(sum(x * x for x in v))


def _apply_hf_home() -> None:
    """Load .env and make HF_HOME absolute *before* huggingface/torch are imported.

    Why: huggingface_hub reads HF_HOME once at import time, so setting it afterwards is
    silently ignored and the 2.2 GB model would land on C:. Resolving relative paths
    against the repo root keeps `HF_HOME=models/hf` working from any working directory.

    Fragile: this only works if nothing imported huggingface_hub earlier. A future caller
    (FastAPI startup, a pytest session that already imported torch) could defeat it
    silently, hence the warning below.
    """
    if "huggingface_hub" in sys.modules:
        warnings.warn(
            "huggingface_hub was imported before HF_HOME was applied; the model cache may "
            "land in the default location (C:). Import rag.embeddings earlier.",
            stacklevel=2,
        )
    load_dotenv()
    hf_home = os.getenv("HF_HOME", "").strip()
    if hf_home:
        path = Path(hf_home)
        if not path.is_absolute():
            path = Path(__file__).resolve().parent.parent / path
        os.environ["HF_HOME"] = str(path)


class CpuBackend:
    name = "cpu"
    dim = EMBEDDING_DIM
    device = "cpu"
    model_name = MODEL_NAME  # fixed on purpose, see module docstring

    def __init__(self):
        self._model = None  # loaded on first embed()

    def _load(self):
        if self._model is None:
            _apply_hf_home()
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(MODEL_NAME, device="cpu", revision=MODEL_REVISION)
        return self._model

    def embed(self, texts: list[str], batch_size: int | None = None) -> list[list[float]]:
        if not texts:
            return []
        model = self._load()
        # normalize_embeddings=True makes every vector length 1, so cosine similarity equals
        # a plain dot product (cheaper than the full cosine formula).
        vectors = model.encode(
            texts,
            batch_size=batch_size or DEFAULT_BATCH_SIZE,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return vectors.tolist()


_tokenizer = None


def get_tokenizer():
    """The BAAI/bge-m3 tokenizer, loaded once.

    It lives here because documents and queries must be tokenized by the same model, so there
    is exactly one place that knows which model that is (MODEL_NAME). `transformers` is imported
    inside the function for the same reason torch is: importing this module stays cheap.
    """
    global _tokenizer
    if _tokenizer is None:
        _apply_hf_home()
        from transformers import AutoTokenizer

        _tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME, revision=MODEL_REVISION)
    return _tokenizer


# Add new backends here (e.g. "directml": DirectMLBackend).
BACKENDS: dict[str, Callable[[], EmbeddingBackend]] = {"cpu": CpuBackend}


def get_backend(name: str | None = None) -> EmbeddingBackend:
    """Build a backend by name, defaulting to $EMBEDDING_BACKEND, then "cpu"."""
    if name is None:
        load_dotenv()
        name = os.getenv("EMBEDDING_BACKEND", "").strip() or "cpu"
    backend_cls = BACKENDS.get(name.lower())
    if backend_cls is None:
        supported = ", ".join(sorted(BACKENDS))
        raise ValueError(f"Unknown embedding backend {name!r}. Supported: {supported}.")
    return backend_cls()
