# 001 – Project setup

**Phase:** 1 · **Issue:** #__ (pending) · **PR:** #__ (pending) · **Date:** 2026-10-10

## What we did
We turned a folder containing only docs into a working Python project skeleton: one folder per part of the pipeline (`crawler/`, `processing/`, `rag/`, `api/`, `db/`, `eval/`, `tests/`), a pinned `requirements.txt`, tool settings in `pyproject.toml`, a `.env.example` listing every config key, and a `README.md` with the "not an official government website" disclaimer. We also added 10 tests that check the skeleton itself. There is deliberately no crawling, embedding, database or LLM code yet.

## Why we did it
Every later step (crawl, process, embed, retrieve, answer, website) needs somewhere to live and a repeatable way to install and test it. Doing this first means that when a later step breaks, we know the foundation is fine. Because Saral is a real product, we also set up the safety rails early: secrets stay out of git, and versions are fixed.

## New concepts
- **Virtual environment (venv):** a private copy of Python and its packages inside `.venv\`. Example: project A needs `fastapi 0.143.0`, another project needs an older one. Installed globally they would clash; in separate venvs they don't. `.venv\` is never committed.
- **Pinning (`==`):** `scrapy==2.19.0` means exactly that version, while `scrapy>=2` means "whatever is newest today". Loose ranges mean your laptop and the hosted server could silently run different code. For an app people rely on, we want the same versions everywhere.
- **`.env` vs `.env.example`:** `.env` holds real values (API keys, DB password) and is gitignored. `.env.example` is committed with every key but empty values, so a newcomer knows what to fill in. Free-tier LLM keys pushed to a public repo get scraped and abused within hours, so a real `.env` is never committed.
- **`pyproject.toml` for tool config only:** a standard file where tools read settings. Ours only configures ruff and pytest; it does not describe a package to publish.
- **`__init__.py`:** an (often empty) file that makes a folder an importable package, so `from rag import ...` works. `content/` and `rag/prompts/` hold Markdown/YAML and prompt text, not Python, so they have no `__init__.py`.
- **pytest discovery (`testpaths`):** tells pytest where to look for `test_*.py` files, so a plain `pytest` finds them.
- **Linting vs testing:** ruff (a linter) reads code without running it and flags unused imports, style problems and likely typos. pytest runs code and checks behaviour. They catch different mistakes, so we run both.
- **`.gitkeep`:** git cannot store an empty folder. A placeholder file named `.gitkeep` lets `data/raw/` and `data/processed/` exist. Everything else in `data/` is gitignored.
- **Raw vs processed data:** crawled files go in `data/raw/`, untouched; cleaned output goes to `data/processed/`. If we improve cleaning later, we reprocess without re-crawling slow government servers.

## How it works
- `requirements.txt`: 10 directly-needed packages pinned with `==`. A commented block defers heavy ones: embeddings/torch (step 003), HTML/PDF extraction (007), OCR (009).
- `pyproject.toml`: ruff and pytest settings.
- `.env.example`: keys `DATABASE_URL`, `LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY`, `EMBEDDING_BACKEND`, `EMBEDDING_SERVICE_URL`, `DATA_RAW_PATH`, `DATA_PROCESSED_PATH`, `TESSDATA_PREFIX`, `CRAWLER_USER_AGENT`, all empty.
- `tests/test_project_structure.py`:
  - `test_python_package_has_init_and_readme` (one run per package) and `test_doc_only_dir_has_readme`: check the layout.
  - `_parse_env_example()`: reads `KEY=value` lines from `.env.example`.
  - `test_env_example_declares_all_keys`: every required key is present.
  - `test_env_example_has_no_real_secrets`: every value is empty or an obvious placeholder like `<your-key>`.

### The main lesson: a test that can't fail proves nothing
The first version of `test_env_example_declares_all_keys` called `pytest.skip` when `.env.example` was missing. That caused real confusion: a reviewer could not read the file (a permission rule blocked it) and decided it was missing, yet the test reported success. It was only resolved by noticing pytest said PASSED rather than SKIPPED. A skip would have meant the file was absent. The fix was `assert ENV_EXAMPLE.is_file(), "..."`, so absence is now a loud failure.

Rule of thumb: use `skip` only when the environment genuinely cannot run the test (say, an optional tool isn't installed). Never skip on the exact condition the test exists to detect.

The secrets test follows the same spirit: "secrets never reach GitHub" was a habit, and is now checked on every test run.

## Alternatives we didn't choose
- **Install torch and the embedding model now:** the backend (ROCm, DirectML, ONNX or CPU) isn't chosen until step 003, our AMD RX 9070 XT has no CUDA, and torch is multi-gigabyte. Pinning early risks downloading the wrong build.
- **Hand-make `frontend/`:** step 019 generates it with `create-next-app`, which would clash with hand-made files.
- **`pip freeze > requirements.txt`:** pins every transitive dependency too, giving a file nobody can read or reason about. We pin only what we chose.
- **Commit a real `.env`:** see the key-scraping point above.

## Try it yourself
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pytest
ruff check .
```
Expect `10 passed` from pytest and `All checks passed!` from ruff.

If `Activate.ps1` is blocked, skip activation and call the venv's Python directly:
```powershell
.venv\Scripts\python.exe -m pytest
.venv\Scripts\python.exe -m ruff check .
```
Experiment: rename `.env.example` temporarily and rerun pytest. The tests should now FAIL, not skip. Rename it back afterwards.

## Problems we hit
- **No toolchain at all.** Python, Git, gh, Node, PostgreSQL and Tesseract were all installed via winget today. The `python.exe` on PATH was just a 0-byte Microsoft Store alias stub.
- **Tesseract had no Nepali.** It installed with only `eng` and `osd`. We downloaded `nep` traineddata from `tessdata_best` into `models\tessdata\`; step 009 must point `TESSDATA_PREFIX` there.
- **`psql` and `tesseract` not on PATH.** Neither installer added itself.
- **`Activate.ps1` blocked** ("running scripts is disabled on this system"). Fix: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` (documented in `README.md`).
- **Unknown PostgreSQL superuser password.** The winget install ran unattended with no password set. Postgres stores only a hash, so it can't be recovered, only reset or reinstalled. Deferred to step 004.
- **pgvector not installed.** No winget package exists; it needs a prebuilt DLL or an MSVC build. Also step 004.

## What's next
Step 002: send a test request to the Gemini API from Nepal. We need to confirm the key works, the region isn't blocked, and the free-tier quota behaves as expected before any pipeline code depends on it.

## Check your understanding
1. Why do we write `fastapi==0.143.0` instead of `fastapi`, and why not use `pip freeze`?
2. A test does `if not path.exists(): pytest.skip(...)`. Why is that dangerous when the test's job is to check that the file exists?
3. Why is `.env.example` committed but `.env` is not, and which test guards this?

<details>
<summary>Answers</summary>

1. Pinning makes every machine run the same version, so behaviour is reproducible. `pip freeze` pins all transitive dependencies too, producing an unreadable file; we pin only what we chose.
2. If the file is missing, the test is skipped rather than failed, so the problem is hidden and nothing alerts you. Use `assert` for the condition under test and `skip` only for environments that can't run it.
3. `.env.example` shows which keys exist, with empty values, which is safe. `.env` has real secrets that would leak. `test_env_example_has_no_real_secrets` checks the example file contains only empty or placeholder values.
</details>
