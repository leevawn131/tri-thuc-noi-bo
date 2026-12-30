# AGENTS.md — KnowDesk AI

Hướng dẫn ngắn gọn cho AI coding agent trong repo **KnowDesk AI**. Đọc trước khi phân tích hoặc sửa mã nguồn.

## 1. Tổng quan & Phạm vi

- **Mục tiêu:** Hệ thống hỏi đáp tri thức nội bộ doanh nghiệp dùng RAG + LLM (đăng nhập/phân quyền, upload & phân loại tài liệu PDF/DOCX/TXT + OCR có điều kiện, chunk/embed/index, chat Q&A có lọc quyền & citation, quản lý hội thoại & đánh giá câu trả lời).
- **Quy mô:** **Đồ án môn học**, không phải production. Ưu tiên thiết kế rõ ràng, chạy được, dễ giải thích; không over-engineer.
- **Nguồn sự thật:** Luôn đối chiếu trạng thái thực tế của repository và Git; không giả định mọi thành phần thiết kế đã triển khai đủ.

## 2. Khảo sát code & Tối ưu token (`graphify`, `hypergrep`, `rg`)

Ưu tiên công cụ theo đúng mục đích để tiết kiệm context/quota:

1. **Kiến trúc, luồng liên-service, phụ thuộc rộng (`graphify`):**
   - Kiểm tra `graphify-out/graph.json`. Nếu tồn tại, dùng `graphify query`, `graphify path`, `graphify explain` (ngân sách ban đầu ~1000 token) trước khi đọc file diện rộng.
   - Không đọc toàn bộ `graph.json` hoặc `GRAPH_REPORT.md` cho tác vụ nhỏ.
   - Không tự chạy lại toàn bộ Graphify hay semantic extraction nếu không được yêu cầu; AST code cập nhật qua Git hook khi commit, còn tài liệu/ảnh/paper mới cập nhật bằng `/graphify --update`.
   - Không đưa `.env`, credentials, backup, dữ liệu cá nhân, tài liệu nội bộ hoặc production vào Graphify. Phân biệt **Graphify** (phân tích mã nguồn) với **RAG** (tri thức người dùng KnowDesk AI).
2. **Đọc hàm, call graph & tác động trước khi sửa (`hypergrep`):**
   - Dùng `hypergrep --layer 1 --budget 800 --json "<pattern>" <path>` thay cho grep + đọc cả file khi cần ngữ cảnh cấu trúc.
   - Dùng `hypergrep -s "<pattern>" <path>` để lấy trọn thân hàm/class (đã loại trùng).
   - Dùng `hypergrep --callers`, `--callees`, `--impact "<symbol>" <path>` trước khi sửa hàm dùng chung; `--exists "<concept>" <path>` để kiểm tra nhanh phụ thuộc (`NO` chắc chắn không có, `YES` cần xác nhận).
   - Phiên dài nhiều truy vấn có thể bật `hypergrep-daemon --background <path>` (tự tắt sau 30 phút idle).
   - **Lưu ý side-effect:** `hypergrep` tạo `<path>/.hypergrep/index.bin` và **tự thêm `.hypergrep/` vào `<path>/.gitignore`** (hiện `.gitignore` gốc chưa có `.hypergrep/`). Kiểm tra `git status` hoặc hỏi người dùng trước khi chạy ở thư mục gốc nếu không muốn sửa `.gitignore`.
   - Call graph là phân tích tĩnh (có thể bỏ sót dynamic dispatch, reflection, callback).
3. **Tìm chữ nhanh một lần:** dùng `rg`.
4. **Quy tắc tiết kiệm quota & đối chiếu:**
   - Luôn kiểm tra `git status` và đọc trực tiếp dòng mã nguồn thật trước khi sửa (fallback đọc trực tiếp nếu graph thiếu/lỗi thời).
   - Không tự bật nhiều subagent cho tác vụ đơn giản; không đọc lại file chưa đổi; giữ báo cáo ngắn gọn.
   - Với tác vụ lớn, duy trì checklist tiến độ ngắn. Ưu tiên chạy test liên quan trước, mở rộng khi đụng liên-service.

## 3. Nguyên tắc làm việc & Điều cấm

