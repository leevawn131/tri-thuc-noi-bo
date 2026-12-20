from typing import Any
from psycopg_pool import ConnectionPool

_UNSET = object()

DOCUMENT_SELECT_COLUMNS = """
    d.id::text AS id,
    d.title,
    d.original_filename,
    d.category,
    d.document_code,
    d.document_type,
    d.summary,
    d.issuing_body,
    d.issued_date,
    d.effective_from,
    d.effective_to,
    d.validity_note,
    d.signer,
    d.recipients,
    d.access_scope,
    d.status,
    d.source,
    d.mime_type,
    d.file_size_bytes,
    d.minio_bucket,
    d.minio_object_key,
    d.needs_ocr,
    d.ocr_used,
    d.citation_count,
    d.error_message,
    d.uploaded_by::text AS uploaded_by,
    d.created_at,
    d.updated_at,
    (SELECT COUNT(*)::int FROM documents.document_sections s WHERE s.document_id = d.id) AS section_count,
    (
        SELECT LEFT(s.content, 200)
        FROM documents.document_sections s
        WHERE s.document_id = d.id
        ORDER BY s.section_order ASC
        LIMIT 1
    ) AS content_preview
"""

_META_UPDATE_COLUMNS = (
    "title",
    "category",
    "document_code",
    "document_type",
    "summary",
    "issuing_body",
    "issued_date",
    "effective_from",
    "effective_to",
    "validity_note",
    "signer",
    "recipients",
)


