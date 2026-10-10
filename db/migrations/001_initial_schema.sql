-- 001_initial_schema.sql
-- Documents + chunks, with pgvector. Written to be idempotent (IF NOT EXISTS everywhere).
-- Comments may contain Devanagari; the migration runner reads this file as UTF-8.
--
-- NOTE: once a migration has been applied anywhere, never edit it. The runner stores a
-- checksum and refuses to continue if an applied file changes. Write 002_... instead.
-- (Also: CREATE INDEX CONCURRENTLY and VACUUM cannot run inside a migration transaction.)

CREATE EXTENSION IF NOT EXISTS vector;   -- pgvector: halfvec type, HNSW indexes
-- pg_trgm is installed so its functions are available for experiments. Its index is NOT
-- created yet; see the note near the end of this file.
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- ---------------------------------------------------------------------------
-- documents: one row per crawled source document (page or PDF).
--
-- NOT NULL alone accepts '' and 'unknown', which are indistinguishable from real data, so
-- the important columns also have CHECK constraints.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS documents (
    id               BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,  -- surrogate key
    source_url       TEXT        NOT NULL UNIQUE,   -- one row per URL; re-crawls update it
    title            TEXT,
    crawl_date       TIMESTAMPTZ NOT NULL,          -- when we last fetched it (shown in citations)
    content_hash     TEXT        NOT NULL,          -- hash of the content, for dedup
    office_name      TEXT        NOT NULL CHECK (office_name <> ''),
    -- TEXT + CHECK rather than a Postgres ENUM: adding a value to an ENUM is its own
    -- migration, while a CHECK can be dropped and re-added easily. All four levels are
    -- allowed now so Phase 3 (district/local) needs no schema change.
    government_level TEXT        NOT NULL
        CHECK (government_level IN ('federal', 'provincial', 'district', 'local')),
    province         TEXT,      -- nullable: federal documents belong to no single province
    district         TEXT,      -- nullable: only district/local documents have one
    local_level      TEXT,      -- nullable: only local-level documents have one
    -- Nullable on purpose: keep/skip classification runs AFTER ingestion, so NULL means
    -- "not yet classified" and WHERE document_type IS NULL is a review queue. A NOT NULL
    -- column would just get filled with 'other', which is worse than NULL. The rule
    -- "do not upload unclassified chunks" belongs in the pipeline, not in a constraint.
    document_type    TEXT,      -- e.g. service page, citizen charter, form
    -- 'mixed' is genuine data for a bilingual page. Language detection always gives a best
    -- guess, so there is no 'unknown' value.
    language         TEXT        NOT NULL CHECK (language IN ('ne', 'en', 'mixed')),
    is_ocr           BOOLEAN     NOT NULL DEFAULT FALSE,  -- text came from OCR (less reliable)
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- A provincial document without a province can never be filtered by location.
    CONSTRAINT documents_provincial_has_province
        CHECK (government_level <> 'provincial' OR province IS NOT NULL)
);

-- Deliberately NOT unique. Federal circulars are reposted on many sites; the policy for
-- keeping one canonical copy and recording the other URLs is decided in step 010 (dedup).
-- A unique constraint here would pre-empt that decision. This index just makes lookups fast.
CREATE INDEX IF NOT EXISTS idx_documents_content_hash ON documents (content_hash);

-- ---------------------------------------------------------------------------
-- chunks: one row per chunk of a document's text; this is what retrieval searches.
--
-- The metadata columns below DUPLICATE data from documents on purpose:
--   1. Only service-relevant chunks are uploaded to the 500 MB hosted database, not the
--      whole documents table, so a chunk row must be self-sufficient there.
--   2. Every answer must cite its source link and show when it was last crawled, so
--      source_url and crawl_date must come back with whatever retrieval returns, and
--      location filters must work without a join.
-- The cost is a little extra storage and a CONSISTENCY RULE: any change to a document's
-- metadata (especially crawl_date on a re-crawl) requires rewriting its chunks, or they
-- will keep citing stale values.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS chunks (
    id               BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id      BIGINT      NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    chunk_index      INTEGER     NOT NULL,          -- position within the document
    text             TEXT        NOT NULL,
    token_count      INTEGER,
    -- halfvec = 16-bit floats: half the storage of vector(1024), needed for the 500 MB limit.
    -- Nullable: chunks are created in step 012, vectors are filled in by step 013.
    embedding        halfvec(1024),
    embedding_model  TEXT,                          -- which model made the vector

    -- denormalized from documents (see comment above); same constraints as there
    government_level TEXT        NOT NULL
        CHECK (government_level IN ('federal', 'provincial', 'district', 'local')),
    province         TEXT,
    district         TEXT,
    local_level      TEXT,
    language         TEXT        NOT NULL CHECK (language IN ('ne', 'en', 'mixed')),
    source_url       TEXT        NOT NULL,
    crawl_date       TIMESTAMPTZ NOT NULL,
    office_name      TEXT        NOT NULL CHECK (office_name <> ''),
    title            TEXT,
    -- Retrieval must return these so the answer layer can warn that OCR text is less
    -- reliable, and show "citizen charter" / "form" next to a citation.
    is_ocr           BOOLEAN     NOT NULL DEFAULT FALSE,
    document_type    TEXT,

    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- This also creates an index leading with document_id, so no separate document_id index.
    UNIQUE (document_id, chunk_index),
    CONSTRAINT chunks_provincial_has_province
        CHECK (government_level <> 'provincial' OR province IS NOT NULL)
);

-- Keyword search. PostgreSQL has no Nepali stemmer, so the 'simple' config (lowercase +
-- split on word boundaries, no stemming) is the correct choice. Queries must use the same
-- expression -- to_tsvector('simple', text) -- or this index will not be used.
CREATE INDEX IF NOT EXISTS idx_chunks_text_fts
    ON chunks USING GIN (to_tsvector('simple', text));

-- Vector similarity (cosine). HNSW needs no training step, unlike IVFFlat.
--
-- For a large bulk load it is much faster to drop this index, load the vectors, then
-- recreate it. The exact statement (raise maintenance_work_mem first so the build fits
-- in memory):
--
--     SET maintenance_work_mem = '1GB';
--     CREATE INDEX idx_chunks_embedding_hnsw
--         ON chunks USING hnsw (embedding halfvec_cosine_ops);
--
-- WARNING: once this migration is recorded in schema_migrations, `python -m db.migrate`
-- will NOT recreate a dropped index. Step 013 must do drop -> load -> recreate itself.
CREATE INDEX IF NOT EXISTS idx_chunks_embedding_hnsw
    ON chunks USING hnsw (embedding halfvec_cosine_ops);

-- Metadata filters: "filter by the user's location first, then fall back to federal".
-- Leading with government_level serves both the federal fallback and narrower location lookups.
CREATE INDEX IF NOT EXISTS idx_chunks_location
    ON chunks (government_level, province, district);
-- Partial index: most chunks have no local_level, so only index the ones that do.
CREATE INDEX IF NOT EXISTS idx_chunks_local_level
    ON chunks (local_level) WHERE local_level IS NOT NULL;

-- Intentionally NOT created here (every index costs megabytes against the 500 MB budget):
--   * a trigram index on text: estimated 50-100 MB+ for 20-30k Nepali chunks and nothing
--     queries it yet. Create it in the hybrid-search step, after measuring on real data:
--         CREATE INDEX idx_chunks_text_trgm ON chunks USING GIN (text gin_trgm_ops);
--   * an index on language: only 3 distinct values, the planner would not use it.
