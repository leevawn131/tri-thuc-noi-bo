# Sao lưu và nâng cấp chọn lọc kho KnowDesk AI (CLI v3)

Các ví dụ sau dành cho **lượt triển khai được duyệt riêng**. Đóng băng upload, xử lý tài liệu và các tác vụ ghi khác trước khi lập baseline. Giữ nguyên trạng thái này đến khi đối soát xong. Dừng nếu có job chờ, job đang chạy hoặc không xác minh được trạng thái. Không khởi động lại backend để kiểm tra vì service có thể chạy migration khi khởi động.

## 1. Xác nhận đích và lập baseline chỉ đọc

Dùng Bash trong một phiên quản trị được cấp quyền. Xác nhận độc lập máy chủ, cổng, tên DB, collection, bucket, hàng đợi và môi trường sao lưu. Ví dụ dùng **một đích đã duyệt** xuyên suốt. Các biến kết nối và xác thực phải được cấp sẵn cho phiên, không ghi giá trị bí mật vào lệnh, Git hay báo cáo. Biến `UPGRADE_POSTGRES_DSN` phải trỏ đúng máy PostgreSQL sẽ sao lưu và đúng DB `POSTGRES_DB`. Sửa tên DB và collection theo biên bản duyệt nếu dùng một kho thử riêng.

```bash
set -euo pipefail
umask 077
: "${UPGRADE_POSTGRES_DSN:?}" "${POSTGRES_DB:?}" "${QDRANT_COLLECTION:?}"
: "${MINIO_ROOT_USER:?}" "${MINIO_ROOT_PASSWORD:?}" "${RABBITMQ_DEFAULT_USER:?}" "${RABBITMQ_DEFAULT_PASS:?}"
export UPGRADE_POSTGRES_DSN MINIO_ROOT_USER MINIO_ROOT_PASSWORD RABBITMQ_DEFAULT_USER RABBITMQ_DEFAULT_PASS
: "${PG_CONTAINER:?}" "${POSTGRES_USER:?}" "${MINIO_VOLUME:?}"
[[ "$POSTGRES_DB" == knowdesk_ai && "$QDRANT_COLLECTION" == knowdesk_documents_qwen3_4b ]] || exit 1
BACKUP_DIR="${BACKUP_ROOT:?}/$(date +%Y%m%d_%H%M%S)"
mkdir -p "$BACKUP_DIR"
QDRANT_URL="http://${QDRANT_HOST:?}:${QDRANT_PORT:?}"
cli=(.venv/bin/python scripts/knowledge_upgrade.py)
common=(
  --qdrant-host "$QDRANT_HOST" --qdrant-port "$QDRANT_PORT"
  --qdrant-collection "$QDRANT_COLLECTION"
  --minio-endpoint "${MINIO_ENDPOINT:?}"
  --rabbitmq-mgmt-url "${RABBITMQ_MGMT_URL:?}" --rabbitmq-queue "${RABBITMQ_QUEUE_DOCUMENT_PROCESSING:?}"
  --expected-doc-count 667 --scan-structure --scan-relations
  --report-dir "$BACKUP_DIR/reports"
)
"${cli[@]}" inventory "${common[@]}" --dry-run
```

`MINIO_ENDPOINT` có dạng `host:port`, thêm `--minio-secure` vào `common` nếu dùng TLS. RabbitMQ dùng API quản trị cho vhost `/`. Với Qdrant, ví dụ dùng HTTP trên mạng nội bộ đã duyệt. Không suy ra tên collection từ tên model.

Giữ nguyên file JSON ở đường dẫn `json_report` làm `BASELINE`. Kiểm tra `target`, 667 ID phân biệt, đủ item, file MinIO, số point từng ID, không có point mồ côi, không có `unverified_components`, cả hai bộ đếm RabbitMQ bằng 0. `inventory` cho phép xuất báo cáo chẩn đoán thiếu thành phần. Mã 0 của lệnh này chỉ xác nhận xuất được báo cáo. `verify` cần baseline hợp lệ và trả mã 2 nếu không thể đối soát.

