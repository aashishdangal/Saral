-- 003_text_search_column.sql
-- Keyword search over a NORMALISED copy of the chunk text. Never edit 001/002: applied.
--
-- text_search: rag.normalise.normalise_for_search(text) -- NFC, ZWNJ/ZWJ stripped, Devanagari
--   digits folded to ASCII. db/load_chunks.py fills it at load time and keyword_search
--   normalises the query the same way. chunks.text stays byte-identical: we never show or
--   cite a citizen text we have altered. Nullable so this migration applies to a database
--   that already holds rows; a reload fills it. (~39 MB extra at 36,644 chunks.)
ALTER TABLE chunks ADD COLUMN IF NOT EXISTS text_search TEXT;

-- Queries must use this exact expression, to_tsvector('simple', text_search), or the planner
-- will not use the index.
CREATE INDEX IF NOT EXISTS idx_chunks_text_search_fts
    ON chunks USING GIN (to_tsvector('simple', text_search));

-- The old index covers the raw `text`, nothing queries it, and it costs ~39 MB.
DROP INDEX IF EXISTS idx_chunks_text_fts;
