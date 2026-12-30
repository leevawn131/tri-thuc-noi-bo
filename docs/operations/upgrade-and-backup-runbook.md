# Quy trình Sao lưu, Kiểm kê và Nâng cấp Chọn lọc Kho Tài liệu KnowDesk AI (v2)

> **NGUYÊN TẮC AN TOÀN TUYỆT ĐỐI:** Không chạy migration, `apply`, `rollback` hoặc khởi động lại `document-service` trên kho thật (`knowdesk_ai` / `knowdesk_documents_qwen3_4b`) khi chưa có sao lưu đã kiểm chứng, bản kế hoạch đã duyệt và phạm vi ID tường minh.

## 1. Sao lưu nhất quán trước khi duyệt nâng cấp

```bash
BACKUP_DIR="data/backups/$(date +%Y%m%d_%H%M%S)"
mkdir -p "$BACKUP_DIR"

# 1) PostgreSQL dump (chạy chỉ đọc, không khóa ghi lâu)
docker exec -t knowdesk-postgres pg_dump -U knowdesk -d knowdesk_ai -Fc > "$BACKUP_DIR/knowdesk_ai.dump"

# 2) Qdrant snapshot cho collection hiện hành
curl -sS -X POST "http://localhost:6333/collections/knowdesk_documents_qwen3_4b/snapshots" > "$BACKUP_DIR/qdrant_snapshot.json"

# 3) Sao lưu cấu hình (KHÔNG commit .env)
cp .env "$BACKUP_DIR/.env.bak"
cp docker-compose.yml "$BACKUP_DIR/docker-compose.yml.bak"

# 4) Sao lưu MinIO chỉ đọc
docker run --rm -v tri-thuc-noi-bo_minio_data:/src:ro -v "$(pwd)/$BACKUP_DIR:/dst" alpine tar -czf /dst/minio_data.tar.gz -C /src .

# 5) Lập backup_manifest.json có checksum thật cho --backup-manifest
sha256sum "$BACKUP_DIR/knowdesk_ai.dump" "$BACKUP_DIR/qdrant_snapshot.json" "$BACKUP_DIR/minio_data.tar.gz"
```

## 2. Lệnh kiểm kê & lập kế hoạch CHỈ ĐỌC (`--dry-run` mặc định)

```bash
# Đọc thông số kết nối từ .env trong shell con (không in secret)
set -a && source .env && set +a
.venv/bin/python scripts/knowledge_upgrade.py inventory --dry-run \
  --postgres-dsn "postgresql://${POSTGRES_USER}:${POSTGRES_PASSWORD}@localhost:${POSTGRES_PORT}/${POSTGRES_DB}" \
  --qdrant-host localhost --qdrant-port "${QDRANT_PORT}" \
  --qdrant-collection "${QDRANT_COLLECTION}" \
  --minio-endpoint "localhost:${MINIO_API_PORT}" \
  --minio-user "${MINIO_ROOT_USER}" --minio-password "${MINIO_ROOT_PASSWORD}" \
  --expected-embedding-provider "${EMBEDDING_PROVIDER}" \
  --expected-embedding-model "${OLLAMA_EMBEDDING_MODEL}" \
  --expected-doc-count 667
```

Báo cáo được xuất tại `data/upgrade-reports/` (ngoài Git) gồm 3 định dạng: `.json`, `.csv`, `.md` kèm `manifest_checksum`, `plan_checksum`, `protected_ids` và danh sách `unverified_components`.

