-- Additive migration: governance workflow, versioning, provenance, validity semantics,
-- embedding fingerprints, deletion state, revisions, and upgrade checkpoints.
-- Existing rows are preserved intact and marked LEGACY_UNVERIFIED where human approval is unknown.

ALTER TABLE documents.documents
    ADD COLUMN IF NOT EXISTS workflow_status TEXT NOT NULL DEFAULT 'PUBLISHED',
    ADD COLUMN IF NOT EXISTS review_status TEXT NOT NULL DEFAULT 'LEGACY_UNVERIFIED',
    ADD COLUMN IF NOT EXISTS version_number INTEGER NOT NULL DEFAULT 1,
    ADD COLUMN IF NOT EXISTS active_index_version INTEGER NOT NULL DEFAULT 1,
    ADD COLUMN IF NOT EXISTS version_group_id UUID,
    ADD COLUMN IF NOT EXISTS supersedes_document_id UUID REFERENCES documents.documents(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS superseded_by_document_id UUID REFERENCES documents.documents(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS approved_by UUID,
    ADD COLUMN IF NOT EXISTS approved_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS revoked_by UUID,
    ADD COLUMN IF NOT EXISTS revoked_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS revocation_reason TEXT,
    ADD COLUMN IF NOT EXISTS validity_mode TEXT NOT NULL DEFAULT 'UNKNOWN',
    ADD COLUMN IF NOT EXISTS field_provenance JSONB NOT NULL DEFAULT '{}'::jsonb,
    ADD COLUMN IF NOT EXISTS manual_locked_fields JSONB NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN IF NOT EXISTS sections_manually_edited BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS extracted_milestones JSONB NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN IF NOT EXISTS content_hash TEXT,
    ADD COLUMN IF NOT EXISTS embedding_provider TEXT,
    ADD COLUMN IF NOT EXISTS embedding_model TEXT,
    ADD COLUMN IF NOT EXISTS embedding_dim INTEGER,
    ADD COLUMN IF NOT EXISTS chunking_config JSONB,
    ADD COLUMN IF NOT EXISTS source_url TEXT,
    ADD COLUMN IF NOT EXISTS source_manifest_key TEXT,
    ADD COLUMN IF NOT EXISTS deletion_state JSONB,
    ADD COLUMN IF NOT EXISTS scope_review_required BOOLEAN NOT NULL DEFAULT FALSE;

-- Add CHECK constraints idempotently
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'documents_workflow_status_check'
    ) THEN
        ALTER TABLE documents.documents
            ADD CONSTRAINT documents_workflow_status_check
            CHECK (workflow_status IN ('DRAFT', 'PENDING_REVIEW', 'PUBLISHED', 'SUPERSEDED', 'REVOKED'));
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'documents_review_status_check'
    ) THEN
        ALTER TABLE documents.documents
            ADD CONSTRAINT documents_review_status_check
            CHECK (review_status IN ('LEGACY_UNVERIFIED', 'NEEDS_REVIEW', 'APPROVED', 'CONFLICT'));
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'documents_validity_mode_check'
    ) THEN
        ALTER TABLE documents.documents
            ADD CONSTRAINT documents_validity_mode_check
            CHECK (validity_mode IN ('UNKNOWN', 'CONFIRMED_NO_EXPIRY', 'START_ONLY', 'BOUNDED', 'CONFLICT'));
    END IF;
END $$;

-- Backfill version_group_id and conservative validity_mode without guessing approval
UPDATE documents.documents
SET version_group_id = id
WHERE version_group_id IS NULL;

UPDATE documents.documents
SET validity_mode = CASE
    WHEN effective_from IS NOT NULL AND effective_to IS NOT NULL AND effective_from > effective_to THEN 'CONFLICT'
    WHEN effective_from IS NOT NULL AND effective_to IS NOT NULL THEN 'BOUNDED'
    WHEN effective_to IS NOT NULL THEN 'BOUNDED'
    WHEN effective_from IS NOT NULL THEN 'START_ONLY'
    ELSE 'UNKNOWN'
END
WHERE validity_mode = 'UNKNOWN'
  AND (effective_from IS NOT NULL OR effective_to IS NOT NULL);

CREATE INDEX IF NOT EXISTS idx_documents_workflow_status ON documents.documents(workflow_status);
CREATE INDEX IF NOT EXISTS idx_documents_review_status ON documents.documents(review_status);
CREATE INDEX IF NOT EXISTS idx_documents_version_group ON documents.documents(version_group_id);
CREATE INDEX IF NOT EXISTS idx_documents_content_hash ON documents.documents(content_hash);

-- Section provenance columns
ALTER TABLE documents.document_sections
    ADD COLUMN IF NOT EXISTS stable_section_id TEXT,
    ADD COLUMN IF NOT EXISTS source_kind TEXT NOT NULL DEFAULT 'EXTRACTED_TEXT',
    ADD COLUMN IF NOT EXISTS version_number INTEGER NOT NULL DEFAULT 1,
    ADD COLUMN IF NOT EXISTS page_number INTEGER,
    ADD COLUMN IF NOT EXISTS sheet_name TEXT,
    ADD COLUMN IF NOT EXISTS row_start INTEGER,
    ADD COLUMN IF NOT EXISTS row_end INTEGER,
    ADD COLUMN IF NOT EXISTS content_hash TEXT,
    ADD COLUMN IF NOT EXISTS manually_edited BOOLEAN NOT NULL DEFAULT FALSE;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'document_sections_source_kind_check'
    ) THEN
        ALTER TABLE documents.document_sections
            ADD CONSTRAINT document_sections_source_kind_check
            CHECK (source_kind IN ('EXTRACTED_TEXT', 'OCR_TEXT', 'HUMAN_APPROVED', 'TABLE_ROW', 'METADATA', 'AI_SUMMARY'));
    END IF;
END $$;

UPDATE documents.document_sections
SET stable_section_id = id::text
WHERE stable_section_id IS NULL;

CREATE INDEX IF NOT EXISTS idx_document_sections_stable_id ON documents.document_sections(stable_section_id);
CREATE INDEX IF NOT EXISTS idx_document_sections_source_kind ON documents.document_sections(source_kind);

-- Revision snapshots for audit, comparison, and rollback
CREATE TABLE IF NOT EXISTS documents.document_revisions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id UUID NOT NULL REFERENCES documents.documents(id) ON DELETE CASCADE,
    version_number INTEGER NOT NULL,
    action TEXT NOT NULL,
    actor_id UUID,
    actor_name TEXT,
    snapshot JSONB NOT NULL DEFAULT '{}'::jsonb,
    note TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_document_revisions_doc_ver
    ON documents.document_revisions(document_id, version_number DESC, created_at DESC);

-- Resumable upgrade run checkpoints (written ONLY during explicit upgrade --apply)
CREATE TABLE IF NOT EXISTS documents.upgrade_checkpoints (
    run_id TEXT NOT NULL,
    document_id TEXT NOT NULL,
    action TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('PENDING', 'RUNNING', 'SUCCEEDED', 'FAILED', 'SKIPPED', 'ROLLED_BACK')),
    attempts INTEGER NOT NULL DEFAULT 0,
    prev_version INTEGER,
    new_version INTEGER,
    prev_index_version INTEGER,
    new_index_version INTEGER,
    previous_state JSONB NOT NULL DEFAULT '{}'::jsonb,
    error_message TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (run_id, document_id)
);

CREATE INDEX IF NOT EXISTS idx_upgrade_checkpoints_run_status
    ON documents.upgrade_checkpoints(run_id, status);
