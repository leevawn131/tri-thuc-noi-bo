# KnowDesk AI

Hệ thống quản lý và hỏi đáp tri thức nội bộ ứng dụng AI (RAG & Microservices Architecture).

## Cấu trúc thư mục

```text
knowdesk-ai/
├── frontend/
│   ├── public/
│   ├── src/
│   │   ├── assets/
│   │   ├── components/
│   │   ├── layouts/
│   │   ├── pages/
│   │   │   ├── auth/
│   │   │   ├── dashboard/
│   │   │   ├── documents/
│   │   │   ├── chat/
│   │   │   └── users/
│   │   ├── services/
│   │   ├── hooks/
│   │   ├── contexts/
│   │   ├── routes/
│   │   └── App.jsx
│   ├── package.json
│   └── Dockerfile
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
│   ├── postgres/
│   ├── qdrant/
│   ├── rabbitmq/
│   ├── minio/
│   └── ollama/
├── docs/
│   ├── requirements/
│   ├── architecture/
│   ├── uml/
│   ├── api-specifications/
│   └── reports/
├── scripts/
├── tests/
├── .env.example
├── docker-compose.yml
├── .gitignore
└── README.md
```

## Tổng quan các thành phần

### Frontend (`frontend/`)
Giao diện người dùng React phục vụ đăng nhập, bảng điều khiển, quản lý tài liệu, hỏi đáp AI và quản trị người dùng.

### Backend Microservices (`backend/`)
| Service | Vai trò |
| --- | --- |
| `api-gateway` | Điểm vào duy nhất, định tuyến request, xác thực và giới hạn tốc độ |
| `identity-service` | Quản lý tài khoản, xác thực (JWT) và phân quyền (RBAC) |
| `document-service` | Quản lý metadata tài liệu và lưu trữ tệp qua MinIO |
| `processing-service` | Điều phối tiền xử lý, tách văn bản và chunking tài liệu |
| `ocr-service` | Trích xuất văn bản từ tài liệu scan / hình ảnh |
| `embedding-service` | Tạo vector embedding từ các đoạn văn bản (chunks) |
| `retrieval-service` | Tìm kiếm ngữ nghĩa (vector search) và truy xuất ngữ cảnh từ Qdrant |
| `ai-qa-service` | Sinh câu trả lời RAG dựa trên ngữ cảnh truy xuất và LLM (Ollama) |
| `conversation-service` | Lưu trữ và quản lý lịch sử hội thoại hỏi đáp |

### Hạ tầng (`infrastructure/`)
- **PostgreSQL**: Cơ sở dữ liệu quan hệ lưu thông tin người dùng, tài liệu, hội thoại.
- **Qdrant**: Vector database lưu và tìm kiếm embedding.
- **RabbitMQ**: Message broker xử lý bất đồng bộ pipeline nạp tài liệu.
- **MinIO**: Object storage lưu trữ tệp tài liệu gốc.
- **Ollama**: Runtime chạy mô hình LLM và embedding nội bộ.

## Khởi chạy nhanh (Infrastructure)

1. Tạo tệp biến môi trường từ mẫu:
   ```bash
   cp .env.example .env
   ```
2. Khởi chạy các dịch vụ hạ tầng bằng Docker Compose:
   ```bash
   docker compose up -d
   ```

## Tài liệu & Kiểm thử
- Tài liệu dự án (yêu cầu, kiến trúc, UML, đặc tả API, báo cáo) nằm trong `docs/`.
- Script tự động hóa và tiện ích nằm trong `scripts/`.
- Bộ kiểm thử tích hợp / end-to-end nằm trong `tests/`.