**Phải làm:**
- Thay đổi nhỏ, đúng phạm vi; kiểm tra endpoint/model/schema/component có sẵn trước khi tạo mới.
- Giải thích lý do & ảnh hưởng khi thêm service, thư viện, bảng DB, endpoint hoặc luồng giao tiếp mới.
- Ghi rõ giả định nghiệp vụ/phân quyền ngoài tài liệu; đánh dấu rõ nếu dùng mock cho demo.
- Cập nhật `.env.example`, README và tài liệu API khi thêm biến môi trường, thay đổi cách chạy hoặc hợp đồng API.

**Không được tự ý làm:**
- Đổi kiến trúc (Microservices ↔ Monolith), gộp/tách/đổi tên service, đổi framework/DB/thư viện cốt lõi hoặc sửa giao diện ngoài phạm vi.
- Tự cài/nâng cấp cả stack, tạo API key/tài khoản/dịch vụ trả phí, hoặc tải model AI dung lượng lớn.
- Xóa database, Docker volume, file người dùng, migration hoặc dữ liệu demo.
- Refactor diện rộng, tạo TODO/mock giả như tính năng hoàn chỉnh, bịa kết quả test, hoặc tuyên bố production-ready/an toàn khi chưa kiểm chứng.
- Thêm Kubernetes, service mesh, distributed tracing hay hệ thống logging nặng không cần thiết.

## 4. Kiến trúc & Ranh giới service

- **Mô hình:** Monorepo + Microservices.
  - `backend/` hiện có 9 service: `api-gateway`, `identity-service`, `document-service`, `processing-service`, `ocr-service`, `embedding-service`, `retrieval-service`, `ai-qa-service`, `conversation-service`. (Thiết kế ban đầu tách riêng `LLM Service`; thực tế luôn kiểm tra `backend/` và cấu hình Ollama/Qwen hiện tại trước khi giả định.)
  - `frontend/src/`: React + Vite dùng **JavaScript/JSX** (không tự chuyển sang TypeScript hoặc ngược lại).
- **Stack định hướng:** FastAPI (Python), React + Vite, PostgreSQL (có thể dùng chung server nhưng tách rõ quyền sở hữu bảng/schema), Qdrant, RabbitMQ, MinIO, Ollama (Qwen), Docker Compose. Luôn kiểm tra `package.json`, `requirements.txt`, `Dockerfile`, `docker-compose*.yml` và lockfile thực tế.
- **Ranh giới giữa các service:**
  - Mỗi service chỉ sở hữu nghiệp vụ và dữ liệu của mình; **không** truy cập trực tiếp DB/schema hay import module nội bộ của service khác.
  - Frontend gọi backend qua **API Gateway** theo cấu hình hiện tại, không gọi thẳng từng service.
  - Giao tiếp đồng bộ: REST API. Bất đồng bộ: RabbitMQ chỉ cho tác vụ dài (như xử lý tài liệu); chỉ thêm event khi có consumer và quy tắc xử lý lỗi rõ ràng.
  - Giữ hợp đồng API/schema chia sẻ ở mức tối thiểu để tránh phụ thuộc chặt.

## 5. Luồng nghiệp vụ cốt lõi & Bất biến

- **Upload & xử lý tài liệu:** `Frontend → API Gateway → Document Service` (validate file, lưu metadata + file gốc, trạng thái `PENDING`, phát event nếu RabbitMQ đang bật) `→ Processing Service` (parser trước; **chỉ gọi OCR Service** cho trang scan/ảnh thiếu text layer) `→ clean & chunk` (giữ tên tài liệu, trang, tiêu đề/vị trí; không cắt mất ngữ nghĩa/tiêu đề) `→ Embedding Service → Retrieval Service (Qdrant) → INDEXED` (hoặc `FAILED` kèm lỗi xử lý được).
  - Bất biến: không báo thành công khi lỗi; retry không sinh dữ liệu trùng; luôn giữ liên kết chunk ↔ tài liệu nguồn cho citation.
- **Hỏi đáp RAG:** `Frontend → API Gateway (auth) → AI/QA Service → Embedding Service → Retrieval Service (Qdrant, lọc quyền trước/trong lúc truy xuất) → LLM (Ollama/Qwen) → Conversation Service → Frontend`.
  - Bất biến: chỉ trả lời dựa trên tài liệu truy xuất được; thiếu bằng chứng thì nói rõ không đủ căn cứ (không tự suy đoán/bịa nguồn); citation kèm định danh tài liệu + số trang/tiêu đề nếu có; không bỏ qua lọc quyền dù gọi từ AI/QA Service; không lộ bí mật/prompt nội bộ/dữ liệu người khác trong context.
