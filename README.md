# KnowDesk AI

Hệ thống quản lý và hỏi đáp tri thức nội bộ doanh nghiệp ứng dụng **RAG (Retrieval-Augmented Generation)**, **OCR có điều kiện** và kiến trúc **Microservices**.

## 1. Kiến trúc & Công nghệ

| Thành phần | Công nghệ | Port | Vai trò |
|---|---|---|---|
| **Frontend** | React 18 + Vite + Tailwind CSS | `5173` | Giao diện đăng nhập, hỏi đáp AI, quản lý tài liệu, quản lý người dùng, cài đặt |
| **API Gateway** | Python + FastAPI | `8000` | Điểm vào duy nhất, CORS, định tuyến REST, tổng hợp `/api/metrics` & `/health` |
| **Identity Service** | Python + FastAPI + PostgreSQL (`identity`) | `8001` | Đăng nhập JWT (`HS256`), `bcrypt`, RBAC, quản lý người dùng và cài đặt hệ thống |
| **Document Service** | Python + FastAPI + PostgreSQL (`documents`) + MinIO | `8002` | Upload (≤50 MB, ≤100 tệp/lượt), lưu trữ MinIO, vòng đời/phiên bản/provenance, metadata/sections/logs, phát event RabbitMQ |
| **Processing Service** | Python + FastAPI + RabbitMQ Worker | `8003` | Trích xuất PDF/DOCX/TXT/XLSX, gọi OCR có điều kiện, làm sạch, chunking & indexing |
| **OCR Service** | Python + FastAPI + Tesseract (`vie+eng`) | `8004` | Nhận dạng văn bản tiếng Việt từ PDF scan và hình ảnh PNG/JPG |
| **Embedding Service** | Python + FastAPI + FastEmbed (`ONNX`) / Ollama | `8005` | Tạo vector embedding cho tài liệu và câu hỏi |
| **Retrieval Service** | Python + FastAPI + Qdrant | `8006` | Quản lý collection, upsert/xóa vector theo `document_id`, tìm kiếm lọc `access_scope` |
| **AI/QA Service** | Python + FastAPI + Ollama (`Qwen`) | `8007` | Điều phối RAG hoàn chỉnh, tạo prompt tiếng Việt có căn cứ, chống suy đoán & trả citations |
| **Conversation Service** | Python + FastAPI + PostgreSQL (`conversations`) | `8008` | Lưu lịch sử hội thoại, tin nhắn, trích dẫn và đánh giá phản hồi theo từng người dùng |
| **Hạ tầng** | PostgreSQL 16, Qdrant, RabbitMQ 3.13, MinIO, Ollama | `5432`, `6333`, `5672`, `9000`, `11434/11435` | Lưu trữ quan hệ, vector search, message broker, object storage, LLM runtime |

## 2. Cấu trúc thư mục

```text
knowdesk-ai/
├── frontend/                   # React + Vite (hỗ trợ cả Real API và Mock mode)
├── backend/
│   ├── api-gateway/
│   ├── identity-service/
│   ├── document-service/
│   ├── processing-service/
│   ├── ocr-service/
│   ├── embedding-service/
│   ├── retrieval-service/
│   ├── ai-qa-service/
│   └── conversation-service/
├── infrastructure/
│   └── postgres/               # SQL khởi tạo schema identity, documents, conversations
├── docs/
│   ├── requirements/
│   ├── architecture/
│   ├── uml/
│   ├── api-specifications/
│   └── reports/
├── scripts/
│   ├── dev-ollama-proxy.py     # Cầu nối TCP cho phép Docker gọi Ollama trên host Linux
│   └── seed_demo_documents.py  # Nạp nhanh bộ tài liệu mẫu tiếng Việt qua API Gateway
├── tests/
│   └── e2e/                    # Kiểm thử tích hợp toàn luồng RAG
├── .env.example
├── docker-compose.yml
└── README.md
```

## 3. Hướng dẫn cài đặt và chạy toàn bộ hệ thống

### Bước 1: Tạo tệp biến môi trường
```bash
cp .env.example .env
```

### Bước 2: Chuẩn bị LLM Runtime (Ollama)

**Cách A — Dùng Ollama đã cài sẵn trên máy host (Khuyên dùng nếu máy có GPU):**
1. Đảm bảo đã có mô hình Qwen (ví dụ `qwen2.5:3b` hoặc `qwen2.5:7b`):
   ```bash
   ollama pull qwen2.5:3b
   ```
2. Chạy script cầu nối TCP để container Docker truy cập được Ollama trên `127.0.0.1:11434`:
   ```bash
   python3 scripts/dev-ollama-proxy.py
   ```
   *(Giữ `.env` với `OLLAMA_BASE_URL=http://host.docker.internal:11435` và `OLLAMA_LLM_MODEL=qwen2.5:3b`.)*

**Cách B — Chạy Ollama bên trong Docker (nếu máy chưa cài Ollama):**
1. Trong `.env`, đổi `OLLAMA_BASE_URL=http://ollama:11434`.
2. Khởi chạy kèm profile `ollama`:
   ```bash
   docker compose --profile ollama up -d --build
   docker exec -it knowdesk-ollama ollama pull qwen2.5:3b
   ```

