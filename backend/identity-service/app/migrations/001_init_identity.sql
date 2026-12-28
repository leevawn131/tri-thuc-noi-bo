CREATE SCHEMA IF NOT EXISTS identity;

CREATE TABLE IF NOT EXISTS identity.schema_migrations (
    filename TEXT PRIMARY KEY,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS identity.departments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS identity.roles (
    code TEXT PRIMARY KEY,
    label TEXT NOT NULL,
    description TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS identity.permissions (
    code TEXT PRIMARY KEY,
    description TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS identity.role_permissions (
    role_code TEXT NOT NULL REFERENCES identity.roles(code) ON DELETE CASCADE,
    permission_code TEXT NOT NULL REFERENCES identity.permissions(code) ON DELETE CASCADE,
    PRIMARY KEY (role_code, permission_code)
);

CREATE TABLE IF NOT EXISTS identity.users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    full_name TEXT NOT NULL,
    initials TEXT NOT NULL,
    title TEXT NOT NULL,
    role_code TEXT NOT NULL REFERENCES identity.roles(code),
    department_id UUID NOT NULL REFERENCES identity.departments(id),
    status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'INACTIVE')),
    last_active_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_identity_users_role ON identity.users(role_code);
CREATE INDEX IF NOT EXISTS idx_identity_users_status ON identity.users(status);

CREATE TABLE IF NOT EXISTS identity.system_settings (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    strictness TEXT NOT NULL DEFAULT 'strict' CHECK (strictness IN ('strict', 'flexible')),
    tone TEXT NOT NULL DEFAULT 'friendly' CHECK (tone IN ('friendly', 'concise', 'formal')),
    always_show_citations BOOLEAN NOT NULL DEFAULT TRUE,
    upload_permission TEXT NOT NULL DEFAULT 'leaders' CHECK (upload_permission IN ('leaders', 'all')),
    remind_stale_documents BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

INSERT INTO identity.departments (name) VALUES
    ('CSKH'),
    ('Bán hàng'),
    ('Vận hành'),
    ('Nhân sự')
ON CONFLICT (name) DO NOTHING;

INSERT INTO identity.roles (code, label, description) VALUES
    ('ADMIN', 'Quản trị viên', 'Toàn quyền quản trị hệ thống, người dùng, tài liệu và cấu hình'),
    ('KNOWLEDGE_MANAGER', 'Quản lý tri thức', 'Quản lý kho tài liệu, chỉnh sửa nội dung và cấu hình AI'),
    ('EMPLOYEE', 'Nhân viên', 'Tra cứu hỏi đáp AI theo phạm vi phòng ban và quản lý hội thoại cá nhân')
ON CONFLICT (code) DO UPDATE SET
    label = EXCLUDED.label,
    description = EXCLUDED.description;

INSERT INTO identity.permissions (code, description) VALUES
    ('chat:ask', 'Đặt câu hỏi hỏi đáp AI và quản lý hội thoại cá nhân'),
    ('documents:read', 'Xem danh sách và chi tiết tài liệu được phân quyền'),
    ('documents:write', 'Tải lên và cập nhật tài liệu'),
    ('documents:delete', 'Xóa tài liệu khỏi hệ thống'),
    ('users:manage', 'Quản lý tài khoản và phân quyền người dùng'),
    ('settings:manage', 'Cập nhật cấu hình hệ thống và hành vi AI')
ON CONFLICT (code) DO NOTHING;

INSERT INTO identity.role_permissions (role_code, permission_code) VALUES
    ('ADMIN', 'chat:ask'),
    ('ADMIN', 'documents:read'),
    ('ADMIN', 'documents:write'),
    ('ADMIN', 'documents:delete'),
    ('ADMIN', 'users:manage'),
    ('ADMIN', 'settings:manage'),
    ('KNOWLEDGE_MANAGER', 'chat:ask'),
    ('KNOWLEDGE_MANAGER', 'documents:read'),
    ('KNOWLEDGE_MANAGER', 'documents:write'),
    ('KNOWLEDGE_MANAGER', 'documents:delete'),
    ('KNOWLEDGE_MANAGER', 'settings:manage'),
    ('EMPLOYEE', 'chat:ask'),
    ('EMPLOYEE', 'documents:read')
ON CONFLICT DO NOTHING;

INSERT INTO identity.system_settings (id, strictness, tone, always_show_citations, upload_permission, remind_stale_documents)
VALUES (1, 'strict', 'friendly', TRUE, 'leaders', TRUE)
ON CONFLICT (id) DO NOTHING;