class DocumentRepository:
    def __init__(self, pool: ConnectionPool):
        self.pool = pool

    def list_documents(
        self,
        *,
        allowed_scopes: list[str],
        search: str | None = None,
        category: str | None = None,
        document_type: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses = ["d.access_scope = ANY(%s)"]
        params: list[Any] = [allowed_scopes]

        if search and search.strip():
            pattern = f"%{search.strip()}%"
            clauses.append(
                "(d.title ILIKE %s OR COALESCE(d.document_code, '') ILIKE %s "
                "OR d.document_type ILIKE %s OR COALESCE(d.summary, '') ILIKE %s "
                "OR COALESCE(d.issuing_body, '') ILIKE %s OR COALESCE(d.signer, '') ILIKE %s "
                "OR COALESCE(d.recipients, '') ILIKE %s OR COALESCE(d.validity_note, '') ILIKE %s)"
            )
            params.extend([pattern] * 8)
        effective_type = document_type or category
        if effective_type and effective_type != "Tất cả":
            clauses.append("(d.document_type = %s OR d.category = %s)")
            params.extend([effective_type, effective_type])
        if status:
            clauses.append("d.status = %s")
            params.append(status)

        sql = f"""
            SELECT {DOCUMENT_SELECT_COLUMNS}
            FROM documents.documents d
            WHERE {' AND '.join(clauses)}
            ORDER BY d.updated_at DESC, d.created_at DESC
        """
        with self.pool.connection() as conn:
            return conn.execute(sql, tuple(params)).fetchall()

    def get_document(self, doc_id: str) -> dict[str, Any] | None:
        with self.pool.connection() as conn:
            return conn.execute(
                f"""
                SELECT {DOCUMENT_SELECT_COLUMNS}
                FROM documents.documents d
                WHERE d.id::text = %s
                """,
                (doc_id,),
            ).fetchone()

    def get_sections(self, doc_id: str) -> list[dict[str, Any]]:
        with self.pool.connection() as conn:
            return conn.execute(
                """
                SELECT
                    id::text AS id,
                    location,
                    heading,
                    content
                FROM documents.document_sections
                WHERE document_id::text = %s
                ORDER BY section_order ASC
                """,
                (doc_id,),
            ).fetchall()

    def get_logs(self, doc_id: str, limit: int = 20) -> list[dict[str, Any]]:
        with self.pool.connection() as conn:
            return conn.execute(
                """
                SELECT
                    id::text AS id,
                    stage,
                    status,
                    message,
                    created_at
                FROM documents.processing_logs
                WHERE document_id::text = %s
                ORDER BY created_at DESC
                LIMIT %s
                """,
                (doc_id, limit),
            ).fetchall()

    def create_document(
        self,
        *,
        doc_id: str,
        title: str,
        original_filename: str,
        category: str,
        document_type: str = "Chưa phân loại",
        document_code: str | None = None,
        summary: str | None = None,
        issuing_body: str | None = None,
        issued_date: Any = None,
        effective_from: Any = None,
        effective_to: Any = None,
        validity_note: str | None = None,
        signer: str | None = None,
        recipients: str | None = None,
        access_scope: str,
        source: str,
        mime_type: str,
        file_size_bytes: int,
        minio_bucket: str,
        minio_object_key: str,
        needs_ocr: bool,
        uploaded_by: str,
    ) -> dict[str, Any]:
        with self.pool.connection() as conn:
            conn.execute(
                """
                INSERT INTO documents.documents (
                    id, title, original_filename, category, document_type,
                    document_code, summary, issuing_body, issued_date,
                    effective_from, effective_to, validity_note, signer, recipients,
                    access_scope, status, source, mime_type, file_size_bytes,
                    minio_bucket, minio_object_key, needs_ocr, uploaded_by
                )
                VALUES (
                    %s::uuid, %s, %s, %s, %s,
                    %s, %s, %s, %s,
                    %s, %s, %s, %s, %s,
                    %s, 'PENDING', %s, %s, %s,
                    %s, %s, %s, %s::uuid
                )
                """,
                (
                    doc_id,
                    title,
                    original_filename,
                    category,
                    document_type,
                    document_code,
                    summary,
                    issuing_body,
                    issued_date,
                    effective_from,
                    effective_to,
                    validity_note,
                    signer,
                    recipients,
                    access_scope,
                    source,
                    mime_type,
                    file_size_bytes,
                    minio_bucket,
                    minio_object_key,
                    needs_ocr,
                    uploaded_by,
                ),
            )
            conn.execute(
                """
                INSERT INTO documents.processing_logs (document_id, stage, status, message)
                VALUES (%s::uuid, 'UPLOAD', 'COMPLETED', %s)
                """,
                (doc_id, f"Đã tải lên tệp {original_filename} ({file_size_bytes} bytes)."),
            )
            conn.commit()
        created = self.get_document(doc_id)
        assert created is not None
        return created

    def update_document_and_sections(
        self,
        doc_id: str,
        *,
        access_scope: Any = _UNSET,
        sections: list[dict[str, str]] | None = None,
        new_status: str = "PROCESSING",
        **metadata_fields: Any,
    ) -> dict[str, Any] | None:
        fields = ["status = %s", "error_message = NULL", "updated_at = NOW()"]
        params: list[Any] = [new_status]

        if access_scope is not _UNSET and access_scope is not None:
            fields.append("access_scope = %s")
            params.append(access_scope)
        for col in _META_UPDATE_COLUMNS:
            val = metadata_fields.get(col, _UNSET)
            if val is not _UNSET:
                fields.append(f"{col} = %s")
                params.append(val)

        params.append(doc_id)
        with self.pool.connection() as conn:
            row = conn.execute(
                f"UPDATE documents.documents SET {', '.join(fields)} WHERE id::text = %s RETURNING id::text AS id",
                tuple(params),
            ).fetchone()
            if not row:
                conn.rollback()
                return None

            if sections is not None:
                conn.execute(
                    "DELETE FROM documents.document_sections WHERE document_id::text = %s",
                    (doc_id,),
                )
                for idx, sec in enumerate(sections, start=1):
                    conn.execute(
                        """
                        INSERT INTO documents.document_sections (
                            document_id, section_order, location, heading, content
                        )
                        VALUES (%s::uuid, %s, %s, %s, %s)
                        """,
                        (doc_id, idx, sec["location"], sec["heading"], sec["content"]),
                    )

            conn.execute(
                """
                INSERT INTO documents.processing_logs (document_id, stage, status, message)
                VALUES (%s::uuid, 'UPDATE', 'QUEUED', 'Đã lưu chỉnh sửa và xếp hàng cập nhật chỉ mục vector.')
                """,
                (doc_id,),
            )
            conn.commit()
        return self.get_document(doc_id)

    def mark_for_reprocess(self, doc_id: str, *, force_ocr: bool = False) -> dict[str, Any] | None:
        log_msg = (
            "Yêu cầu xử lý lại toàn bộ tài liệu (ép chạy OCR toàn bộ trang)."
            if force_ocr
            else "Yêu cầu xử lý lại toàn bộ tài liệu (tự động nhận diện OCR)."
        )
        with self.pool.connection() as conn:
            row = conn.execute(
                """
                UPDATE documents.documents
                SET status = 'PENDING', needs_ocr = %s, error_message = NULL, updated_at = NOW()
                WHERE id::text = %s
                RETURNING id::text AS id
                """,
                (force_ocr, doc_id),
            ).fetchone()
            if not row:
                conn.rollback()
                return None
            conn.execute(
                """
                INSERT INTO documents.processing_logs (document_id, stage, status, message)
                VALUES (%s::uuid, 'REPROCESS', 'QUEUED', %s)
                """,
                (doc_id, log_msg),
            )
            conn.commit()
        return self.get_document(doc_id)

    def apply_processing_result(
        self,
        doc_id: str,
        *,
        status: str,
        ocr_used: Any = _UNSET,
        source: Any = _UNSET,
        error_message: str | None = None,
        sections: list[dict[str, str]] | None = None,
        logs: list[dict[str, str]] | None = None,
        **metadata_fields: Any,
    ) -> dict[str, Any] | None:
        fields = ["status = %s", "error_message = %s", "updated_at = NOW()"]
        params: list[Any] = [status, error_message]

        if ocr_used is not _UNSET and ocr_used is not None:
            fields.append("ocr_used = %s")
            params.append(ocr_used)
        if source is not _UNSET and source is not None:
            fields.append("source = %s")
            params.append(source)
        for col in _META_UPDATE_COLUMNS:
            val = metadata_fields.get(col, _UNSET)
            if val is not _UNSET:
                fields.append(f"{col} = %s")
                params.append(val)

        params.append(doc_id)
        with self.pool.connection() as conn:
            row = conn.execute(
                f"UPDATE documents.documents SET {', '.join(fields)} WHERE id::text = %s RETURNING id::text AS id",
                tuple(params),
            ).fetchone()
            if not row:
                conn.rollback()
                return None

            if sections is not None:
                conn.execute(
                    "DELETE FROM documents.document_sections WHERE document_id::text = %s",
                    (doc_id,),
                )
                for idx, sec in enumerate(sections, start=1):
                    conn.execute(
                        """
                        INSERT INTO documents.document_sections (
                            document_id, section_order, location, heading, content
                        )
                        VALUES (%s::uuid, %s, %s, %s, %s)
                        """,
                        (doc_id, idx, sec["location"], sec["heading"], sec["content"]),
                    )

            for entry in logs or []:
                conn.execute(
                    """
                    INSERT INTO documents.processing_logs (document_id, stage, status, message)
                    VALUES (%s::uuid, %s, %s, %s)
                    """,
                    (doc_id, entry["stage"], entry["status"], entry["message"]),
                )
            conn.commit()
        return self.get_document(doc_id)

    def delete_document(self, doc_id: str) -> bool:
        with self.pool.connection() as conn:
            row = conn.execute(
                "DELETE FROM documents.documents WHERE id::text = %s RETURNING id::text AS id",
                (doc_id,),
            ).fetchone()
            conn.commit()
            return row is not None

    def increment_citation(self, doc_id: str) -> None:
        with self.pool.connection() as conn:
            conn.execute(
                "UPDATE documents.documents SET citation_count = citation_count + 1 WHERE id::text = %s",
                (doc_id,),
            )
            conn.commit()

    def get_stats(self) -> dict[str, int]:
        with self.pool.connection() as conn:
            row = conn.execute(
                """
                SELECT
                    COUNT(*)::int AS total_documents,
                    COUNT(*) FILTER (WHERE status = 'INDEXED')::int AS indexed_count,
                    COUNT(*) FILTER (WHERE status IN ('PENDING', 'PROCESSING'))::int AS processing_count,
                    COUNT(*) FILTER (WHERE status = 'FAILED')::int AS failed_count
                FROM documents.documents
                """
            ).fetchone()
            return row or {
                "total_documents": 0,
                "indexed_count": 0,
                "processing_count": 0,
                "failed_count": 0,
            }