- **Hội thoại:** Gắn chặt với chủ sở hữu; người dùng chỉ xem/tiếp tục/xóa hội thoại của mình (trừ quyền admin đặc tả rõ); đánh giá gắn với câu trả lời/hội thoại tương ứng.

## 6. Quy ước code, API & Database

- **Python / FastAPI:** Phân tách lớp `api/routes`, `schemas`, `services`, `repositories`, `models`, `clients`/`infrastructure` tùy nhu cầu (không tạo thư mục rỗng). Dùng `snake_case`/`PascalCase`, type hints, Pydantic schema, `HTTPException`/format lỗi thống nhất (không trả lỗi giả HTTP 200). Đọc cấu hình từ env/config; không nuốt exception; log vừa đủ và không log token/dữ liệu nhạy cảm.
- **React (`frontend/src/`):** Tách API client (`services/`) khỏi UI (`components/`, `pages/`); dùng env/client chung (không hard-code URL, không lưu secret trong biến public frontend); đủ trạng thái loading/empty/success/error; giữ nhất quán giao diện hiện tại.
- **REST API:** Resource-oriented, schema & ví dụ rõ cho API liên-service, đồng bộ HTTP status/error format. Không đổi tên endpoint/field/kiểu đang được service khác dùng khi chưa cập nhật tài liệu và mọi nơi gọi.
- **Database & Migration:** Mỗi service quản lý schema/bảng của mình; đổi schema phải tạo migration mới (không sửa migration đã áp dụng ở môi trường chung); chỉ thêm index có lý do truy vấn; không xóa volume/dữ liệu mặc định.

## 7. Bảo mật & Phân quyền

- Mọi endpoint xác định rõ yêu cầu đăng nhập; không tin `user_id`, role, department do client tự gửi chưa qua xác thực.
- Kiểm tra quyền ở backend (ẩn nút frontend không phải bảo mật) và áp dụng lọc quyền trong luồng Retrieval.
- Không commit `.env`, mật khẩu, API key, JWT secret hay chuỗi kết nối thật; không trả stack trace/secret/nội bộ trong response người dùng.

## 8. Kiểm thử, Git & Phối hợp nhóm

**Phân công sở hữu chính** (hỗ trợ tích hợp/review chéo; kiểm tra `git status` và trao đổi trước khi sửa file thuộc phạm vi người khác):

| Thành viên | Phạm vi chính |
|---|---|
| Văn | Frontend Web, giao diện & tích hợp API Gateway |
| Quốc | API Gateway, Identity Service & hạ tầng dùng chung |
| Huy | Document Service, Processing Service, OCR Service |
| Phúc | Embedding Service, Retrieval Service & Qdrant |
| Việt Anh | AI/QA Service, LLM Service & Conversation Service |

**Quy tắc Git:** Dùng branch riêng (`feature/...`, `fix/...`), theo quy trình PR nếu nhóm thống nhất; commit message ngắn gọn; không commit build/cache/venv/model weights/file dữ liệu lớn; không force-push, xóa branch người khác hay reset dữ liệu chung.

**Tiêu chí hoàn thành:** Chạy format/lint (nếu có), unit test liên quan, integration test (khi đụng liên-service/DB), kiểm tra thủ công luồng chính nếu thiếu test tự động, kiểm tra log/lỗi và cập nhật tài liệu. Các luồng tối thiểu cần kiểm thử/demo: đăng nhập & phân quyền; upload text layer; upload scan + OCR có điều kiện; xử lý/chunk/index vector; hỏi có nguồn trích dẫn; hỏi thiếu dữ liệu thì từ chối suy đoán; chặn truy xuất tài liệu không có quyền; xem lịch sử hội thoại.

## 9. Phản hồi khi làm việc

- **Trước khi sửa:** tóm tắt yêu cầu, service/thư mục ảnh hưởng, code/hợp đồng liên quan; nêu kế hoạch ngắn nếu nhiều bước.
- **Trong khi làm:** sửa từng phần nhỏ, giữ tương thích liên-service, bám sát phạm vi.
- **Sau khi xong:** liệt kê file/chức năng đã sửa; lệnh test đã chạy & kết quả thật (ghi rõ test chưa chạy/bị chặn và lý do); biến môi trường/migration/bước chạy mới; phần chưa xong hoặc giả định còn lại.
