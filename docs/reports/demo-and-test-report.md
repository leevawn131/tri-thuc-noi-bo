# Báo cáo Kiểm thử & Kịch bản Demo — KnowDesk AI

## 1. Kết quả kiểm thử thực tế

### 1.1. Kiểm thử Frontend (Lint & Production Build)
- `cd frontend && npm run lint`: **PASS** — `0` lỗi, `0` cảnh báo (ESLint 9 + React/Hooks plugins).
- `cd frontend && npm run build`: **PASS** — `116` modules transformed, đóng gói thành công `dist/` trong `1.16s`.
- Giao diện container `knowdesk-frontend` (`http://localhost:5173`): xác nhận chạy với `VITE_USE_MOCK_API=false`, `VITE_API_BASE_URL=http://localhost:8000/api`, kiểm tra CORS `Access-Control-Allow-Origin: http://localhost:5173` với API Gateway thành công.

### 1.2. Kiểm thử Unit Test các Backend Microservices (26/26 PASSED)
| Service | Số lượng test | Kết quả | Nội dung kiểm thử chính |
|---|---|---|---|
| `identity-service` | 3 | **3/3 PASSED** | Hash/verify `bcrypt`, tạo/giải mã JWT, chặn user `INACTIVE` (`403`), chặn trùng email (`409`) |
| `ocr-service` | 3 | **3/3 PASSED** | Tiền xử lý grayscale, từ chối định dạng sai, nhận dạng ảnh OCR |
| `embedding-service` | 1 | **1/1 PASSED** | Sinh embedding đa ngữ và theo dõi số chiều vector |
| `retrieval-service` | 4 | **4/4 PASSED** | Phân quyền `allowed_scopes`, UUIDv5 idempotent chống trùng vector, lọc RBAC trong Qdrant, báo lỗi `409` khi lệch chiều |
| `document-service` | 2 | **2/2 PASSED** | Quyền truy cập/chỉnh sửa theo vai trò, chặn tệp không hợp lệ khi upload |
| `processing-service` | 4 | **4/4 PASSED** | Làm sạch văn bản giữ dấu tiếng Việt, chunking giữ tiêu đề, trích xuất `.txt`, `.docx`, `.xlsx` |
| `ai-qa-service` | 5 | **5/5 PASSED** | Xóa `<think>`, lọc tương đối chunks (`filter_relevant_chunks`), nhận diện từ chối suy đoán, tách citations không trùng |
| `conversation-service` | 2 | **2/2 PASSED** | Cô lập dữ liệu chéo giữa các user (`403`), lưu feedback `up`/`down` |
| `api-gateway` | 2 | **2/2 PASSED** | Định tuyến upstream chính xác, loại bỏ header giả mạo (`X-Internal-Token`, `X-User-*`) |

### 1.3. Kiểm thử Tích hợp End-to-End thực tế (`tests/e2e/test_full_rag_pipeline.py`)
- **Kết quả:** **1/1 PASSED (14.84s)** trên hệ thống 14 container thực tế + Ollama `qwen2.5:3b`.
- Các luồng đã kiểm chứng tự động:
  1. `GET /health` qua API Gateway: tất cả 8 microservices `ok` và Ollama `qwen2.5:3b` `reachable: true`.
  2. Đăng nhập `ADMIN` / `EMPLOYEE`, sai mật khẩu (`401`), tài khoản bị khóa (`403`), kiểm tra `/api/auth/me`, chặn nhân viên truy cập `/api/users` (`403`), tạo và khóa tài khoản mới.
  3. Upload `.docx` (`ocrUsed=False`), `.txt`, ảnh `.png` (`needs_ocr=True`, `ocrUsed=True`), PDF scan không text layer (`needs_ocr=False`, tự động phát hiện `< 30` ký tự/trang và gọi OCR -> `ocrUsed=True`), và tài liệu `ADMIN_ONLY`.
  4. Nhân viên đặt câu hỏi cho tài liệu `.docx` và `.png` OCR -> `grounded=True`, câu trả lời tiếng Việt đúng số liệu từ Ollama `qwen2.5:3b`, kèm nguồn trích dẫn.
  5. Kiểm thử phân quyền RAG: `ADMIN` truy xuất được tài liệu `ADMIN_ONLY`; `EMPLOYEE` hỏi cùng câu hỏi nhận từ chối suy đoán (`grounded=False`, `citations=[]`, không rò rỉ dữ liệu hạn chế).
  6. Câu hỏi ngoài phạm vi (`"Giá vàng SJC thế giới..."`) -> từ chối suy đoán (`grounded=False`, `citations=[]`).
  7. Chỉnh sửa nội dung section (`14 ngày` -> `30 ngày`) -> tái lập chỉ mục Qdrant -> hỏi lại trả về thông tin cập nhật `30`.
  8. Hội thoại (`GET /api/conversations`), tiếp tục hội thoại (`conversation_id`), đánh giá `up`, cô lập hội thoại giữa các user (`403`), thống kê `/api/metrics`, và xóa tài liệu/vector dọn sạch dữ liệu.