*(Tùy chọn dùng `bge-m3` cho Embedding qua Ollama: pull thêm `ollama pull bge-m3`, đặt `EMBEDDING_PROVIDER=ollama` trong `.env` và xóa collection Qdrant cũ nếu đổi số chiều vector.)*

### Bước 3: Khởi chạy toàn bộ stack bằng Docker Compose
```bash
docker compose up -d --build
```

Kiểm tra trạng thái các container và health check tổng hợp:
```bash
docker compose ps
curl -s http://localhost:8000/health
```

### Bước 4: Nạp dữ liệu tài liệu mẫu cho demo
```bash
python3 scripts/seed_demo_documents.py
```

Truy cập giao diện tại: **http://localhost:5173**

## 4. Tài khoản Demo (Seed tự động khi khởi chạy `identity-service`)

| Vai trò | Họ tên | Email | Mật khẩu | Trạng thái |
|---|---|---|---|---|
| `ADMIN` | Minh Anh | `minh.anh@knowdesk.vn` | `Admin@123` | Hoạt động |
| `KNOWLEDGE_MANAGER` | Lan Phương | `lan.phuong@knowdesk.vn` | `Manager@123` | Hoạt động |
| `EMPLOYEE` | Hoàng Nam | `hoang.nam@knowdesk.vn` | `Employee@123` | Hoạt động (CSKH) |
| `EMPLOYEE` | Thu Hà | `thu.ha@knowdesk.vn` | `Employee@123` | Hoạt động (Bán hàng) |
| `EMPLOYEE` | Quốc Bảo | `quoc.bao@knowdesk.vn` | `Employee@123` | Tạm khóa (`INACTIVE`) |

## 5. Chuyển đổi chế độ Mock / Real API ở Frontend

- **Real API mode (mặc định trong `.env.example`):** `VITE_USE_MOCK_API=false` — kết nối toàn bộ tới API Gateway (`http://localhost:8000/api`).
- **Mock demo mode (chạy Frontend độc lập không cần Backend):** đặt `VITE_USE_MOCK_API=true` trong `frontend/.env.local` hoặc `.env`.

## 6. Lệnh kiểm thử

### Frontend lint & build
```bash
cd frontend
npm run lint
npm run build
```

### Backend unit tests
```bash
for svc in identity-service ocr-service embedding-service retrieval-service document-service processing-service ai-qa-service conversation-service api-gateway; do
  PYTHONPATH="backend/$svc" .venv/bin/pytest -v "backend/$svc/tests"
done
```

### Kiểm thử tích hợp End-to-End (cần stack Docker đang chạy + Ollama sẵn sàng)
```bash
.venv/bin/pytest -v tests/e2e/test_full_rag_pipeline.py
```

### Kiểm kê & nâng cấp kho tài liệu an toàn (`--dry-run` mặc định)
Xem chi tiết đầy đủ quy trình sao lưu, kiểm kê chỉ đọc, áp dụng theo lô pilot, `verify` và `rollback` tại [docs/operations/upgrade-and-backup-runbook.md](docs/operations/upgrade-and-backup-runbook.md).

```bash
# Kiểm kê chỉ đọc (không ghi DB/Qdrant/MinIO)
.venv/bin/python scripts/knowledge_upgrade.py inventory --dry-run \
  --postgres-dsn "postgresql://knowdesk:<MAT_KHAU>@localhost:5432/knowdesk_ai" \
  --qdrant-host localhost --qdrant-port 6333 --qdrant-collection knowdesk_documents

# Kiểm tra manifest VinhUni ngoại tuyến -> vùng chờ duyệt PENDING_REVIEW (không gọi mạng)
.venv/bin/python scripts/crawl_vinhuni_docs.py \
  --import-manifest data/vinhuni-docs/manifest.json \
  --stage-dir data/staging-import
```

### Lưu ý giấy phép mô hình Ollama
- `qwen2.5:3b` (cấu hình mặc định cho đồ án máy cấu hình vừa) chịu **Qwen Research License** (phi thương mại).
- Khi triển khai thương mại (`DEPLOYMENT_LICENSE_MODE=commercial`), hệ thống từ chối chạy `qwen2.5:3b` trừ khi chuyển sang mô hình Apache 2.0 (ví dụ `qwen2.5:7b` nếu máy đủ RAM/VRAM) hoặc đặt `ALLOW_NON_COMMERCIAL_MODELS=true`.
- Hệ thống kiểm tra tên tag mô hình **chính xác** (`qwen2.5:7b` không nhận nhầm `qwen2.5:3b`).

## 7. Tài liệu tham khảo trong `docs/`
- [Yêu cầu chức năng](docs/requirements/functional-requirements.md)
- [Kiến trúc hệ thống](docs/architecture/system-architecture.md)
- [Biểu đồ tuần tự](docs/uml/sequence-diagrams.md)
- [Đặc tả API & Event](docs/api-specifications/api-reference.md)
- [Quy trình Sao lưu & Nâng cấp kho 500 tài liệu](docs/operations/upgrade-and-backup-runbook.md)
- [Báo cáo kiểm thử & Kịch bản demo](docs/reports/demo-and-test-report.md)