## 3. Các quyết định chính (loại trừ lẫn nhau)
- `KEEP_AS_IS`: Đã đạt yêu cầu — 0 OCR, 0 embedding, 0 ghi vector, 0 ghi DB.
- `RELATIONS_ONLY`: Chỉ bổ sung đề xuất quan hệ (`PROPOSED`) vào `document_relations` (0 ghi vector).
- `STRUCTURE_ONLY`: Chỉ dựng cây cấu trúc logic `document_structure_nodes` từ chữ đã lưu (0 ghi vector).
- `METADATA_REVIEW_ONLY`: Đề xuất rà soát metadata nghi vấn, không ghi đè trường đã khóa.
- `PAYLOAD_ONLY`: Chỉ đồng bộ chọn lọc payload trên point Qdrant hiện có (giữ nguyên vector).
- `REEMBED_FROM_SECTIONS`: Tính lại vector từ `document_sections`, tái dùng vector tương thích, stage bản mới ẩn trước khi chuyển phiên bản (giữ nguyên bản cũ).
- `REEXTRACT_TEXT_ONLY`: Đọc lại tệp gốc từ MinIO (cần duyệt & `--allow-minio-download`).
- `OCR_REQUIRED`: Chỉ OCR đúng các trang lỗi font/scan (`OCR_PAGES:...`), không OCR lại trang tốt.
- `SKIP_ACTIVE_JOB`, `CONFLICT_OR_DUPLICATE`, `MISSING_SOURCE_MANUAL`, `NEEDS_REVIEW`: Giữ nguyên chờ xử lý thủ công.

## 4. Áp dụng lô nhỏ SAU KHI CHỦ KHO DUYỆT (Không chạy sẵn!)

```bash
# Lô pilot đầu tiên: TỐI ĐA 5 tài liệu thực sự cần thao tác
.venv/bin/python scripts/knowledge_upgrade.py apply \
  --apply \
  --plan-file "data/upgrade-reports/plan_<TIMESTAMP>.json" \
  --backup-manifest "data/backups/<BACKUP>/backup_manifest.json" \
  --confirm-env "<TEN_DB_DA_XAC_MINH>" \
  --doc-ids "<ID1,ID2,...>" \
  --pilot --max-docs 5 \
  --max-point-writes <NGAN_SACH_POINT> \
  --max-embed-chunks 0 --max-ocr-pages 0 --max-model-calls 0

# Tiếp tục (resume) sau khi kiểm tra kết quả lô pilot
.venv/bin/python scripts/knowledge_upgrade.py apply \
  --apply --resume --run-id "<RUN_ID>" \
  --plan-file "data/upgrade-reports/plan_<TIMESTAMP>.json" \
  --backup-manifest "data/backups/<BACKUP>/backup_manifest.json" \
  --confirm-env "<TEN_DB_DA_XAC_MINH>" \
  --allow-ids-file "<DUONG_DAN_ALLOWLIST>" \
  --max-docs 20 --max-point-writes <NGAN_SACH_POINT>

# Đối soát toàn vẹn tập ID gốc (bắt cả lỗi -1 + 1 hoán đổi ID)
.venv/bin/python scripts/knowledge_upgrade.py verify \
  --baseline-manifest "data/upgrade-reports/inventory_<TIMESTAMP>.json" \
  --postgres-dsn "..." --qdrant-host localhost --qdrant-port 6333 --qdrant-collection "..."

# Quay lui an toàn (KHÔNG khôi phục tài liệu REVOKED hay nới rộng access_scope)
.venv/bin/python scripts/knowledge_upgrade.py rollback \
  --apply --run-id "<RUN_ID>" --confirm-env "<TEN_DB_DA_XAC_MINH>" \
  --postgres-dsn "..." --qdrant-host localhost --qdrant-port 6333 --qdrant-collection "..."
```

## 5. Cờ tính năng & Đường quay về luồng cũ
Tất cả nằm trong `.env`:
- `ENABLE_LOGICAL_STRUCTURE=true|false`
- `ENABLE_DOCUMENT_RELATIONS=true|false`
- `ENABLE_HYBRID_LEXICAL_RAG=true|false`
- `ENABLE_CLAUSE_EFFECTIVE_RESOLVER=true|false`
- `ENABLE_STAGED_INDEX_CUTOVER=true|false`
- `AUTO_RETROFIT_LEGACY_STORE=false` (bắt buộc giữ `false` để không tự sửa kho cũ).

## 6. Điều kiện dừng ngay lập tức
- Tập ID quan sát lệch khỏi `protected_ids` hoặc xuất hiện ID ngoài kế hoạch.
- `mass_classification_circuit_breaker = true` (100% tài liệu bị xếp nhóm sửa).
- Bất kỳ vi phạm quyền truy cập, lẫn phiên bản vector active hoặc mất trích dẫn nào.
- Lỗi liên tiếp ≥ `--max-errors` hoặc vượt bất kỳ ngân sách tài nguyên nào.
