"""Tests for rag/embeddings.py. None of these load the model or touch the network
(except the opt-in slow test)."""

from __future__ import annotations

import math
import os
import subprocess
import sys
import types
from pathlib import Path

import pytest

from rag import embeddings
from rag.embeddings import BACKENDS, CpuBackend, EmbeddingBackend, cosine, get_backend, l2_norm


class FakeBackend:
    """Minimal implementation of the Protocol, used to prove the contract is easy to meet."""

    name = "fake"
    model_name = "fake-model"
    dim = 4
    device = "none"

    def embed(self, texts: list[str], batch_size: int | None = None) -> list[list[float]]:
        return [[1.0, 0.0, 0.0, 0.0] for _ in texts]


def test_fake_backend_conforms_to_protocol_and_registry_builds_it(monkeypatch):
    # EmbeddingBackend is @runtime_checkable, so isinstance checks the attributes exist.
    monkeypatch.setitem(BACKENDS, "fake", FakeBackend)
    backend = get_backend("fake")
    assert isinstance(backend, EmbeddingBackend)
    assert (backend.name, backend.dim, backend.device) == ("fake", 4, "none")
    assert backend.embed(["a", "b"]) == [[1.0, 0, 0, 0], [1.0, 0, 0, 0]]


def test_cpu_backend_conforms_to_protocol():
    assert isinstance(CpuBackend(), EmbeddingBackend)
    assert CpuBackend().model_name == "BAAI/bge-m3"


def test_get_backend_cpu_is_lazy():
    backend = get_backend("cpu")
    assert isinstance(backend, CpuBackend)
    assert backend._model is None  # constructing must not load the model
    assert backend.dim == 1024 and backend.device == "cpu"


def test_get_backend_defaults_to_env_then_cpu(monkeypatch):
    monkeypatch.setattr(embeddings, "load_dotenv", lambda: None)  # ignore a real .env
    monkeypatch.delenv("EMBEDDING_BACKEND", raising=False)
    assert isinstance(get_backend(), CpuBackend)
    monkeypatch.setenv("EMBEDDING_BACKEND", "nope")
    with pytest.raises(ValueError, match="cpu"):
        get_backend()


def test_unknown_backend_lists_supported():
    with pytest.raises(ValueError) as exc:
        get_backend("quantum")
    assert "quantum" in str(exc.value) and "cpu" in str(exc.value)


def test_cpu_backend_empty_input_does_not_load_model():
    backend = CpuBackend()
    assert backend.embed([]) == []
    assert backend._model is None


def test_cosine_known_values():
    assert cosine([1, 0], [1, 0]) == pytest.approx(1.0)
    assert cosine([1, 0], [0, 1]) == pytest.approx(0.0)
    assert cosine([1, 0], [-1, 0]) == pytest.approx(-1.0)
    assert cosine([3, 4], [6, 8]) == pytest.approx(1.0)  # scale does not matter


def test_cosine_zero_vector_is_zero_not_error():
    assert cosine([0, 0], [1, 2]) == 0.0
    assert cosine([0, 0], [0, 0]) == 0.0


def test_l2_norm():
    assert l2_norm([3.0, 4.0]) == pytest.approx(5.0)
    assert l2_norm([0.0, 0.0]) == 0.0
    assert math.isclose(l2_norm([1.0]), 1.0)


REPO_ROOT = Path(__file__).resolve().parent.parent


def _heavy_modules_after(code: str) -> str:
    """Run `code` in a fresh interpreter (cwd = repo root) and print heavy modules loaded."""
    probe = code + "; import sys; print([m for m in ('torch', 'sentence_transformers') if m in sys.modules])"
    result = subprocess.run([sys.executable, "-c", probe], cwd=REPO_ROOT, check=False,
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def test_importing_embeddings_does_not_import_torch():
    assert _heavy_modules_after("import rag.embeddings") == "[]"


def test_import_guard_positive_control():
    # Proves the detection above can fail: importing torch must be flagged.
    assert "torch" in _heavy_modules_after("import torch")


def test_embed_passes_normalize_batch_size_and_returns_lists(monkeypatch):
    calls = {}

    class FakeArray:  # mimics the numpy array's .tolist()
        def tolist(self):
            return [[0.0] * 1024]

    class FakeST:
        def __init__(self, name, device, revision):
            calls["init"] = (name, device, revision)

        def encode(self, texts, **kwargs):
            calls["encode"] = (texts, kwargs)
            return FakeArray()

    fake_module = types.ModuleType("sentence_transformers")
    fake_module.SentenceTransformer = FakeST
    monkeypatch.setitem(sys.modules, "sentence_transformers", fake_module)
    monkeypatch.setattr(embeddings, "_apply_hf_home", lambda: None)

    out = CpuBackend().embed(["x"], batch_size=7)
    assert calls["init"] == ("BAAI/bge-m3", "cpu", embeddings.MODEL_REVISION)  # pinned weights
    assert calls["encode"][1]["normalize_embeddings"] is True
    assert calls["encode"][1]["batch_size"] == 7
    assert isinstance(out, list) and isinstance(out[0], list)


def test_apply_hf_home_relative_resolves_against_repo_root(monkeypatch):
    monkeypatch.setattr(embeddings, "load_dotenv", lambda: None)
    monkeypatch.setenv("HF_HOME", "models/hf")
    embeddings._apply_hf_home()
    assert Path(os.environ["HF_HOME"]) == REPO_ROOT / "models" / "hf"


def test_apply_hf_home_absolute_unchanged(monkeypatch, tmp_path):
    monkeypatch.setattr(embeddings, "load_dotenv", lambda: None)
    monkeypatch.setenv("HF_HOME", str(tmp_path))
    embeddings._apply_hf_home()
    assert os.environ["HF_HOME"] == str(tmp_path)


def test_apply_hf_home_empty_left_alone(monkeypatch):
    monkeypatch.setattr(embeddings, "load_dotenv", lambda: None)
    monkeypatch.setenv("HF_HOME", "")
    embeddings._apply_hf_home()
    assert os.environ["HF_HOME"] == ""


@pytest.mark.slow
@pytest.mark.skipif(os.getenv("SARAL_RUN_MODEL_TESTS") != "1",
                    reason="needs the real model; set SARAL_RUN_MODEL_TESTS=1")
def test_real_model_dimension_and_norm():
    vec = get_backend("cpu").embed(["passport kasari banaune"])[0]
    assert len(vec) == 1024
    assert l2_norm(vec) == pytest.approx(1.0, abs=1e-3)
