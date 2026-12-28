# Document Service

Quản lý metadata tài liệu, sections và log xử lý trong PostgreSQL (`documents.*`), lưu tệp gốc trong MinIO (`knowdesk-documents`), phát sự kiện xử lý qua RabbitMQ và đồng bộ xóa vector với `retrieval-service`.
