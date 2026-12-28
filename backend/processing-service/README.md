# Processing Service

Worker tiêu thụ sự kiện từ RabbitMQ (`document.processing`) để thực hiện pipeline: tải tệp gốc từ Document Service (MinIO) -> trích xuất văn bản PDF/DOCX/TXT/XLSX -> gọi OCR Service có điều kiện -> làm sạch & chunking ngữ nghĩa -> gọi Embedding Service -> lập chỉ mục Qdrant qua Retrieval Service -> cập nhật trạng thái & log.
