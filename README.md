# Saral (सरल)

Saral means "simple" in Nepali. It is a single place where citizens can find out how to get
Nepal government services (passport, citizenship, national ID, driving license, PAN, ...) and
ask questions in Nepali or English. Answers come from a RAG assistant built over content
crawled from official government websites, and every answer cites its sources.

> **DISCLAIMER: Saral is NOT an official government website.** Information may be incomplete
> or out of date. Always confirm fees, documents, and procedures with the official source or
> the relevant office before you travel or pay.

## Setup (Windows PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env   # then fill in your own values; .env is gitignored
pytest
ruff check .
```

Requires Python 3.12.

If `.venv\Scripts\Activate.ps1` fails with "running scripts is disabled on this system",
run this once: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.

## Repo layout

```
crawler/      Scrapy project: spiders, settings, pipelines
processing/   extraction, Preeti conversion, OCR, cleaning, dedup, chunking, tagging
rag/          embeddings, retrieval, LLM client, answer generation (prompts in rag/prompts/)
api/          FastAPI app (JSON only)
db/           schema and migrations
content/      hand-curated, human-verified service pages
eval/         test questions and evaluation scripts
tests/        unit tests
docs/         PROGRESS.md and learning notes
data/         (gitignored) raw/ and processed/ data
```

The `frontend/` (Next.js) is added in a later step.
