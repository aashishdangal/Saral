# 018c – The /report endpoint, and a privacy rule enforced by the table's shape

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-23 · Not yet committed

> **Scope, up front:** this adds `POST /report` and the `reports` table. **Nothing reads reports yet** (no admin view), and the table exists only in the *local* database. Neon gets migration 005 when we deploy in step 023.

## What we did
We added one route, `POST /report` (`api/main.py`), three wire models (`ReportRequest`, `ReportResponse`, `ReportRateLimited` in `api/models.py`), a new migration `db/migrations/005_reports.sql`, and `tests/test_api_report.py`. The form from [022](022-report-form.md) can now really submit. On the frontend, `report.ts` stopped using a hand-written request type and uses the one generated from `api/models.py` (same mechanism as [019b](019b-language-and-api-types.md)). We also changed the Nepali and English email note to say what is actually true: the email is "used only to reply about this report".

Verification: 76 API tests pass, full suite **1976 passed, 1 skipped**, `ruff` clean, frontend 135 tests + typecheck + lint + build clean. Live check: a `curl` POST to a real `uvicorn` returned 201, the row was in the local database (then deleted), and the email was not in the server log.

## Why we did it
Pipeline position: ... -> ask page (021) -> report form (022) -> **report endpoint (018c)** -> deploy (023). CLAUDE.md says every page and answer has a "report wrong info" button. A button that goes nowhere is worse than none, so the endpoint must exist before launch.

## Developer decisions
- **Store in Postgres, not a file.** Render's free disk is wiped on every restart, so a file would silently lose reports.
- **Keep the optional email**, used only to reply; never logged, never sent to the LLM.
- **No IP address and no user-agent stored.**

## New concepts
- **Write connection vs read-only connection.** `rag.search._connect` opens a connection that cannot modify data, so a bug in search code can never damage the corpus. The report route is the *one* place that writes, so it opens its own connection in `_store_report()`. Both go through the same URL helper, `get_target_url()`, which runs the host guard that stops us pointing at the wrong database.
- **Validator (pydantic).** A function attached to a field that cleans or rejects input before your route runs. Example: `_strip_details` turns `"  hi "` into `"hi"`.
- **NUL byte.** The character `\x00`. Postgres `text` cannot store it, so the INSERT would crash and look like a server bug (500). We refuse it up front as a 422 instead.
- **Sliding-window rate limit.** Keep the timestamps of each client's recent requests; allow at most 5 in the last 10 minutes. "Sliding" because old timestamps fall off the back one by one, unlike a counter that resets on the hour.
- **CHECK constraint.** A rule the database itself enforces on every row, such as `lang IN ('ne','en')`.
- **503 vs 500.** 503 means "the service is temporarily unavailable, try later" (database unreachable). 500 means "our code failed in an unexpected way". The frontend can retry on one and not the other.

## How it works
- `api/models.py` -> `ReportRequest` validators, in order:
  1. `_no_nul` rejects `\x00` in `details`, `email`, `page` (message does not echo the input).
  2. `_strip_details` and `_clean_email` strip whitespace; an empty email becomes `None`; a malformed one is rejected with a deliberately loose regex (a bounced reply is the real test).
  3. `_site_path_only` allows `page` to be empty or a path starting with a single `/` (no `//`, no backslash): the same open-redirect rule as the frontend's `safeFromPath`.
  4. `_other_needs_details` is a *cross-field* check (`model_validator`): reason `other` with empty details is rejected. A single-field validator cannot see two fields at once.
- `api/main.py` -> `_report_retry_after()`: under a lock (sync routes run on a thread pool, see [018b](018b-ask-endpoint.md)) it drops timestamps older than 10 minutes, returns the seconds to wait if the client already has 5, otherwise records this attempt. Memory is bounded: when more than 10,000 clients are tracked, it expires old timestamps for everyone and deletes emptied entries.
- `_store_report()`: a plain `INSERT` inside `with psycopg.connect(url)`, which commits on success and rolls back on error. It is a separate function so tests can swap it out and need no database.
- `report()`: rate check, then store. 201 `{"status":"received"}`; 429 with a `Retry-After` header; 503 for `psycopg.OperationalError`; a generic 500 for anything else. Logs only the exception class name and, on success, the reason (one of five fixed words).
- `db/migrations/005_reports.sql`: columns `reason, details, email, page, lang, created_at`, with CHECKs repeating the API rules (allowed reasons, `lang`, `details` at most 2000 characters).

