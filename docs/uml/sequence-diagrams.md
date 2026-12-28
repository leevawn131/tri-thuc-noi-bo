# Biểu đồ Tuần tự (Sequence Diagrams) — KnowDesk AI

## 1. Luồng Upload, OCR có điều kiện, Chunking & Indexing

```mermaid
sequenceDiagram
    actor Admin as Admin / Quản lý tri thức
    participant FE as Frontend
    participant GW as API Gateway
    participant DOC as Document Service
    participant MINIO as MinIO
    participant PG as PostgreSQL
    participant MQ as RabbitMQ
    participant PROC as Processing Service
    participant OCR as OCR Service
    participant EMB as Embedding Service
    participant RET as Retrieval Service
    participant QD as Qdrant

    Admin->>FE: Chọn file + danh mục + phạm vi (ALL/CSKH/ADMIN_ONLY)
    FE->>GW: POST /api/documents/upload (JWT + multipart)
    GW->>DOC: Chuyển tiếp request + JWT
    DOC->>DOC: Kiểm tra quyền, định dạng & dung lượng <= 50MB
    DOC->>MINIO: Lưu tệp gốc
    DOC->>PG: Lưu metadata (status=PENDING) & log UPLOAD
    DOC->>MQ: Publish {document_id, mode="full"}
    DOC-->>FE: 201 Created (PENDING)

    MQ->>PROC: Consume event
    PROC->>DOC: PUT /internal/documents/{id}/processing-result (PROCESSING)
    PROC->>DOC: GET /internal/documents/{id}/download
    DOC->>MINIO: Đọc tệp gốc
    DOC-->>PROC: Bytes tệp

    alt File ảnh hoặc PDF scan / needs_ocr=true
        PROC->>OCR: POST /internal/ocr/extract
        OCR-->>PROC: Văn bản theo từng trang (vie+eng)
    else PDF text / DOCX / TXT / XLSX
        PROC->>PROC: Trích xuất trực tiếp bằng parser
    end

    PROC->>PROC: Làm sạch & chia đoạn ngữ nghĩa (Chunking)
    PROC->>EMB: POST /internal/embed (texts)
    EMB-->>PROC: Vectors
    PROC->>RET: POST /internal/index (document_id, access_scope, chunks + vectors)
    RET->>QD: Xóa điểm cũ của document_id & Upsert điểm mới
    RET-->>PROC: indexed_chunks
    PROC->>DOC: PUT /internal/documents/{id}/processing-result (INDEXED + sections + logs)
```

## 2. Luồng Hỏi đáp RAG có kiểm tra phân quyền (RBAC)

```mermaid
sequenceDiagram
    actor User as Nhân viên / Admin
    participant FE as Frontend
    participant GW as API Gateway
    participant QA as AI/QA Service
    participant ID as Identity Service
    participant EMB as Embedding Service
    participant RET as Retrieval Service
    participant QD as Qdrant
    participant LLM as Ollama (Qwen)
    participant CONV as Conversation Service
    participant DOC as Document Service

    User->>FE: Nhập câu hỏi và gửi
    FE->>GW: POST /api/qa/ask (JWT + question)
    GW->>QA: Chuyển tiếp + Bearer JWT
    QA->>QA: Xác thực JWT -> lấy user_id, role, department
    QA->>ID: GET /internal/settings
    ID-->>QA: strictness, tone, alwaysShowCitations
    QA->>EMB: POST /internal/embed (question, input_type="query")
    EMB-->>QA: query_vector
    QA->>RET: POST /internal/search (query_vector, user_role, user_department)
    RET->>RET: Tính allowed_scopes từ role & department
    RET->>QD: query_points với Filter(access_scope IN allowed_scopes)
    QD-->>RET: Chunks phù hợp trong phạm vi quyền
    RET-->>QA: Danh sách chunks + metadata nguồn

    alt Không có chunks phù hợp
        QA->>QA: Tạo câu trả lời từ chối suy đoán (grounded=false, citations=[])
    else Có chunks phù hợp
        QA->>LLM: POST /api/chat (Context + Prompt tiếng Việt chống bịa đặt)
        LLM-->>QA: Câu trả lời hoặc KHONG_DU_THONG_TIN
        opt Câu trả lời có căn cứ
            QA->>DOC: POST /internal/documents/{id}/increment-citation
        end
    end

    QA->>CONV: POST /internal/conversations/turn
    CONV-->>QA: conversationId, userMessage, assistantMessage
    QA-->>GW: 200 OK (AskResponse)
    GW-->>FE: Hiển thị câu trả lời & nguồn trích dẫn
```
