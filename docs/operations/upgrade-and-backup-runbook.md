# Quy trình Sao lưu, Kiểm kê và Nâng cấp Kho 500 Tài liệu KnowDesk AI

> **NGUYÊN TẮC AN TOÀN:** Không chạy bất kỳ lệnh ghi (`--apply`, `up`, migration, `rollback`) lên kho thật khi chưa hoàn tất sao lưu, kiểm kê chỉ đọc và xác nhận của quản trị viên.

## 1. Sao lưu nhất quán trước khi nâng cấp (Lệnh để bạn tự chạy khi sẵn sàng)

```bash
# Tạo thư mục sao lưu ngoài Git
BACKUP_DIR="data/backups/$(date +%Y%m%d_%H%M%S)"
mkdir -p "$BACKUP_DIR"

# 1) Sao lưu PostgreSQL (chạy trên container knowdesk-postgres đang mở)
docker exec -t knowdesk-postgres pg_dump -U knowdesk -d knowdesk_ai -Fc > "$BACKUP_DIR/knowdesk_ai.dump"

# 2) Tạo snapshot Qdrant cho collection hiện hành
curl -sS -X POST "http://localhost:6333/collections/knowdesk_documents/snapshots" > "$BACKUP_DIR/qdrant_snapshot.json"

# 3) Sao lưu cấu hình (KHÔNG commit file .env)
cp .env "$BACKUP_DIR/.env.bak"
cp docker-compose.yml "$BACKUP_DIR/docker-compose.yml.bak"

# 4) Sao lưu MinIO (ví dụ dùng mc hoặc tarball volume chỉ đọc)
docker run --rm -v tri-thuc-noi-bo_minio_data:/src:ro -v "$(pwd)/$BACKUP_DIR:/dst" alpine tar -czf /dst/minio_data.tar.gz -C /src .
```

### Kiểm tra dung lượng đĩa trước khi nâng cấp song song
- Dung lượng trống đo hiện tại: **`31 GB`** (ổ `/` dùng `94%`).
- Ước tính cần thêm khi sao lưu + tạo bản chỉ mục song song cho ~500 tệp:
  - PostgreSQL dump: `~0.1 GB`
  - Qdrant snapshot / collection song song: `~1.2 – 2.0 GB`
  - MinIO tarball: `~3.0 GB`
  - **Tổng đề xuất trống tối thiểu:** `~6 – 8 GB` (hiện đủ, nhưng nên dọn image/cache cũ không dùng nếu tải thêm tài liệu lớn).

## 2. Lệnh kiểm kê CHỈ ĐỌC (100% không ghi DB/Qdrant/MinIO/RabbitMQ)

```bash
# Chạy sau khi bạn chủ động bật postgres & qdrant của kho thật (KHÔNG tự động chạy migration vì không bật document-service)
.venv/bin/python scripts/knowledge_upgrade.py inventory \
  --dry-run \
  --postgres-dsn "postgresql://knowdesk:<MAT_KHAU>@localhost:5432/knowdesk_ai" \
  --qdrant-host localhost \
  --qdrant-port 6333 \
  --qdrant-collection knowdesk_documents \
  --minio-endpoint localhost:9000 \
  --minio-user "<MINIO_USER>" \
  --minio-password "<MINIO_PASSWORD>" \
  --rabbitmq-mgmt-url "http://localhost:15672" \
  --expected-embedding-provider fastembed \
  --expected-embedding-model sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2
```

Báo cáo được lưu tại `data/upgrade-reports/inventory_<timestamp>.json` và `.csv` (đã lược bỏ nội dung văn bản thật và không đưa vào Git).

## 3. Lập kế hoạch nâng cấp (chỉ đọc)

```bash
.venv/bin/python scripts/knowledge_upgrade.py plan \
  --dry-run \
  --postgres-dsn "postgresql://knowdesk:<MAT_KHAU>@localhost:5432/knowdesk_ai" \
  --qdrant-host localhost \
  --qdrant-port 6333 \
  --qdrant-collection knowdesk_documents \
  --expected-embedding-provider fastembed \
  --expected-embedding-model sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2
```

