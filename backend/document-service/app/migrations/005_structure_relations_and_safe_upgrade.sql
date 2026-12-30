-- Additive migration 005: logical structure nodes, multi-document relations,
-- referenced documents metadata, display headings, and enhanced upgrade checkpoints.
-- Safe and idempotent: does NOT modify migrations 001..004 or existing document rows.

ALTER TABLE documents.documents
    ADD COLUMN IF NOT EXISTS referenced_documents JSONB NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN IF NOT EXISTS pending_index_version INTEGER;

ALTER TABLE documents.document_sections
    ADD COLUMN IF NOT EXISTS display_heading TEXT,
    ADD COLUMN IF NOT EXISTS page_end INTEGER,
    ADD COLUMN IF NOT EXISTS char_start INTEGER,
    ADD COLUMN IF NOT EXISTS char_end INTEGER;

-- Logical clause tree (Phần -> Chương -> Mục -> Điều -> Khoản -> Điểm, Phụ lục, Bảng...)
CREATE TABLE IF NOT EXISTS documents.document_structure_nodes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id UUID NOT NULL REFERENCES documents.documents(id) ON DELETE CASCADE,
    version_number INTEGER NOT NULL DEFAULT 1,
    stable_node_id TEXT NOT NULL,
    parent_stable_node_id TEXT,
    node_type TEXT NOT NULL,
    ordinal_label TEXT,
    clause_path TEXT NOT NULL,
    norm_clause_key TEXT NOT NULL,
    raw_heading TEXT,
    display_label TEXT NOT NULL,
    stable_section_id TEXT,
    char_start INTEGER,
    char_end INTEGER,
    page_start INTEGER,
    page_end INTEGER,
    node_order INTEGER NOT NULL DEFAULT 1,
    source_method TEXT NOT NULL DEFAULT 'rule',
    confidence NUMERIC(4,3) NOT NULL DEFAULT 1.000,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'document_structure_nodes_type_check'
    ) THEN
        ALTER TABLE documents.document_structure_nodes
            ADD CONSTRAINT document_structure_nodes_type_check
            CHECK (node_type IN (
                'PART', 'CHAPTER', 'SECTION', 'ARTICLE', 'CLAUSE', 'POINT',
                'APPENDIX', 'ATTACHED_REGULATION', 'TABLE', 'UNNUMBERED'
            ));
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_structure_nodes_doc_ver_order
    ON documents.document_structure_nodes(document_id, version_number, node_order);
CREATE INDEX IF NOT EXISTS idx_structure_nodes_doc_clause_key
    ON documents.document_structure_nodes(document_id, norm_clause_key);
CREATE INDEX IF NOT EXISTS idx_structure_nodes_section_id
    ON documents.document_structure_nodes(stable_section_id);

