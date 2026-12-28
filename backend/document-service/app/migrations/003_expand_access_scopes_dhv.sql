-- Mở rộng các phạm vi truy cập tài liệu theo đơn vị Trường Đại học Vinh

ALTER TABLE documents.documents
    DROP CONSTRAINT IF EXISTS documents_access_scope_check;

UPDATE documents.documents
SET access_scope = 'PHONG_DAO_TAO'
WHERE access_scope = 'CSKH';

ALTER TABLE documents.documents
    ADD CONSTRAINT documents_access_scope_check
    CHECK (
        access_scope IN (
            'ALL',
            'PHONG_DAO_TAO',
            'PHONG_CT_HSSV',
            'PHONG_KH_TC',
            'KHOA_VIEN',
            'ADMIN_ONLY'
        )
    );
