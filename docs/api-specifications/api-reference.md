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

## 7. API Nâng cấp (Cấu trúc, Quan hệ, Delta Save, Hybrid RAG & Staged Cutover)

Tất cả endpoint công khai tiếp tục đi qua API Gateway (`/api/...`) và duy trì cookie phiên, CSRF, RBAC hiện có. Endpoint nội bộ `/internal/...` yêu cầu header `X-Internal-Token`.

### 7.1. Document Service — Cấu trúc, Quan hệ, Delta Save & Tìm kiếm Từ khóa

| Method | Endpoint | Quyền | Mô tả |
|---|---|---|---|
| `PUT` | `/api/documents/{doc_id}` | `ADMIN`, `KNOWLEDGE_MANAGER` | Hỗ trợ lưu delta: `expectedVersion` (trả `409 Conflict` nếu lệch phiên bản DB), `sectionOps` (`{ upsert, deleteIds, displayHeadings }`). Sửa `displayHeadings` chỉ cập nhật nhãn hiển thị UI (`0` tăng version, `0` embedding). Với client cũ gửi đủ mảng `sections`, backend so sánh theo ID ổn định và bảo toàn `TABLE_ROW`/`OCR_TEXT` của các mục không đổi. Lưu no-op trả về không tăng `version_number` và không phát job. Không tự chuyển `review_status` thành `APPROVED`. |
| `POST` | `/api/documents/{doc_id}/reprocess` | `ADMIN`, `KNOWLEDGE_MANAGER` | Với `mode="ocr_pages"`, bắt buộc truyền `targetPages` (danh sách số trang PDF 1-based) để chỉ OCR đúng các trang chỉ định và giữ nguyên các trang/mục còn lại. |
| `GET` | `/api/documents/{doc_id}/excerpt` | Authenticated + Scope | Hỗ trợ thêm query `content_hash` và `expected_version`. Trả kèm `versionMismatch` nếu nội dung/phiên bản hiện tại đã thay đổi so với trích dẫn lịch sử. |
| `GET` | `/api/documents/{doc_id}/structure` | Authenticated + Scope | Trả cây cấu trúc logic (`document_structure_nodes`: Phần → Chương → Mục → Điều → Khoản → Điểm, Phụ lục, Quy chế kèm theo, Bảng) ánh xạ tới `stable_section_id`, trang bắt đầu/kết thúc, khoảng ký tự và `display_heading`. |
| `GET` | `/api/documents/{doc_id}/relations` | Authenticated + Scope | Trả hai chiều quan hệ `outgoing` ("Văn bản này viện dẫn/sửa đổi") và `incoming` ("Văn bản tác động đến văn bản này"). Kiểm tra quyền cả hai đầu; ẩn đề xuất chưa duyệt (`PROPOSED`) khỏi `EMPLOYEE`. |
| `POST` | `/api/documents/{doc_id}/relations` | `ADMIN`, `KNOWLEDGE_MANAGER` | Thêm quan hệ thủ công kèm loại (`BASIS`, `CITES`, `AMENDS`, `SUPPLEMENTS`, `REPEALS`, `SUPERSEDES`, `REPLACES_PHRASE`, `CORRIGENDUM`, `EXTENDS`, `SUSPENDS`, `RESTORES`, `ATTACHED_REGULATION`, `HAS_APPENDIX`), mã/điều khoản đích và bằng chứng. Từ chối tự trỏ sai hoặc vòng lặp thay thế. |
| `PATCH` | `/api/documents/{doc_id}/relations/{rel_id}` | `ADMIN`, `KNOWLEDGE_MANAGER` | Phê duyệt (`APPROVED`), từ chối (`REJECTED`), chỉnh đích phân giải (`targetDocumentId`, `targetClauseKey`), ghi lý do thay đổi. Tự lưu vết người/thời điểm duyệt. |
| `POST` | `/internal/documents/search-lexical` | Internal Token | Tìm kiếm trực tiếp PostgreSQL theo mã văn bản chuẩn hóa, Điều/Khoản/Điểm, tiêu đề và từ khóa tiếng Việt trong phạm vi quyền được lọc. |
| `POST` | `/internal/documents/resolve-effective` | Internal Token | Xác định hiệu lực cấp điều khoản/văn bản tại `as_of` bằng BFS có giới hạn (`max_depth=6`, `max_sources=25`). Không tiết lộ ID/tên/snippet tài liệu ngoài quyền (trả trạng thái trung tính khi có thay thế bị ẩn quyền). |
| `POST` | `/internal/documents/{doc_id}/verify-evidence` | Internal Token | Mở rộng nhận thêm `question` và `clause_key`, cho phép point giữ `index_version == cur_index_version` dù `document_version` tăng do sửa metadata không đổi nội dung, dùng `select_relevant_primary_sections` thay cho `secs[:2]`. |

### 7.2. Retrieval Service — Staged Index Cutover

- `POST /internal/index`: hỗ trợ cờ `stage_only: bool` và `retain_previous_versions: bool`. Khi bật, vector phiên bản mới được ghi ở trạng thái chưa phục vụ (`is_active=false`) và không xóa point cũ trong lúc chuẩn bị.
- `POST /internal/activate-version`: xác minh đủ point/payload của `index_version` đích rồi mới chuyển cờ kích hoạt và xử lý tương thích cho point legacy thiếu `index_version` (xem như v1). Không bao giờ kích hoạt bừa tất cả point theo `document_id`.

### 7.3. AI/QA Service & Chat UI

- `POST /api/qa/ask`: giữ tương thích `as_of`. Khi người dùng để chế độ **"Tự động"** ở giao diện Chat, frontend gửi `as_of: null` để backend phân biệt ngày định danh văn bản với ngày tra cứu hiệu lực. Nếu `as_of` thủ công xung đột với ngày rõ trong câu hỏi, trả `answerStatus="NEED_CLARIFICATION"`.
- Với `ADMIN`/`KNOWLEDGE_MANAGER`, `verificationMeta.diagnostics` trả thông số đo lường không nhạy cảm (độ trễ từng bước, số ứng viên mỗi làn, nguyên nhân loại bỏ, cờ `chainTruncated`).

### 7.4. Mã lỗi & phân trang chính

- `400/422`: dữ liệu không hợp lệ (ngày không tồn tại, `mode` lạ, thiếu `targetPages` cho `ocr_pages`, vòng lặp thay thế).
- `403`: không đủ quyền vai trò hoặc ngoài phạm vi `accessScope`.
- `404`: tài liệu, quan hệ hoặc đoạn trích không tồn tại trong phạm vi được phép xem.
- `409 Conflict`: `expectedVersion` lệch phiên bản hiện tại (tránh ghi đè từ tab khác).
- Các danh sách văn bản, quan hệ và mục hỗ trợ lọc tại client/server kèm trạng thái tải, rỗng và lỗi rõ ràng; khi lỗi kỹ thuật xảy ra phải tách bạch `TECHNICAL_ERROR` khỏi `INSUFFICIENT_EVIDENCE`.