-- Many-to-many document/clause relations with evidence, resolution, and approval separation
CREATE TABLE IF NOT EXISTS documents.document_relations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_document_id UUID NOT NULL REFERENCES documents.documents(id) ON DELETE CASCADE,
    source_version_number INTEGER NOT NULL DEFAULT 1,
    source_stable_section_id TEXT,
    source_page INTEGER,
    source_char_start INTEGER,
    source_char_end INTEGER,
    evidence_excerpt TEXT NOT NULL,
    evidence_hash TEXT NOT NULL,

    target_document_id UUID REFERENCES documents.documents(id) ON DELETE SET NULL,
    target_stable_node_id TEXT,
    target_raw_code TEXT,
    target_norm_code TEXT,
    target_issued_date DATE,
    target_issuing_body TEXT,
    target_clause_path TEXT,
    target_norm_clause_key TEXT,
    target_scope TEXT NOT NULL DEFAULT 'DOCUMENT',
    candidate_target_ids JSONB NOT NULL DEFAULT '[]'::jsonb,

    relation_type TEXT NOT NULL,
    replacement_text TEXT,
    replaced_phrase TEXT,
    replacement_section_id TEXT,
    condition_note TEXT,
    audience_scope TEXT,
    effective_from DATE,
    effective_to DATE,

    resolution_status TEXT NOT NULL DEFAULT 'UNRESOLVED',
    approval_status TEXT NOT NULL DEFAULT 'PROPOSED',
    confidence NUMERIC(4,3) NOT NULL DEFAULT 0.800,
    extraction_method TEXT NOT NULL DEFAULT 'rule',
    rule_version TEXT NOT NULL DEFAULT 'v1',
    approved_by UUID,
    approved_at TIMESTAMPTZ,
    change_reason TEXT,
    run_id TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'document_relations_target_scope_check'
    ) THEN
        ALTER TABLE documents.document_relations
            ADD CONSTRAINT document_relations_target_scope_check
            CHECK (target_scope IN ('DOCUMENT', 'CLAUSE', 'PHRASE', 'APPENDIX'));
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'document_relations_type_check'
    ) THEN
        ALTER TABLE documents.document_relations
            ADD CONSTRAINT document_relations_type_check
            CHECK (relation_type IN (
                'CITES', 'BASIS', 'AMENDS', 'SUPPLEMENTS', 'REPEALS', 'SUPERSEDES',
                'REPLACES_PHRASE', 'CORRIGENDUM', 'EXTENDS', 'SUSPENDS', 'RESTORES',
                'ATTACHED_REGULATION', 'HAS_APPENDIX', 'CANDIDATE_SIMILAR'
            ));
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'document_relations_resolution_check'
    ) THEN
        ALTER TABLE documents.document_relations
            ADD CONSTRAINT document_relations_resolution_check
            CHECK (resolution_status IN ('RESOLVED', 'UNRESOLVED', 'AMBIGUOUS', 'STALE_EVIDENCE'));
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'document_relations_approval_check'
    ) THEN
        ALTER TABLE documents.document_relations
            ADD CONSTRAINT document_relations_approval_check
            CHECK (approval_status IN ('PROPOSED', 'APPROVED', 'REJECTED', 'NEEDS_RECHECK'));
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'document_relations_no_bad_self_ref'
    ) THEN
        ALTER TABLE documents.document_relations
            ADD CONSTRAINT document_relations_no_bad_self_ref
            CHECK (
                target_document_id IS NULL
                OR target_document_id <> source_document_id
                OR relation_type IN ('ATTACHED_REGULATION', 'HAS_APPENDIX')
            );
    END IF;
END $$;

CREATE UNIQUE INDEX IF NOT EXISTS uq_document_relations_dedup
    ON documents.document_relations (
        source_document_id,
        source_version_number,
        evidence_hash,
        relation_type,
        COALESCE(target_norm_code, ''),
        COALESCE(target_norm_clause_key, '')
    );

CREATE INDEX IF NOT EXISTS idx_document_relations_source_approval
    ON documents.document_relations(source_document_id, approval_status);
CREATE INDEX IF NOT EXISTS idx_document_relations_target_approval
    ON documents.document_relations(target_document_id, approval_status);
CREATE INDEX IF NOT EXISTS idx_document_relations_target_code_res
    ON documents.document_relations(target_norm_code, resolution_status);

-- Enhanced audit/resumability metadata on upgrade_checkpoints
ALTER TABLE documents.upgrade_checkpoints
    ADD COLUMN IF NOT EXISTS plan_checksum TEXT,
    ADD COLUMN IF NOT EXISTS manifest_checksum TEXT,
    ADD COLUMN IF NOT EXISTS input_hash TEXT,
    ADD COLUMN IF NOT EXISTS task_type TEXT,
    ADD COLUMN IF NOT EXISTS actor TEXT,
    ADD COLUMN IF NOT EXISTS reason TEXT,
    ADD COLUMN IF NOT EXISTS evidence JSONB NOT NULL DEFAULT '{}'::jsonb,
    ADD COLUMN IF NOT EXISTS after_state JSONB NOT NULL DEFAULT '{}'::jsonb;
