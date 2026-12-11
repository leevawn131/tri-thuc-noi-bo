# Kiến trúc Hệ thống — KnowDesk AI

## 1. Tổng quan kiến trúc

**KnowDesk AI** được thiết kế theo mô hình **Monorepo + Microservices** gồm 1 ứng dụng Frontend, 9 dịch vụ Backend FastAPI độc lập nghiệp vụ, và 4 dịch vụ hạ tầng cốt lõi (cộng thêm Ollama làm LLM runtime).

```mermaid
flowchart LR
    User["Người dùng (Browser)"] --> FE["Frontend\nReact + Vite (:5173)"]
    FE --> GW["API Gateway\nFastAPI (:8000)"]

    subgraph CoreServices["Microservices Đồng bộ (REST)"]
        GW --> ID["Identity Service (:8001)"]
        GW --> DOC["Document Service (:8002)"]
        GW --> QA["AI/QA Service (:8007)"]
        GW --> CONV["Conversation Service (:8008)"]
    end

    subgraph AsyncAndAI["Xử lý Bất đồng bộ & RAG"]
        DOC -- "Publish event" --> MQ[("RabbitMQ (:5672)")]
        MQ -- "Consume event" --> PROC["Processing Service (:8003)"]
        PROC -- "Download / Update" --> DOC
        PROC -- "OCR (nếu scan/ảnh)" --> OCR["OCR Service (:8004)"]
        PROC -- "Chunks -> Vectors" --> EMB["Embedding Service (:8005)"]
        PROC -- "Upsert Vectors" --> RET["Retrieval Service (:8006)"]

        QA -- "Settings" --> ID
        QA -- "Query -> Vector" --> EMB
        QA -- "Search + RBAC Filter" --> RET
        QA -- "Chat Completion" --> LLM["Ollama Qwen (:11434/:11435)"]
        QA -- "Save Turn" --> CONV
        QA -- "Increment Citation" --> DOC
    end

    subgraph Storage["Hạ tầng Dữ liệu"]
        ID --> PG[("PostgreSQL 16 (:5432)")]
        DOC --> PG
        CONV --> PG
        DOC --> MINIO[("MinIO (:9000)")]
        RET --> QDRANT[("Qdrant (:6333)")]
    end
```

## 2. Trách nhiệm và Phân tách Dữ liệu giữa các Service

Mỗi microservice sở hữu riêng schema/kho lưu trữ của mình và không truy cập trực tiếp database của service khác:

| Thành phần | Port | Database / Storage sở hữu | Trách nhiệm |
|---|---|---|---|
| `frontend` | `5173` | `localStorage` (JWT) | Giao diện React + Vite theo thiết kế Stitch (`TriThức CSKH`), hỗ trợ Real API & Mock mode |
| `api-gateway` | `8000` | Không có DB | Điểm vào duy nhất từ Frontend, CORS, làm sạch header nhạy cảm, định tuyến REST, `/api/metrics`, `/health` |
| `identity-service` | `8001` | PostgreSQL schema `identity` | Đăng nhập, JWT, `bcrypt`, quản lý `users`, `roles`, `permissions`, `departments`, `system_settings` |
| `document-service` | `8002` | PostgreSQL schema `documents` + MinIO `knowdesk-documents` | Upload ≤25MB, lưu tệp gốc, quản lý metadata/sections/logs, phát sự kiện RabbitMQ |
| `processing-service` | `8003` | Không có DB (Worker) | Tiêu thụ RabbitMQ, trích xuất PDF/DOCX/TXT/XLSX, gọi OCR có điều kiện, làm sạch, chunking, gọi Embedding & Retrieval |
| `ocr-service` | `8004` | Không có DB | Tesseract (`vie+eng`) + `pdf2image` nhận dạng PDF scan và hình ảnh |
| `embedding-service` | `8005` | Cache volume ONNX | Sinh vector embedding cho chunks và câu hỏi (`fastembed` mặc định hoặc `ollama` `bge-m3`) |
| `retrieval-service` | `8006` | Qdrant collection `knowdesk_documents` | Tạo collection, upsert/xóa vector theo `document_id`, tìm kiếm ngữ nghĩa kèm lọc `access_scope` |
| `ai-qa-service` | `8007` | Không có DB | Điều phối RAG hoàn chỉnh: Embedding -> Retrieval (RBAC) -> Prompt -> Ollama Qwen -> Citation -> Lưu hội thoại |
| `conversation-service` | `8008` | PostgreSQL schema `conversations` | Lưu `conversations`, `messages`, `citations`, `feedback`, cô lập hội thoại theo `user_id` |

## 3. Lược đồ Cơ sở dữ liệu PostgreSQL

- **Schema `identity`:** `departments`, `roles`, `permissions`, `role_permissions`, `users`, `system_settings`, `schema_migrations`.
- **Schema `documents`:** `documents`, `document_sections`, `processing_logs`, `schema_migrations`.
- **Schema `conversations`:** `conversations`, `messages`, `citations`, `feedback`, `schema_migrations`.

## 4. Kết nối Ollama LLM Runtime

- **Mặc định khi máy host đã cài Ollama (khuyên dùng cho máy có GPU):** Host Ollama chạy tại `127.0.0.1:11434`. Script `scripts/dev-ollama-proxy.py` mở cổng `0.0.0.0:11435` để container `ai-qa-service` gọi qua `http://host.docker.internal:11435`.
- **Tùy chọn container hóa hoàn toàn:** Chạy `docker compose --profile ollama up -d` và đặt `OLLAMA_BASE_URL=http://ollama:11434` trong `.env`.
