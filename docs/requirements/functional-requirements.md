# Đặc tả Yêu cầu Chức năng — KnowDesk AI

## 1. Mục tiêu hệ thống

**KnowDesk AI** là hệ thống quản lý và hỏi đáp tri thức nội bộ doanh nghiệp ứng dụng **Retrieval-Augmented Generation (RAG)** và kiến trúc **Microservices**, hỗ trợ tra cứu quy trình, chính sách bằng ngôn ngữ tự nhiên tiếng Việt kèm trích dẫn nguồn xác thực và kiểm soát quyền truy cập tài liệu theo vai trò/phòng ban.

## 2. Phân quyền người dùng (RBAC)

| Vai trò (`role_code`) | Nhãn hiển thị | Quyền hạn chính |
|---|---|---|
| `ADMIN` | Quản trị viên | Toàn quyền quản lý tài khoản, vai trò/phòng ban, tải lên/sửa/xóa mọi tài liệu (bao gồm `ADMIN_ONLY`), cấu hình AI và hỏi đáp AI. |
| `KNOWLEDGE_MANAGER` | Quản lý tri thức | Tải lên, phân loại, chỉnh sửa, tái xử lý và xóa tài liệu phạm vi `ALL` / `CSKH`; cấu hình hành vi AI; hỏi đáp AI. |
| `EMPLOYEE` | Nhân viên | Đăng nhập, đặt câu hỏi AI trên các tài liệu thuộc phạm vi được phép (`ALL`, hoặc `CSKH` nếu thuộc phòng `CSKH`), xem trích dẫn, đánh giá câu trả lời và quản lý lịch sử hội thoại cá nhân. |

## 3. Các nhóm yêu cầu chức năng

### FR-01: Xác thực & Quản lý người dùng (`identity-service`)
- Đăng nhập bằng email & mật khẩu (`bcrypt`), cấp phát JWT (`HS256`).
- Chặn tài khoản đang tạm khóa (`INACTIVE`, HTTP `403`).
- Xem thông tin tài khoản hiện tại (`/api/auth/me`).
- Quản trị viên thêm mới, cập nhật vai trò/phòng ban/chức danh, khóa và mở khóa tài khoản.
- Quản trị cấu hình hành vi AI (`strictness`, `tone`, `alwaysShowCitations`) và phân quyền upload (`leaders` hoặc `all`).

### FR-02: Quản lý & Lưu trữ tài liệu (`document-service`)
- Tải lên tệp `.pdf`, `.docx`, `.txt`, `.xlsx`, `.png`, `.jpg`, `.jpeg` với dung lượng tối đa **50 MB/tệp** và tối đa **100 tệp/lần**.
- Lưu trữ tệp gốc trên **MinIO** (`knowdesk-documents`), lưu metadata, mục nội dung (`document_sections`) và nhật ký xử lý (`processing_logs`) trong **PostgreSQL** (`documents.*`).
- Tìm kiếm theo tên/danh mục, lọc theo danh mục & trạng thái (`PENDING`, `PROCESSING`, `INDEXED`, `FAILED`).
- Gắn phạm vi truy cập tài liệu (`ALL`, `CSKH`, `ADMIN_ONLY`).
- Chỉnh sửa trực tiếp nội dung các mục hoặc yêu cầu tái xử lý (`POST /api/documents/{id}/reprocess`) để cập nhật lại vector trong Qdrant.
- Xóa tài liệu đồng thời xóa vector trong Qdrant, tệp gốc trên MinIO và metadata trong PostgreSQL.

### FR-03: Xử lý tài liệu bất đồng bộ & OCR có điều kiện (`processing-service`, `ocr-service`)
- Giao tiếp bất đồng bộ qua hàng đợi **RabbitMQ** (`document.processing`, kèm dead-letter queue `document.processing.dlq`).
- Tự động tách văn bản từ PDF có text layer, DOCX, TXT, XLSX.
- Chỉ gọi `ocr-service` (Tesseract `vie+eng`) khi tài liệu là hình ảnh, người dùng bật tùy chọn OCR, hoặc PDF scan có lượng text trung bình `< 30` ký tự/trang.
- Làm sạch văn bản tiếng Việt, chia đoạn (chunking) kèm giữ tiêu đề mục và vị trí trang/mục, tạo vector qua `embedding-service` và lưu vào **Qdrant** qua `retrieval-service`.

### FR-04: Hỏi đáp AI theo RAG có kiểm soát quyền (`embedding-service`, `retrieval-service`, `ai-qa-service`)
- Vector hóa câu hỏi và tìm kiếm ngữ nghĩa trong Qdrant kèm bộ lọc `access_scope` dựa trên JWT đã xác thực của người dùng.
- Tuyệt đối không truy xuất tài liệu vượt quyền (ví dụ: `EMPLOYEE` không truy xuất được `ADMIN_ONLY`).
- Tổng hợp câu trả lời tiếng Việt qua **Ollama (`qwen2.5:3b`)** chỉ dựa trên ngữ cảnh được cung cấp.
- Từ chối suy đoán khi không tìm thấy căn cứ phù hợp (`grounded: false`, không trả citations giả).
- Trả về danh sách nguồn trích dẫn (`docId`, `docTitle`, `location`, `preview`, `excerpt`) khi có dữ liệu căn cứ.

### FR-05: Quản lý hội thoại & Đánh giá (`conversation-service`)
- Tạo mới, liệt kê, tiếp tục và xóa hội thoại theo từng người dùng (`user_id`).
- Cô lập dữ liệu chặt chẽ: người dùng không thể xem hoặc xóa hội thoại của người dùng khác (`HTTP 403`).
- Lưu tin nhắn, nguồn trích dẫn và đánh giá phản hồi (`up` / `down`).