Các nhóm hành động chính loại trừ lẫn nhau:
- `KEEP_AS_IS`: giữ nguyên, không gọi OCR hay embedding.
- `PAYLOAD_ONLY`: chỉ cập nhật chọn lọc payload quyền/ngày/nguồn/workflow trên Qdrant (`set_payload`), giữ nguyên vector.
- `METADATA_REVIEW_ONLY`: đánh dấu `NEEDS_REVIEW` cho văn bản có khoảng ngày nghi vấn.
- `REEMBED_FROM_SECTIONS`: tính lại vector từ `document_sections` (không tải MinIO, không OCR lại).
- `REEXTRACT_TEXT_ONLY`: đọc lại tệp gốc từ MinIO (ưu tiên text layer, ví dụ XLSX thiếu dòng thật).
- `OCR_REQUIRED`: chỉ OCR lại đúng tệp/trang lỗi font hoặc chưa có chữ.
- `MISSING_SOURCE_MANUAL`: mất file gốc MinIO — giữ nguyên sections/vector hợp lệ, khôi phục backup trước.
- `SKIP_ACTIVE_JOB`: đang xử lý dở — bỏ qua để tránh xung đột.
- `CONFLICT_OR_DUPLICATE`: trùng `content_hash` hoặc đảo ngược ngày hiệu lực — chờ đối soát.

## 4. Quy trình áp dụng (CHỈ CHẠY SAU KHI XÁC NHẬN KẾ HOẠCH & SAO LƯU)

### Bước A — Thử nghiệm lô pilot 5–10 tài liệu
```bash
.venv/bin/python scripts/knowledge_upgrade.py apply \
  --apply \
  --plan-file "data/upgrade-reports/plan_<timestamp>.json" \
  --backup-verified \
  --confirm-env knowdesk_ai \
  --run-id pilot-001 \
  --limit 10 \
  --max-errors 2
```

### Bước B — Kiểm tra kết quả & tiếp tục từng lô 20–30
```bash
.venv/bin/python scripts/knowledge_upgrade.py verify \
  --postgres-dsn "postgresql://knowdesk:<MAT_KHAU>@localhost:5432/knowdesk_ai" \
  --qdrant-host localhost --qdrant-port 6333 --qdrant-collection knowdesk_documents

# Tiếp tục cùng run-id sau khi tạm dừng
.venv/bin/python scripts/knowledge_upgrade.py apply \
  --apply \
  --plan-file "data/upgrade-reports/plan_<timestamp>.json" \
  --backup-verified \
  --confirm-env knowdesk_ai \
  --run-id pilot-001 \
  --resume \
  --limit 30
```

### Bước C — Quay lui an toàn (rollback)
```bash
.venv/bin/python scripts/knowledge_upgrade.py rollback \
  --apply \
  --run-id pilot-001 \
  --confirm-env knowdesk_ai \
  --postgres-dsn "postgresql://knowdesk:<MAT_KHAU>@localhost:5432/knowdesk_ai" \
  --qdrant-host localhost --qdrant-port 6333 --qdrant-collection knowdesk_documents
```
> **Lưu ý bảo mật:** Lệnh `rollback` luôn giữ nguyên `workflow_status='REVOKED'` và `access_scope` hiện tại — tuyệt đối không khôi phục quyền hoặc văn bản đã bị thu hồi.

## 5. Điều kiện dừng ngay lập tức
Dừng quá trình nếu xuất hiện bất kỳ dấu hiệu nào sau:
- Số đoạn (`section_count`) giảm đột ngột hoặc mất phần sửa tay (`manual_locked_fields`).
- Truy vấn mẫu của nhân viên trả về tài liệu ngoài phạm vi đơn vị.
- Ngày hiệu lực quan trọng đổi sai so với bản gốc.
- Tỷ lệ lỗi vượt 5% hoặc ≥ 2 lỗi liên tiếp trong lô pilot.

## 6. Ghi chú giấy phép mô hình Ollama
- `qwen2.5:3b` (cấu hình mặc định đồ án) chịu **Qwen Research License**. Khi triển khai thương mại (`DEPLOYMENT_LICENSE_MODE=commercial`), AI/QA sẽ từ chối khởi chạy trừ khi bạn đổi sang mô hình Apache 2.0 (ví dụ `qwen2.5:7b` khi máy đủ RAM/VRAM) hoặc đặt `ALLOW_NON_COMMERCIAL_MODELS=true`.
- Hệ thống dùng so khớp tag chính xác (`qwen2.5:7b` sẽ **không** nhận nhầm `qwen2.5:3b`).
