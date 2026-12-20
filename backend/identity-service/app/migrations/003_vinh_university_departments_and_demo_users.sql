-- Chuyển đổi phòng ban, nhãn vai trò và thông tin chức danh demo sang Trường Đại học Vinh

INSERT INTO identity.departments (name) VALUES
    ('Ban Giám hiệu'),
    ('Phòng Đào tạo'),
    ('Phòng CT HSSV'),
    ('Phòng KH-TC'),
    ('Khoa / Viện'),
    ('Phòng HC-TH')
ON CONFLICT (name) DO NOTHING;

UPDATE identity.roles
SET
    label = 'Cán bộ / Giảng viên',
    description = 'Tra cứu hỏi đáp AI theo phạm vi đơn vị Trường Đại học Vinh và quản lý hội thoại cá nhân'
WHERE code = 'EMPLOYEE';

UPDATE identity.users AS u
SET
    title = v.title,
    department_id = d.id,
    updated_at = NOW()
FROM (
    VALUES
        ('minh.anh@knowdesk.vn', 'Quản trị hệ thống ĐH Vinh', 'Ban Giám hiệu'),
        ('lan.phuong@knowdesk.vn', 'Chuyên viên quản lý tri thức', 'Phòng Đào tạo'),
        ('hoang.nam@knowdesk.vn', 'Chuyên viên đào tạo', 'Phòng Đào tạo'),
        ('thu.ha@knowdesk.vn', 'Chuyên viên công tác HSSV', 'Phòng CT HSSV'),
        ('quoc.bao@knowdesk.vn', 'Chuyên viên tài chính', 'Phòng KH-TC')
) AS v(email, title, dept_name)
JOIN identity.departments AS d ON d.name = v.dept_name
WHERE LOWER(u.email) = v.email;