Mỗi item trong baseline và plan bắt buộc phải có đủ 4 trường băm `document_code_hash`, `issued_date_hash`, `effective_from_hash` và `effective_to_hash`, kể cả khi trường gốc là `NULL` (thiếu cột SQL hoặc thiếu bằng chứng băm không bao giờ được xem là `NULL` hợp lệ). Nếu báo cáo/kế hoạch cũ thiếu bất kỳ trường nào trong 4 trường này, cần lập lại baseline và plan trong lượt triển khai được duyệt riêng. Không bổ sung hash thủ công. `verify` và bước kiểm tra trước khi ghi đối chiếu cả 4 trường trên toàn bộ tập ID, kể cả tài liệu ngoài lô và tài liệu không tăng phiên bản. Không thể miễn kiểm tra 4 trường này qua `--allowed-changes-file`.

## 2. Sao lưu và diễn tập khôi phục cô lập

Lưu baseline và báo cáo ngoài Git, giới hạn quyền đọc. Trước khi sao lưu, lập danh sách từng object gốc gồm bucket, key, kích thước và SHA-256 bằng cách đọc luồng object qua MinIO trong phiên đã được duyệt. Bảo quản danh sách riêng với quyền hạn chế. CLI kiểm kê chỉ gọi `stat_object`. ETag multipart không phải SHA-256.

```bash
# Không cấp TTY cho dump nhị phân. PG_CONTAINER phải phục vụ chính DB trong DSN.
docker exec -i "$PG_CONTAINER" pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc > "$BACKUP_DIR/db.dump"
SNAP_NAME=$(curl -fsS -X POST "$QDRANT_URL/collections/$QDRANT_COLLECTION/snapshots" \
  | python3 -c "import json,sys; print(json.load(sys.stdin)['result']['name'])")
curl -fsS "$QDRANT_URL/collections/$QDRANT_COLLECTION/snapshots/$SNAP_NAME" -o "$BACKUP_DIR/points.snapshot"
# Dùng đường dẫn tuyệt đối cho BACKUP_ROOT, xác nhận đúng volume trước khi mount chỉ đọc.
docker run --rm -v "$MINIO_VOLUME:/src:ro" -v "$BACKUP_DIR:/dst" alpine \
  tar -czf /dst/minio_data.tar.gz -C /src .
sha256sum "$BACKUP_DIR/db.dump" "$BACKUP_DIR/points.snapshot" "$BACKUP_DIR/minio_data.tar.gz" > "$BACKUP_DIR/SHA256SUMS"
sha256sum -c "$BACKUP_DIR/SHA256SUMS"
```

1. Tách hẳn mạng, container, DB, collection và volume khôi phục. Dùng DB mới trống với `pg_restore --exit-on-error`. Nạp file `.snapshot` nhị phân vào Qdrant thử. Phản hồi JSON tạo snapshot chỉ chứa metadata.
2. Giải nén bản sao MinIO vào **volume trống của máy thử**. Khởi động MinIO thử tương thích, kiểm tra danh sách bucket/key qua API. Với từng ID trong baseline, lấy object tương ứng trên bản khôi phục, đọc hết luồng, tính lại SHA-256 và đếm byte. So từng cặp với danh sách gốc, phát hiện thiếu, thừa hoặc đổi key. Không chỉ kiểm tra file tar, ETag hoặc số lượng object.
3. So sánh ID, hash đoạn, quyền, phiên bản và danh sách point của bản khôi phục với baseline. Tách cấu hình thử khỏi `common`. Dừng nếu có sai lệch hoặc file không mở được. Sao lưu cấu hình riêng theo quy trình quản lý bí mật.
4. Chỉ khi diễn tập đạt, lập `$BACKUP_DIR/backup_manifest.json` với `restore_verified` bằng `true`, thời gian xác nhận và mảng `files`. Mỗi phần tử phải có `kind`, `path` tuyệt đối và `sha256` đúng của file. Ba loại bắt buộc là `postgres_dump`, `qdrant_snapshot`, `minio_backup`.

## 3. Lập kế hoạch mới trên đúng commit

```bash
"${cli[@]}" verify "${common[@]}" --baseline-manifest "${BASELINE:?}"
"${cli[@]}" plan "${common[@]}" --dry-run
```

Dùng đúng `json_report` mới của `plan` làm `PLAN`. Không tái sử dụng hai kế hoạch từ `d982e59` hoặc kế hoạch v2. Kiểm tra commit, schema cần thiết, đích, checksum và từng tác vụ con. Nếu cần migration, dừng để xin duyệt riêng rồi lập lại baseline và plan. `plan` bị khóa trả mã 2 và ghi `apply_block_reasons`. Không chỉnh tay JSON.

