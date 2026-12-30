-- Additive migration 003: persist exact document code, clause path,
-- stable section ID, and content hash alongside every citation so
-- reloaded chat history keeps reliable deep-link anchors.

ALTER TABLE conversations.citations
    ADD COLUMN IF NOT EXISTS document_code TEXT,
    ADD COLUMN IF NOT EXISTS clause_path TEXT,
    ADD COLUMN IF NOT EXISTS stable_section_id TEXT,
    ADD COLUMN IF NOT EXISTS content_hash TEXT;
