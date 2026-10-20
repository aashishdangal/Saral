"""Enforce the repo layout so it is checked, not assumed."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
ENV_EXAMPLE = ROOT / ".env.example"

# Importable Python packages (need __init__.py). "tests" is not listed: a test cannot
# prove its own folder exists, since pytest would not have collected it otherwise.
PACKAGES = ["crawler", "processing", "rag", "api", "db", "eval"]
# These hold Markdown/YAML and prompt text, not importable Python, so no __init__.py.
DOC_ONLY_DIRS = ["content", "rag/prompts"]
REQUIRED_ENV_KEYS = [
    "DATABASE_URL",
    "HOSTED_DATABASE_URL",
    "LLM_PROVIDER",
    "LLM_MODEL",
    "LLM_API_KEY",
    "EMBEDDING_BACKEND",
    "EMBEDDING_SERVICE_URL",
    "DATA_RAW_PATH",
    "DATA_PROCESSED_PATH",
    "TESSDATA_PREFIX",
    "CRAWLER_USER_AGENT",
]


@pytest.mark.parametrize("name", PACKAGES)
def test_python_package_has_init_and_readme(name):
    assert (ROOT / name / "__init__.py").is_file()
    assert (ROOT / name / "README.md").is_file()


@pytest.mark.parametrize("name", DOC_ONLY_DIRS)
def test_doc_only_dir_has_readme(name):
    assert (ROOT / name / "README.md").is_file()


def _parse_env_example():
    """Return {KEY: value} for every KEY=value line in .env.example."""
    assert ENV_EXAMPLE.is_file(), ".env.example is missing - every config key must be documented there"
    pairs = {}
    for line in ENV_EXAMPLE.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            pairs[key.strip()] = value.strip()
    return pairs


def test_env_example_declares_all_keys():
    missing = [k for k in REQUIRED_ENV_KEYS if k not in _parse_env_example()]
    assert not missing, f"missing keys in .env.example: {missing}"


def test_env_example_has_no_real_secrets():
    # Why: .env.example is committed. A real API key or DB password pasted here would
    # leak to GitHub, so every value must be empty or an obvious placeholder.
    def is_placeholder(v):
        return v == "" or (v.startswith("<") and v.endswith(">")) or bool(
            re.fullmatch(r"your-[a-z0-9-]+-here", v)
        )

    bad = [k for k, v in _parse_env_example().items() if not is_placeholder(v)]
    assert not bad, f"non-placeholder values in .env.example for: {bad}"