## The reviewer's teaching point
**Keep two kinds of database connection.** Search is read-only so it cannot change the corpus by mistake. The single write path opens its own connection through the same host-guarded URL helper, so "can write" is a rare, visible, auditable thing.

The same idea applies to privacy: **the rule is enforced by design.** There is no IP column, so no code can fill one, and there is nothing to audit later. The rate limiter needs to know who is calling, so it keeps that in process memory only: gone on restart, never written down. Compare 017f, where a rule held by "we hope the data is clean" leaked; here the leak has nowhere to go.

## Alternatives we didn't choose
- **A file or JSON log:** lost on Render restarts, and no constraints.
- **Reusing the read-only connection:** would mean loosening the thing that protects the corpus.
- **Rate limit in the database (store IP + time):** exactly the personal data we decided not to keep.
- **Trust API validation alone:** the CHECK constraints are a second layer, so a future bug or a hand-written INSERT cannot put in a value the rest of the system does not expect.
- **A strict email library:** adds a dependency to catch what a bounce catches anyway.

## Try it yourself
```powershell
.venv\Scripts\Activate.ps1
python -m pytest tests/test_api_report.py -q
ruff check api tests/test_api_report.py
python -m db.migrate --status
```
Expect all report tests to pass, `All checks passed!`, and migration 005 listed in the status for the local target. To see a real submit (needs the local database), start `python -m uvicorn api.main:app --port 8000`, then in a second window:

```powershell
python -c "import httpx; r = httpx.post('http://127.0.0.1:8000/report', json={'reason':'outdated','details':'test','page':'/en/ask','lang':'en'}); print(r.status_code, r.json())"
```
Expect `201 {'status': 'received'}`. Send it six times in a row and the sixth gives `429` with `retry_after_seconds`. Check the server window: there is a line `report stored reason=outdated` and nothing else about you. Delete your test row afterwards (`DELETE FROM reports WHERE details = 'test'` in `psql`).

## Problems we hit
- No blocking problems. Review raised the NUL-byte case and the unbounded rate-limit dictionary; both are now handled and tested.
- `tests/test_api.py::test_ask_cache_works_from_two_threads` failed 2 of 5 runs in review. It is an old test, unrelated to this step, and is recorded as flaky.

## Known limits / carried forward
- **The rate limit is per process and keyed on `request.client.host`.** Behind Render's proxy every visitor may look like the proxy's address; 023 needs `--proxy-headers`. With two instances each counts separately.
- **FastAPI's own 422 body echoes the submitted input** back to the same client. It is not logged, but note it.
- **The Nepali email note** should be checked by a Nepali speaker.
- **Nothing reads reports yet.**

## What's next
017b, 017d and 017e (corpus quality work) before the 023 deploy, per `docs/PROGRESS.md`. At 023 we apply migration 005 to Neon and enable proxy headers.

## Check your understanding
1. Why does `_store_report()` open its own connection instead of using the search one?
2. Why is "no IP column" a stronger privacy guarantee than "we don't log IPs"?
3. Why are the validation rules also written as CHECK constraints in SQL?

<details>
<summary>Answers</summary>

1. The search connection is read-only on purpose, so search code can never change the corpus. The one writer gets its own connection, via the same host-guarded URL helper.
2. A policy can be broken by a later edit or a forgotten debug line. With no column, there is nowhere to put the value, so nothing needs auditing.
3. They are a second layer: if the API validation has a bug or someone inserts by hand, the database still refuses bad values.

**Reviewer's teaching point:** keep a read-only connection for search and a single, separate write path; and let the table's shape enforce the privacy rule.
</details>
