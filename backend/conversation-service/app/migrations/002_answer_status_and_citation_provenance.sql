-- Additive migration: explicit answer verification statuses, as_of tracking,
-- citation provenance, and preservation of legacy messages as LEGACY_UNVERIFIED.

ALTER TABLE conversations.messages
    ADD COLUMN IF NOT EXISTS answer_status TEXT NOT NULL DEFAULT 'LEGACY_UNVERIFIED',
    ADD COLUMN IF NOT EXISTS as_of_date DATE,
    ADD COLUMN IF NOT EXISTS verification_meta JSONB NOT NULL DEFAULT '{}'::jsonb,
    ADD COLUMN IF NOT EXISTS hide_citations_ui BOOLEAN NOT NULL DEFAULT FALSE;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'messages_answer_status_check'
    ) THEN
        ALTER TABLE conversations.messages
            ADD CONSTRAINT messages_answer_status_check
            CHECK (
                answer_status IN (
                    'VERIFIED',
                    'NEED_CLARIFICATION',
                    'INSUFFICIENT_EVIDENCE',
                    'CONFLICT',
                    'TECHNICAL_ERROR',
                    'LEGACY_UNVERIFIED'
                )
            );
    END IF;
END $$;

-- Never upgrade legacy messages based solely on old grounded=true!
UPDATE conversations.messages
SET answer_status = 'LEGACY_UNVERIFIED'
WHERE role = 'assistant'
  AND answer_status IS NULL;

ALTER TABLE conversations.citations
    ADD COLUMN IF NOT EXISTS chunk_id TEXT,
    ADD COLUMN IF NOT EXISTS section_id TEXT,
    ADD COLUMN IF NOT EXISTS document_version INTEGER NOT NULL DEFAULT 1,
    ADD COLUMN IF NOT EXISTS source_kind TEXT NOT NULL DEFAULT 'LEGACY_UNKNOWN',
    ADD COLUMN IF NOT EXISTS sheet_name TEXT,
    ADD COLUMN IF NOT EXISTS row_start INTEGER,
    ADD COLUMN IF NOT EXISTS row_end INTEGER,
    ADD COLUMN IF NOT EXISTS page_number INTEGER,
    ADD COLUMN IF NOT EXISTS access_scope TEXT;

CREATE INDEX IF NOT EXISTS idx_citations_document_id ON conversations.citations(document_id);
CREATE INDEX IF NOT EXISTS idx_messages_answer_status ON conversations.messages(answer_status);
