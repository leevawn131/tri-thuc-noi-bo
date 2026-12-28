# Identity Service

Dịch vụ xác thực người dùng, cấp phát JWT, quản lý tài khoản, vai trò (`ADMIN`, `KNOWLEDGE_MANAGER`, `EMPLOYEE`), phòng ban và cấu hình hệ thống cho **KnowDesk AI**.

## Chạy độc lập (local)

```bash
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8001
```

## Tài khoản demo được seed tự động

| Email | Mật khẩu | Vai trò | Phòng ban |
|---|---|---|---|
| `minh.anh@knowdesk.vn` | `Admin@123` | `ADMIN` | CSKH |
| `lan.phuong@knowdesk.vn` | `Manager@123` | `KNOWLEDGE_MANAGER` | CSKH |
| `hoang.nam@knowdesk.vn` | `Employee@123` | `EMPLOYEE` | CSKH |
| `thu.ha@knowdesk.vn` | `Employee@123` | `EMPLOYEE` | Bán hàng |
| `quoc.bao@knowdesk.vn` | `Employee@123` | `EMPLOYEE` (INACTIVE) | Vận hành |
