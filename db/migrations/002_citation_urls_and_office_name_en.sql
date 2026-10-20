-- 002_citation_urls_and_office_name_en.sql
-- Adds two nullable columns to documents AND chunks. Idempotent (ADD COLUMN IF NOT EXISTS).
-- Never edit 001: it is already applied, and the runner checksums applied files.
--
-- citation_urls: every URL an answer should cite for this row. rag/selection.py's cross-site
--   dedup keeps ONE copy of a document that several sites publish and merges the dropped
--   copies' URLs into the kept chunk; CLAUDE.md requires those other URLs be recorded, and
--   this is where they live. NULL means "cite source_url alone". That is true for ~99% of
--   rows, so a NULL is cheaper and clearer than storing a 1-element array 36,000 times.
--
-- office_name_en: the English office name. office_name keeps holding the NEPALI name
--   (developer's decision, 2026-10-19). The English name is added now, ahead of the
--   bilingual UI, because adding a column after the hosted upload would mean rewriting every
--   hosted row (36,644 of them) instead of loading it correctly the first time. Nullable:
--   the UI falls back to office_name when it is missing.
ALTER TABLE documents
    ADD COLUMN IF NOT EXISTS citation_urls  TEXT[],
    ADD COLUMN IF NOT EXISTS office_name_en TEXT;

ALTER TABLE chunks
    ADD COLUMN IF NOT EXISTS citation_urls  TEXT[],
    ADD COLUMN IF NOT EXISTS office_name_en TEXT;