### 1.4. Kiểm tra Docker Compose & Nạp Dữ liệu Demo
- `docker compose config -q`: hợp lệ (exit code 0).
- `docker compose ps`: 14/14 container ở trạng thái `Up (healthy)` / `Up`.
- `python3 scripts/seed_demo_documents.py`: nạp và lập chỉ mục thành công 4 tài liệu mẫu tiếng Việt (`.docx`, `.txt`, `.png` OCR, và `ADMIN_ONLY` `.txt`).

### 1.5. Kiểm thử Trình duyệt thực tế ở chế độ Real API (Chrome DevTools)
- **Kết quả:** **6/6 kịch bản PASS** trên `http://localhost:5173` (`VITE_USE_MOCK_API=false`, API Gateway `http://localhost:8000`) qua Chrome DevTools MCP (`223` network requests đều trả `200` / `304`, `0` lỗi HTTP 4xx/5xx, `0` console error/warning):
  1. **Đăng nhập (`/login`):** Tự động chuyển hướng về `/login` khi chưa có phiên; đăng nhập `minh.anh@knowdesk.vn` / `Admin@123` (`POST /api/auth/login` -> `200 OK`), hiển thị đầy đủ 4 mục điều hướng cho `ADMIN`.
  2. **Điều hướng `/` & số liệu `/api/metrics`:** Truy cập `/` điều hướng sang workspace `/chat`; `GET /api/metrics` (`200 OK`) tải số liệu thực từ backend (`indexedCount: 4`, `totalDocuments: 4`, `activeUsersCount: 4`, `totalUsers: 14`, `managerCount: 2`) hiển thị đồng bộ trên `/documents` và `/users`.
  3. **Quản lý tài liệu (`/documents` & `/documents/:id`):** Hiển thị 4 tài liệu mẫu ở trạng thái `INDEXED` (*AI đã học xong*, gồm bản ảnh `.png` có nhãn OCR); mở chi tiết tài liệu `.docx` hiển thị đầy đủ 4 mục nội dung (`sections`) và 7 bản ghi nhật ký xử lý (`processingLogs`) từ backend thật.
  4. **Hỏi đáp AI (`/chat`):** Gửi câu hỏi `"Thời gian bảo hành thiết bị gia dụng là bao lâu?"` → Ollama `qwen2.5:3b` trả lời tiếng Việt có căn cứ kèm 3 thẻ nguồn trích dẫn; mở modal xem nguyên văn trích dẫn hoạt động bình thường; đánh giá *Hữu ích* (`200 OK`); mở ngăn kéo `Lịch sử` xác nhận đã lưu và đã xóa hội thoại thử nghiệm sau khi kiểm tra.
  5. **Quản lý người dùng (`/users`) & Cài đặt (`/settings`):** `/users` tải danh sách 14 người dùng thực từ PostgreSQL; `/settings` tải cấu hình AI thực từ backend và hiển thị rõ Google Drive, Notion, Website ở trạng thái **Chưa khả dụng / Chưa hỗ trợ**.
  6. **Phân quyền RBAC Nhân viên (`thu.ha@knowdesk.vn`):** Đăng xuất (`POST /api/auth/logout` -> `200 OK`) và đăng nhập tài khoản Nhân viên phòng Bán hàng (`thu.ha@knowdesk.vn`); thanh điều hướng ẩn các mục quản trị và chỉ hiển thị **Hỏi đáp AI**; gửi câu hỏi thuộc tài liệu `ADMIN_ONLY` (*"Hạn mức phê duyệt hoàn tiền ngoại lệ của Trưởng nhóm là bao nhiêu?"*) → AI trả lời trạng thái chưa có thông tin trong tài liệu được phép tra cứu, `citations` rỗng và không lộ con số `2.000.000`. Đã xóa hội thoại thử nghiệm của nhân viên sau khi kiểm tra.

