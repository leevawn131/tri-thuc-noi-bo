CREATE SCHEMA IF NOT EXISTS documents;

CREATE TABLE IF NOT EXISTS documents.schema_migrations (
    filename TEXT PRIMARY KEY,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS documents.documents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    title TEXT NOT NULL,
    original_filename TEXT NOT NULL,
    category TEXT NOT NULL,
    access_scope TEXT NOT NULL DEFAULT 'ALL' CHECK (access_scope IN ('ALL', 'CSKH', 'ADMIN_ONLY')),
    status TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'PROCESSING', 'INDEXED', 'FAILED')),
    source TEXT NOT NULL DEFAULT 'Tải lên trực tiếp',
    mime_type TEXT NOT NULL DEFAULT 'application/octet-stream',
    file_size_bytes BIGINT NOT NULL DEFAULT 0,
    minio_bucket TEXT NOT NULL,
    minio_object_key TEXT NOT NULL,
    needs_ocr BOOLEAN NOT NULL DEFAULT FALSE,
    ocr_used BOOLEAN NOT NULL DEFAULT FALSE,
    citation_count INTEGER NOT NULL DEFAULT 0,
    error_message TEXT,
    uploaded_by UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_documents_status ON documents.documents(status);
CREATE INDEX IF NOT EXISTS idx_documents_category ON documents.documents(category);
CREATE INDEX IF NOT EXISTS idx_documents_access_scope ON documents.documents(access_scope);

CREATE TABLE IF NOT EXISTS documents.document_sections (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id UUID NOT NULL REFERENCES documents.documents(id) ON DELETE CASCADE,
    section_order INTEGER NOT NULL,
    location TEXT NOT NULL,
    heading TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_document_sections_doc_id ON documents.document_sections(document_id, section_order);

CREATE TABLE IF NOT EXISTS documents.processing_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id UUID NOT NULL REFERENCES documents.documents(id) ON DELETE CASCADE,
    stage TEXT NOT NULL,
    status TEXT NOT NULL,
    message TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_processing_logs_doc_id ON documents.processing_logs(document_id, created_at DESC);
