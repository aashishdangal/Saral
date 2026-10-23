-- 005_reports.sql
-- "Report wrong info" submissions from the website (POST /report, step 018c).
-- Never edit an applied migration: put changes in a new, higher-numbered one.
--
-- Privacy (Nepal Individual Privacy Act, 2075): we store only what is needed to act on a report.
--   email is OPTIONAL and used only to reply about that report; it is never logged and never sent
--   to the LLM. There is deliberately NO ip / user-agent column: the rate limit lives in API
--   memory only.
--
-- The CHECK constraints repeat the API's validation so a bug or a hand-written INSERT cannot
-- put a value in that the rest of the system does not expect.
CREATE TABLE IF NOT EXISTS reports (
    id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    reason     TEXT NOT NULL
        CHECK (reason IN ('wrong_fee', 'wrong_documents', 'outdated', 'wrong_office', 'other')),
    details    TEXT NOT NULL CHECK (char_length(details) <= 2000),
    email      TEXT,
    -- Site path the visitor reported from, e.g. '/ne/ask?q=...'; '' for the site in general.
    page       TEXT NOT NULL DEFAULT '',
    lang       TEXT NOT NULL CHECK (lang IN ('ne', 'en')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