- `KEEP_AS_IS`: Đã đạt yêu cầu — 0 OCR, 0 embedding, 0 ghi vector, 0 ghi DB.
- `RELATIONS_ONLY`: Chỉ bổ sung đề xuất quan hệ (`PROPOSED`) vào `document_relations` (0 ghi vector).
- `STRUCTURE_ONLY`: Chỉ dựng cây cấu trúc logic `document_structure_nodes` từ chữ đã lưu (0 ghi vector).
- `METADATA_REVIEW_ONLY`: Đề xuất rà soát metadata nghi vấn, không ghi đè trường đã khóa.
- `PAYLOAD_ONLY`: Chỉ đồng bộ chọn lọc payload trên point Qdrant hiện có (giữ nguyên vector).
- `REEMBED_FROM_SECTIONS`: Tính lại vector từ `document_sections`, tái dùng vector tương thích, stage bản mới ẩn trước khi chuyển phiên bản (giữ nguyên bản cũ).
- `REEXTRACT_TEXT_ONLY`: Đọc lại tệp gốc từ MinIO (cần duyệt & `--allow-minio-download`).
- `OCR_REQUIRED`: Chỉ OCR đúng các trang lỗi font/scan (`OCR_PAGES:...`), không OCR lại trang tốt.
- `SKIP_ACTIVE_JOB`, `CONFLICT_OR_DUPLICATE`, `MISSING_SOURCE_MANUAL`, `NEEDS_REVIEW`: Giữ nguyên chờ xử lý thủ công.

## 4. Pilot sau khi duyệt

Chọn tối đa **5 ID** trong `IDS` (phân cách bằng dấu phẩy). Chỉ duyệt `STRUCTURE_ONLY` và `RELATIONS_ONLY`, kể cả tác vụ con. Ngân sách OCR, embedding, gọi model và ghi Qdrant đều bằng 0. Không dùng `--allowed-changes-file` cho đợt này. Lưu `RUN_ID` duy nhất cùng manifest và kết quả.

```bash
pilot=(
  "${common[@]}" --apply --confirm-env "$POSTGRES_DB"
  --run-id "${RUN_ID:?}" --doc-ids "${IDS:?}" --pilot --max-docs 5
  --plan-file "${PLAN:?}" --backup-manifest "$BACKUP_DIR/backup_manifest.json"
  --max-ocr-pages 0 --max-embed-chunks 0 --max-model-calls 0 --max-point-writes 0
)
"${cli[@]}" apply "${pilot[@]}"
"${cli[@]}" verify "${common[@]}" --baseline-manifest "$BASELINE"
```

Trước lần ghi đầu, CLI kiểm kê lại cả kho. Vẫn cần giữ kho đứng yên vì các dịch vụ không dùng chung một giao dịch. Đối chiếu `spent`, kết quả từng ID, nguồn trích dẫn và quyền truy xuất. Chỉ mở lại luồng ghi sau khi `verify` trả mã 0 và không còn lỗi cần xử lý. Với tác vụ khác đã duyệt, `--allowed-changes-file` nhận JSON ánh xạ từng ID sang danh sách trường được thay đổi. Không miễn kiểm tra tập ID hoặc point mồ côi.

Nếu gián đoạn, kiểm tra checkpoint, chỉ tiếp tục khi xác định được chi phí đã dùng. Giữ nguyên run, plan, allowlist và giới hạn. Chạy thay cho lần `apply` đầu, sau đó đối soát lại.

```bash
"${cli[@]}" apply "${pilot[@]}" --resume
"${cli[@]}" verify "${common[@]}" --baseline-manifest "$BASELINE"
```

Quay lui là thao tác riêng cần duyệt. Xác nhận lại cùng đích và các ID của run, giữ quyền đã thu hồi. Sau khi quay lui, đối soát lại file, quan hệ được giữ và dữ liệu gốc.

```bash
"${cli[@]}" rollback "${common[@]}" --apply --run-id "$RUN_ID" --confirm-env "$POSTGRES_DB" --doc-ids "$IDS"
"${cli[@]}" verify "${common[@]}" --baseline-manifest "$BASELINE"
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
