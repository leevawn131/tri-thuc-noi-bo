-- Additive migration: stable department codes, token_version for instant RBAC revocation,
-- and configurable organization branding profiles.

ALTER TABLE identity.departments
    ADD COLUMN IF NOT EXISTS code TEXT,
    ADD COLUMN IF NOT EXISTS default_scope_code TEXT NOT NULL DEFAULT 'ALL';

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'departments_code_unique'
    ) THEN
        ALTER TABLE identity.departments
            ADD CONSTRAINT departments_code_unique UNIQUE (code);
    END IF;
END $$;

-- Assign stable codes to existing departments without deleting or renaming rows
UPDATE identity.departments
SET
    code = CASE
        WHEN name = 'Ban Giám hiệu' THEN 'BAN_GIAM_HIEU'
        WHEN name = 'Phòng Đào tạo' THEN 'PHONG_DAO_TAO'
        WHEN name = 'Phòng CT HSSV' THEN 'PHONG_CT_HSSV'
        WHEN name = 'Phòng KH-TC' THEN 'PHONG_KH_TC'
        WHEN name = 'Khoa / Viện' THEN 'KHOA_VIEN'
        WHEN name = 'Phòng HC-TH' THEN 'PHONG_HC_TH'
        WHEN name = 'CSKH' THEN 'LEGACY_CSKH'
        ELSE COALESCE(code, UPPER(REGEXP_REPLACE(name, '[^a-zA-Z0-9]+', '_', 'g')))
    END,
    default_scope_code = CASE
        WHEN name = 'Ban Giám hiệu' THEN 'ADMIN_ONLY'
        WHEN name = 'Phòng Đào tạo' THEN 'PHONG_DAO_TAO'
        WHEN name = 'Phòng CT HSSV' THEN 'PHONG_CT_HSSV'
        WHEN name = 'Phòng KH-TC' THEN 'PHONG_KH_TC'
        WHEN name = 'Khoa / Viện' THEN 'KHOA_VIEN'
        WHEN name = 'Phòng HC-TH' THEN 'ALL'
        ELSE default_scope_code
    END
WHERE code IS NULL;

INSERT INTO identity.departments (name, code, default_scope_code) VALUES
    ('Ban Giám hiệu', 'BAN_GIAM_HIEU', 'ADMIN_ONLY'),
    ('Phòng Đào tạo', 'PHONG_DAO_TAO', 'PHONG_DAO_TAO'),
    ('Phòng CT HSSV', 'PHONG_CT_HSSV', 'PHONG_CT_HSSV'),
    ('Phòng KH-TC', 'PHONG_KH_TC', 'PHONG_KH_TC'),
    ('Khoa / Viện', 'KHOA_VIEN', 'KHOA_VIEN'),
    ('Phòng HC-TH', 'PHONG_HC_TH', 'ALL')
ON CONFLICT (name) DO NOTHING;

-- Token version for immediate session invalidation on lock, role change, or department transfer
ALTER TABLE identity.users
    ADD COLUMN IF NOT EXISTS token_version INTEGER NOT NULL DEFAULT 1;

-- Configurable organization branding profile in system_settings
ALTER TABLE identity.system_settings
    ADD COLUMN IF NOT EXISTS org_profile TEXT NOT NULL DEFAULT 'vinhuni',
    ADD COLUMN IF NOT EXISTS org_name TEXT NOT NULL DEFAULT 'Trường Đại học Vinh',
    ADD COLUMN IF NOT EXISTS org_short_name TEXT NOT NULL DEFAULT 'ĐH Vinh',
    ADD COLUMN IF NOT EXISTS assistant_display_name TEXT NOT NULL DEFAULT 'KnowDesk AI',
    ADD COLUMN IF NOT EXISTS org_domain_config JSONB NOT NULL DEFAULT '{}'::jsonb;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'system_settings_org_profile_check'
    ) THEN
        ALTER TABLE identity.system_settings
            ADD CONSTRAINT system_settings_org_profile_check
            CHECK (org_profile IN ('vinhuni', 'enterprise'));
    END IF;
END $$;
