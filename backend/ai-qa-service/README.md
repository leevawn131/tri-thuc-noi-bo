# AI/QA Service

Dịch vụ điều phối pipeline RAG thực tế: lấy cấu hình AI -> tạo embedding câu hỏi -> truy xuất chunks theo quyền truy cập từ Qdrant -> xây dựng prompt tiếng Việt có căn cứ -> gọi Ollama (`qwen2.5:3b`) -> gắn nguồn trích dẫn -> lưu hội thoại qua Conversation Service.
