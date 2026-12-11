# Đặc tả API — KnowDesk AI

Tất cả request từ Frontend đi qua **API Gateway** tại `http://localhost:8000/api`. Các endpoint có bảo vệ yêu cầu header `Authorization: Bearer <jwt_token>`.

## 1. Identity Service (qua API Gateway `/api/auth`, `/api/users`, `/api/settings`)

| Method | Endpoint | Quyền | Mô tả |
|---|---|---|---|
| `POST` | `/api/auth/login` | Public | Đăng nhập bằng `email`, `password`. Trả về `accessToken`, `tokenType`, `user`. Trả `401` nếu sai mật khẩu, `403` nếu tài khoản `INACTIVE`. |
| `POST` | `/api/auth/logout` | Public | Đăng xuất phiên client. |
| `GET` | `/api/auth/me` | Authenticated | Lấy thông tin người dùng hiện tại từ JWT. |
| `GET` | `/api/users` | `ADMIN` | Lấy danh sách tài khoản trong hệ thống. |
| `POST` | `/api/users` | `ADMIN` | Tạo tài khoản mới (`fullName`, `email`, `title`, `role`, `department`, `password?`). |
| `PUT` | `/api/users/{user_id}` | `ADMIN` | Cập nhật thông tin, vai trò, phòng ban, trạng thái (`ACTIVE`/`INACTIVE`) hoặc mật khẩu. |
| `GET` | `/api/settings` | `ADMIN`, `KNOWLEDGE_MANAGER` | Lấy cấu hình hành vi AI, phân quyền upload và trạng thái nguồn ngoài. |
| `PUT` | `/api/settings` | `ADMIN`, `KNOWLEDGE_MANAGER` | Lưu thay đổi `aiBehavior` (`strictness`, `tone`, `alwaysShowCitations`) và `governance`. |

## 2. Document Service (qua API Gateway `/api/documents`)

| Method | Endpoint | Quyền | Mô tả |
|---|---|---|---|
| `GET` | `/api/documents` | Authenticated | Danh sách tài liệu đã lọc theo `accessScope` của người dùng; hỗ trợ query `search`, `category`, `status`. |
| `GET` | `/api/documents/{doc_id}` | Authenticated + Scope | Chi tiết tài liệu kèm `sections` và `processingLogs`. |
| `POST` | `/api/documents/upload` | `ADMIN`, `KNOWLEDGE_MANAGER` (hoặc `all` nếu cấu hình cho phép) | Upload `multipart/form-data` (`file` ≤25MB, `title`, `category`, `access_scope`, `needs_ocr`). |
| `PUT` | `/api/documents/{doc_id}` | `ADMIN`, `KNOWLEDGE_MANAGER` | Cập nhật metadata / danh sách `sections` và kích hoạt tái lập chỉ mục Qdrant. |
| `POST` | `/api/documents/{doc_id}/reprocess` | `ADMIN`, `KNOWLEDGE_MANAGER` | Đưa tài liệu vào hàng đợi xử lý lại toàn bộ từ file gốc MinIO. |
| `DELETE` | `/api/documents/{doc_id}` | `ADMIN`, `KNOWLEDGE_MANAGER` | Xóa vector Qdrant, file MinIO và metadata PostgreSQL. |

## 3. AI/QA Service & Conversation Service (qua API Gateway `/api/qa`, `/api/conversations`)

| Method | Endpoint | Quyền | Mô tả |
|---|---|---|---|
| `POST` | `/api/qa/ask` | Authenticated | Đặt câu hỏi `{ question, conversation_id? }`. Trả về `{ conversationId, title, userMessage, assistantMessage }`. |
| `GET` | `/api/conversations` | Authenticated | Danh sách hội thoại thuộc về người dùng hiện tại (`messages`, `citations`, `feedback`). |
| `POST` | `/api/conversations` | Authenticated | Tạo cuộc hội thoại trống mới (`{ title }`). |
| `GET` | `/api/conversations/{conversation_id}` | Owner | Xem chi tiết một hội thoại thuộc quyền sở hữu (`403` nếu của người khác). |
| `DELETE` | `/api/conversations/{conversation_id}` | Owner | Xóa hội thoại thuộc quyền sở hữu. |
| `POST` | `/api/conversations/{conversation_id}/messages/{message_id}/feedback` | Owner | Đánh giá câu trả lời (`{ rating: "up" | "down" | null }`). |

## 4. API Gateway Tổng hợp & Sức khỏe

| Method | Endpoint | Quyền | Mô tả |
|---|---|---|---|
| `GET` | `/health` (`GET /api/health`) | Public | Kiểm tra tình trạng tất cả 8 microservices phía sau và kết nối Ollama. |
| `GET` | `/api/metrics` | Authenticated | Tổng hợp thống kê tài liệu, lượt hỏi đáp, tỷ lệ hài lòng và số nhân sự hoạt động. |

## 5. Hợp đồng Event RabbitMQ (`document.processing`)

```json
{
  "document_id": "uuid-cua-tai-lieu",
  "mode": "full"
}
```
- `mode = "full"`: Tải file từ MinIO, trích xuất văn bản (hoặc gọi OCR), chunking, embedding, lập chỉ mục Qdrant.
- `mode = "reindex_sections"`: Đọc `document_sections` đã chỉnh sửa từ Document Service, tạo lại embedding và cập nhật Qdrant.
- Lỗi không khắc phục được sau 3 lần thử sẽ chuyển sang trạng thái `FAILED` trên PostgreSQL và đẩy message sang hàng đợi `document.processing.dlq`.
