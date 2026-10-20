-- 004_text_search_tsv.sql
-- Make keyword RANKING cheap. Never edit 001/002/003: applied and checksummed.
--
-- Why: the GIN index from 003 finds matching rows in milliseconds (lookup is fine), but
--   ts_rank(to_tsvector('simple', text_search), q) then re-parses the full text of EVERY
--   matching row to score it. A common term matches ~10,000 rows, so one question cost up to
--   ~0.6 s. Storing the tsvector means ranking just reads it. This is a ranking-cost fix,
--   not a lookup-cost fix.
--
-- text_search_tsv: a STORED generated column, so Postgres keeps it in step with text_search
--   by itself; db/load_chunks.py never writes it (writes to a generated column are rejected).
--   Only IMMUTABLE expressions are legal in a generated column. The two-argument
--   to_tsvector(config, text) is immutable; the explicit ::regconfig cast is kept so the
--   config is pinned visibly in the DDL rather than left to literal resolution. The form
--   Postgres rejects is the one-argument to_tsvector(text): it reads the run-time
--   default_text_search_config setting, so it is only STABLE.
--
-- Cost, measured on the local DB: ~2.25 KB per row, about +79 MB over 36,644 chunks.
-- The ALTER rewrites the whole table, so expect a minute or two.
--
-- chunks.text and chunks.text_search are both untouched.
ALTER TABLE chunks ADD COLUMN IF NOT EXISTS text_search_tsv tsvector
    GENERATED ALWAYS AS (to_tsvector('simple'::regconfig, text_search)) STORED;

-- Queries now reference the plain column, so the index is over the column too.
CREATE INDEX IF NOT EXISTS idx_chunks_text_search_tsv ON chunks USING GIN (text_search_tsv);

-- Superseded by the index above (same postings, but over an expression); drop it so we do
-- not pay for the same index twice.
DROP INDEX IF EXISTS idx_chunks_text_search_fts;
