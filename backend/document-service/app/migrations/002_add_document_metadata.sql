ALTER TABLE documents.documents
    ADD COLUMN IF NOT EXISTS document_code TEXT,
    ADD COLUMN IF NOT EXISTS document_type TEXT NOT NULL DEFAULT 'Chưa phân loại',
    ADD COLUMN IF NOT EXISTS summary TEXT,
    ADD COLUMN IF NOT EXISTS issuing_body TEXT,
    ADD COLUMN IF NOT EXISTS issued_date DATE,
    ADD COLUMN IF NOT EXISTS effective_from DATE,
    ADD COLUMN IF NOT EXISTS effective_to DATE,
    ADD COLUMN IF NOT EXISTS validity_note TEXT,
    ADD COLUMN IF NOT EXISTS signer TEXT,
    ADD COLUMN IF NOT EXISTS recipients TEXT;

CREATE INDEX IF NOT EXISTS idx_documents_document_type ON documents.documents(document_type);
CREATE INDEX IF NOT EXISTS idx_documents_document_code ON documents.documents(document_code);
CREATE INDEX IF NOT EXISTS idx_documents_effective_to ON documents.documents(effective_to);

UPDATE documents.documents
SET
    document_type = CASE
        WHEN COALESCE(title, '') ~* '(quy[_ ]tr[iì]nh)' OR COALESCE(category, '') ~* '(quy[_ ]tr[iì]nh)' THEN 'Quy trình'
        WHEN COALESCE(title, '') ~* '(k[eế][_ ]ho[aạ]ch)' OR COALESCE(category, '') ~* '(k[eế][_ ]ho[aạ]ch)' THEN 'Kế hoạch'
        WHEN COALESCE(title, '') ~* '(th[oô]ng[_ ]b[aá]o)' OR COALESCE(category, '') ~* '(th[oô]ng[_ ]b[aá]o)' THEN 'Thông báo'
        WHEN COALESCE(title, '') ~* '(quy[eế]t[_ ]đ[iị]nh|quy[eế]t[_ ]d[iị]nh)' OR COALESCE(category, '') ~* '(quy[eế]t[_ ]đ[iị]nh)' THEN 'Quyết định'
        WHEN COALESCE(title, '') ~* '(k[iị]ch[_ ]b[aả]n|h[uư][oớ]ng[_ ]d[aẫ]n)' OR COALESCE(category, '') ~* '(k[iị]ch[_ ]b[aả]n|h[uư][oớ]ng[_ ]d[aẫ]n)' THEN 'Hướng dẫn'
        WHEN COALESCE(title, '') ~* '(ch[ií]nh[_ ]s[aá]ch|quy[_ ]ch[eế]|quy[_ ]đ[iị]nh)' OR COALESCE(category, '') ~* '(đ[oổ]i tr[aả]|b[aả]o h[aà]nh|n[oộ]i b[oộ])' THEN 'Quy định'
        ELSE 'Khác'
    END,
    category = CASE
        WHEN COALESCE(title, '') ~* '(quy[_ ]tr[iì]nh)' OR COALESCE(category, '') ~* '(quy[_ ]tr[iì]nh)' THEN 'Quy trình'
        WHEN COALESCE(title, '') ~* '(k[eế][_ ]ho[aạ]ch)' OR COALESCE(category, '') ~* '(k[eế][_ ]ho[aạ]ch)' THEN 'Kế hoạch'
        WHEN COALESCE(title, '') ~* '(th[oô]ng[_ ]b[aá]o)' OR COALESCE(category, '') ~* '(th[oô]ng[_ ]b[aá]o)' THEN 'Thông báo'
        WHEN COALESCE(title, '') ~* '(quy[eế]t[_ ]đ[iị]nh|quy[eế]t[_ ]d[iị]nh)' OR COALESCE(category, '') ~* '(quy[eế]t[_ ]đ[iị]nh)' THEN 'Quyết định'
        WHEN COALESCE(title, '') ~* '(k[iị]ch[_ ]b[aả]n|h[uư][oớ]ng[_ ]d[aẫ]n)' OR COALESCE(category, '') ~* '(k[iị]ch[_ ]b[aả]n|h[uư][oớ]ng[_ ]d[aẫ]n)' THEN 'Hướng dẫn'
        WHEN COALESCE(title, '') ~* '(ch[ií]nh[_ ]s[aá]ch|quy[_ ]ch[eế]|quy[_ ]đ[iị]nh)' OR COALESCE(category, '') ~* '(đ[oổ]i tr[aả]|b[aả]o h[aà]nh|n[oộ]i b[oộ])' THEN 'Quy định'
        ELSE 'Khác'
    END
WHERE document_type = 'Chưa phân loại';