---

## 2. Kịch bản Demo End-to-End cho Đồ án

1. **Mở giao diện:** Truy cập `http://localhost:5173`, hệ thống chuyển về màn hình đăng nhập `/login` (do chạy với `VITE_USE_MOCK_API=false`).
2. **Đăng nhập Admin (`minh.anh@knowdesk.vn` / `Admin@123`):**
   - Vào **Quản lý tài liệu** (`/documents`): xem 4 tài liệu mẫu đã được AI học xong (trong đó có bản scan OCR), thử tải lên 1 file mới (`.txt`/`.pdf`/`.docx`) để quan sát trạng thái chuyển từ *Đang đọc tài liệu...* sang *AI đã học xong*.
   - Bấm xem chi tiết 1 tài liệu (`/documents/:id`): xem các mục nội dung đã trích xuất, nhật ký xử lý ở cột phải, sửa thử một đoạn và bấm **Lưu & cập nhật AI**.
3. **Hỏi đáp AI có căn cứ & trích dẫn (`/chat`):**
   - Bấm gợi ý nhanh *"Thời gian bảo hành"* -> AI trả lời tiếng Việt kèm thẻ nguồn *Quy trình bảo hành thiết bị gia dụng.txt*; bấm vào thẻ nguồn để xem nguyên văn đoạn trích.
   - Hỏi *"Khách làm mất hóa đơn giấy có được đổi trả không?"* -> trả lời theo file `.docx` kèm trích dẫn.
   - Hỏi *"Hạn mức phê duyệt hoàn tiền ngoại lệ của Trưởng nhóm là bao nhiêu?"* -> Admin nhận câu trả lời `2.000.000 VNĐ` kèm trích dẫn tài liệu `ADMIN_ONLY`.
   - Đánh giá câu trả lời (*Hữu ích*), mở ngăn kéo **Lịch sử** để kiểm tra lưu trữ bền vững trong PostgreSQL.
4. **Kiểm chứng Phân quyền & Từ chối suy đoán:**
   - Đăng xuất và đăng nhập bằng tài khoản Nhân viên (`thu.ha@knowdesk.vn` / `Employee@123` — phòng Bán hàng).
   - Quan sát thanh điều hướng chỉ hiển thị **Hỏi đáp AI** (ẩn các mục quản trị).
   - Hỏi lại *"Hạn mức phê duyệt hoàn tiền ngoại lệ của Trưởng nhóm là bao nhiêu?"* -> AI từ chối vì không có quyền truy xuất tài liệu `ADMIN_ONLY` (và tài liệu phạm vi `CSKH`).
   - Hỏi câu ngoài kho tài liệu (ví dụ *"Thủ tục xin nghỉ phép năm của công ty thế nào?"*) -> AI từ chối suy đoán.
5. **Quản lý người dùng & Cài đặt (tài khoản Admin):**
   - Vào `/users` thêm hoặc khóa tạm thời một tài khoản.
   - Vào `/settings` thay đổi chế độ trả lời và bấm **Lưu thay đổi**.

---

## 3. Giới hạn & Ghi chú phạm vi

- **Đồng bộ nguồn ngoài (Google Drive, Notion, Website):** Đúng theo nguyên tắc trung thực nghiệp vụ, 3 trình kết nối này chưa triển khai OAuth/Webhook thật trong phạm vi đồ án nên giao diện và API `GET /api/settings` hiển thị rõ trạng thái **Chưa khả dụng / Chưa hỗ trợ** (trả HTTP `501` nếu gọi endpoint sync).
- **Cầu nối Ollama trên Linux host:** Vì Ollama trên máy host mặc định bind `127.0.0.1:11434`, khi chạy Docker trên Linux cần chạy `python3 scripts/dev-ollama-proxy.py` (hoặc dùng `docker compose --profile ollama up -d`).
