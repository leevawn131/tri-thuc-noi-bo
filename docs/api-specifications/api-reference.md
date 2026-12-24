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
| `GET` | `/api/settings` | `ADMIN`, `KNOWLEDGE_MANAGER` | Lấy cấu hình hành vi AI, thông số RAG (`ragConfig`: 12 tham số Retrieval, LLM, Chunking & OCR), phân quyền upload và trạng thái nguồn ngoài. |
| `PUT` | `/api/settings` | `ADMIN`, `KNOWLEDGE_MANAGER` | Lưu thay đổi `aiBehavior` (`strictness`, `tone`, `alwaysShowCitations`), `governance` và `ragConfig` (`topK`, `scoreThreshold`, `relativeScoreRatio`, `maxContextChunks`, `maxCitations`, `temperature`, `topP`, `numCtx`, `maxBullets`, `chunkMaxChars`, `chunkOverlapChars`, `ocrPdfDpi`). |

## 2. Document Service (qua API Gateway `/api/documents`)

| Method | Endpoint | Quyền | Mô tả |
|---|---|---|---|
| `GET` | `/api/documents` | Authenticated | Danh sách văn bản đã lọc theo `accessScope` của người dùng; trả đầy đủ `documentCode`, `documentType`, `summary`, `issuingBody`, `issuedDate`, `effectiveFrom`, `effectiveTo`, `validityNote`, `validityStatus`, `validityLabel`, `signer`, `recipients`; hỗ trợ query `search`, `document_type`, `category`, `validity_status`, `status`. |
| `GET` | `/api/documents/{doc_id}` | Authenticated + Scope | Chi tiết văn bản kèm metadata hành chính, `summary`, `sections` và `processingLogs`. |
| `GET` | `/api/documents/{doc_id}/excerpt` | Authenticated + Scope | Chế độ xem chỉ đọc đúng 1 đoạn trích được cấp quyền (`?section_id=&location=`), không lộ tệp gốc hoặc nhật ký quản trị. |
| `GET` | `/api/documents/{doc_id}/revisions` | `ADMIN`, `KNOWLEDGE_MANAGER` | Lịch sử bản chụp phiên bản & thao tác phê duyệt/sửa đổi. |
| `POST` | `/api/documents/{doc_id}/workflow` | `ADMIN`, `KNOWLEDGE_MANAGER` | Chuyển trạng thái nghiệp vụ (`submit_review`, `approve_publish`, `revoke`, `supersede`, `restore_draft`). `approve_publish` xác minh có vector Qdrant; `revoke` chặn ngay khỏi kết quả tra cứu. |
| `POST` | `/api/documents/upload` | `ADMIN`, `KNOWLEDGE_MANAGER` (hoặc `all` nếu cấu hình cho phép) | Upload `multipart/form-data` (`file` ≤50MB, `title`, `access_scope` thuộc `ALL` / `PHONG_DAO_TAO` / `PHONG_CT_HSSV` / `PHONG_KH_TC` / `KHOA_VIEN` / `ADMIN_ONLY`, `needs_ocr?` mặc định `false`, cùng các trường metadata tùy chọn). Hệ thống tự động OCR (kể cả phần đầu trang khi khuyết số/ngày đóng dấu), tự phân loại `documentType`, trích xuất metadata văn bản và sinh `summary` bằng AI. Frontend gửi song song tối đa 3 file/lần (tối đa 100 file/lô). |
| `PUT` | `/api/documents/{doc_id}` | `ADMIN`, `KNOWLEDGE_MANAGER` | Cập nhật hồ sơ văn bản (`title`, `documentCode`, `documentType`, `summary`, `issuingBody`, `issuedDate`, `effectiveFrom`, `effectiveTo`, `validityNote`, `validityMode`, `signer`, `recipients`, `accessScope`) / danh sách `sections`. Các trường chỉnh tay được khóa vào `manualLockedFields`; tự chọn `update_payload` (chỉ sửa metadata/quyền) hoặc `reindex_sections` (sửa nội dung). |
| `POST` | `/api/documents/{doc_id}/reprocess` | `ADMIN`, `KNOWLEDGE_MANAGER` | Đưa tài liệu vào hàng đợi xử lý với `mode` tường minh (`update_payload`, `reextract_metadata`, `reindex_sections`, `full`, `ocr_pages`), `forceOcr`, `overrideManual`. Mode lạ bị từ chối thay vì rơi về `full`. |
| `DELETE` | `/api/documents/{doc_id}` | `ADMIN`, `KNOWLEDGE_MANAGER` | Xóa vector Qdrant, file MinIO và metadata PostgreSQL kèm theo dõi `deletionState` (không nuốt lỗi MinIO). |

## 3. AI/QA Service & Conversation Service (qua API Gateway `/api/qa`, `/api/conversations`)

| Method | Endpoint | Quyền | Mô tả |
|---|---|---|---|
| `POST` | `/api/qa/ask` | Authenticated | Đặt câu hỏi `{ question, conversation_id?, as_of? }`. Xác minh quyền sống qua `identity-service`, lọc 2 làn (`primary` vs `AI_SUMMARY`), đối chiếu `document-service`, kiểm chứng số liệu/ngày/mã `[Sn]` sau sinh; trả `answerStatus` (`VERIFIED`, `NEED_CLARIFICATION`, `INSUFFICIENT_EVIDENCE`, `CONFLICT`, `TECHNICAL_ERROR`), `asOfDate`, `hideCitationsUi` và luôn lưu trích dẫn nội bộ. |
| `GET` | `/api/settings/public-profile` | Public | Trả cấu hình hồ sơ thương hiệu tổ chức (`orgProfile`, `orgName`, `orgShortName`, `assistantDisplayName`). |
| `GET` | `/api/metrics` | Authenticated | Thống kê trung thực (`satisfactionRate: int \| null`, `feedbackCount`, `verifiedAnsweredCount`, `refusedCount`, `errorCount`, `metricsStatus`). |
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
- `mode = "full"`: Tải file từ MinIO, trích xuất văn bản (tự động kiểm tra từng trang PDF để gọi `ocr-service` với tham số `pages="2,4"` chỉ cho các trang scan/ít chữ/lỗi font khi `needs_ocr=false`, hoặc ép OCR toàn bộ trang khi `needs_ocr=true`), chunking, embedding, lập chỉ mục Qdrant. `processing-service` xử lý song song có kiểm soát theo `PROCESSING_MAX_CONCURRENCY` (mặc định `2`).
- `mode = "reindex_sections"`: Đọc `document_sections` đã chỉnh sửa từ Document Service, tạo lại embedding và cập nhật Qdrant.
- Lỗi không khắc phục được sau 3 lần thử sẽ chuyển sang trạng thái `FAILED` trên PostgreSQL và đẩy message sang hàng đợi `document.processing.dlq`.

## 6. Endpoint nội bộ OCR Service (`ocr-service`)

- `POST /internal/ocr/extract` (yêu cầu header `X-Internal-Token`): nhận `multipart/form-data` gồm `file` (PDF/ảnh) và form field tùy chọn `pages` (chuỗi số trang 1-based cách nhau bởi dấu phẩy, ví dụ `"2,4,5"`). Khi có `pages`, service chỉ chuyển đổi ảnh và chạy Tesseract đúng các trang đó rồi trả về mảng `pages` kèm đúng `page_number`.
