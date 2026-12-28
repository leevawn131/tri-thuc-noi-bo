import json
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
    COALESCE(d.validity_mode, 'UNKNOWN') AS validity_mode,
    d.signer,
    d.recipients,
    d.access_scope,
    d.status,
    COALESCE(d.workflow_status, 'PUBLISHED') AS workflow_status,
    COALESCE(d.review_status, 'LEGACY_UNVERIFIED') AS review_status,
    COALESCE(d.version_number, 1) AS version_number,
    COALESCE(d.active_index_version, 1) AS active_index_version,
    d.version_group_id::text AS version_group_id,
    d.supersedes_document_id::text AS supersedes_document_id,
    d.superseded_by_document_id::text AS superseded_by_document_id,
    d.approved_by::text AS approved_by,
    d.approved_at,
    d.revoked_by::text AS revoked_by,
    d.revoked_at,
    d.revocation_reason,
    COALESCE(d.field_provenance, '{}'::jsonb) AS field_provenance,
    COALESCE(d.manual_locked_fields, '[]'::jsonb) AS manual_locked_fields,
    COALESCE(d.sections_manually_edited, FALSE) AS sections_manually_edited,
    COALESCE(d.extracted_milestones, '[]'::jsonb) AS extracted_milestones,
    d.content_hash,
    d.embedding_provider,
    d.embedding_model,
    d.embedding_dim,
    d.chunking_config,
    d.source_url,
    d.source_manifest_key,
    d.deletion_state,
    COALESCE(d.scope_review_required, FALSE) AS scope_review_required,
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
    "validity_mode",
    "signer",
    "recipients",
)

_JSON_COLS = {
    "field_provenance",
    "manual_locked_fields",
    "extracted_milestones",
    "chunking_config",
    "deletion_state",
}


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
        review_status: str | None = None,
        workflow_status: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses = ["d.access_scope = ANY(%s)"]
        params: list[Any] = [allowed_scopes]

        if search and search.strip():
            raw_search = (
                search.strip()
                .replace("\\", "\\\\")
                .replace("%", "\\%")
                .replace("_", "\\_")
            )
            pattern = f"%{raw_search}%"
            clauses.append(
                "(d.title ILIKE %s ESCAPE '\\' OR COALESCE(d.document_code, '') ILIKE %s ESCAPE '\\' "
                "OR d.document_type ILIKE %s ESCAPE '\\' OR COALESCE(d.summary, '') ILIKE %s ESCAPE '\\' "
                "OR COALESCE(d.issuing_body, '') ILIKE %s ESCAPE '\\' OR COALESCE(d.signer, '') ILIKE %s ESCAPE '\\' "
                "OR COALESCE(d.recipients, '') ILIKE %s ESCAPE '\\' OR COALESCE(d.validity_note, '') ILIKE %s ESCAPE '\\')"
            )
            params.extend([pattern] * 8)
        effective_type = document_type or category
        if effective_type and effective_type != "Tất cả":
            clauses.append("(d.document_type = %s OR d.category = %s)")
            params.extend([effective_type, effective_type])
        if status:
            clauses.append("d.status = %s")
            params.append(status)
        if review_status and review_status != "ALL":
            clauses.append("COALESCE(d.review_status, 'LEGACY_UNVERIFIED') = %s")
            params.append(review_status)
        if workflow_status and workflow_status != "ALL":
            clauses.append("COALESCE(d.workflow_status, 'PUBLISHED') = %s")
            params.append(workflow_status)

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

    def get_documents_by_ids(self, doc_ids: list[str]) -> list[dict[str, Any]]:
        if not doc_ids:
            return []
        with self.pool.connection() as conn:
            return conn.execute(
                f"""
                SELECT {DOCUMENT_SELECT_COLUMNS}
                FROM documents.documents d
                WHERE d.id::text = ANY(%s)
                """,
                (doc_ids,),
            ).fetchall()

    def get_sections(self, doc_id: str) -> list[dict[str, Any]]:
        with self.pool.connection() as conn:
            return conn.execute(
                """
                SELECT
                    id::text AS id,
                    COALESCE(stable_section_id, id::text) AS stable_section_id,
                    location,
                    heading,
                    content,
                    COALESCE(source_kind, 'EXTRACTED_TEXT') AS source_kind,
                    COALESCE(version_number, 1) AS version_number,
                    page_number,
                    sheet_name,
                    row_start,
                    row_end,
                    content_hash,
                    COALESCE(manually_edited, FALSE) AS manually_edited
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

    def get_revisions(self, doc_id: str, limit: int = 30) -> list[dict[str, Any]]:
        with self.pool.connection() as conn:
            return conn.execute(
                """
                SELECT
                    id::text AS id,
                    document_id::text AS document_id,
                    version_number,
                    action,
                    actor_id::text AS actor_id,
                    actor_name,
                    snapshot,
                    note,
                    created_at
                FROM documents.document_revisions
                WHERE document_id::text = %s
                ORDER BY version_number DESC, created_at DESC
                LIMIT %s
                """,
                (doc_id, limit),
            ).fetchall()

    def record_revision(
        self,
        doc_id: str,
        *,
        version_number: int,
        action: str,
        actor_id: str | None,
        actor_name: str | None,
        snapshot: dict[str, Any],
        note: str | None = None,
    ) -> None:
        with self.pool.connection() as conn:
            conn.execute(
                """
                INSERT INTO documents.document_revisions (
                    document_id, version_number, action, actor_id, actor_name, snapshot, note
                )
                VALUES (%s::uuid, %s, %s, %s::uuid, %s, %s::jsonb, %s)
                """,
                (
                    doc_id,
                    version_number,
                    action,
                    actor_id,
                    actor_name,
                    json.dumps(snapshot, ensure_ascii=False, default=str),
                    note,
                ),
            )
            conn.commit()

    def _insert_sections(self, conn, doc_id: str, sections: list[dict[str, Any]], version_number: int) -> None:
        conn.execute(
            "DELETE FROM documents.document_sections WHERE document_id::text = %s",
            (doc_id,),
        )
        for idx, sec in enumerate(sections, start=1):
            stable_id = sec.get("stable_section_id") or sec.get("stableSectionId") or sec.get("id")
            src_kind = sec.get("source_kind") or sec.get("sourceKind") or "EXTRACTED_TEXT"
            if src_kind not in {"EXTRACTED_TEXT", "OCR_TEXT", "HUMAN_APPROVED", "TABLE_ROW", "METADATA", "AI_SUMMARY"}:
                src_kind = "EXTRACTED_TEXT"
            page_num = sec.get("page_number") if "page_number" in sec else sec.get("pageNumber")
            sheet = sec.get("sheet_name") if "sheet_name" in sec else sec.get("sheetName")
            r_start = sec.get("row_start") if "row_start" in sec else sec.get("rowStart")
            r_end = sec.get("row_end") if "row_end" in sec else sec.get("rowEnd")
            chash = sec.get("content_hash") if "content_hash" in sec else sec.get("contentHash")
            manual = bool(sec.get("manually_edited") if "manually_edited" in sec else sec.get("manuallyEdited", False))
            conn.execute(
                """
                INSERT INTO documents.document_sections (
                    document_id, section_order, location, heading, content,
                    stable_section_id, source_kind, version_number,
                    page_number, sheet_name, row_start, row_end,
                    content_hash, manually_edited
                )
                VALUES (%s::uuid, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    doc_id,
                    idx,
                    sec["location"],
                    sec["heading"],
                    sec["content"],
                    stable_id,
                    src_kind,
                    int(sec.get("version_number") or sec.get("versionNumber") or version_number),
                    page_num,
                    sheet,
                    r_start,
                    r_end,
                    chash,
                    manual,
                ),
            )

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
        validity_mode: str = "UNKNOWN",
        signer: str | None = None,
        recipients: str | None = None,
        access_scope: str,
        workflow_status: str = "PUBLISHED",
        review_status: str = "NEEDS_REVIEW",
        source: str,
        source_url: str | None = None,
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
                    effective_from, effective_to, validity_note, validity_mode,
                    signer, recipients, access_scope, status, workflow_status,
                    review_status, version_number, active_index_version, version_group_id,
                    source, source_url, mime_type, file_size_bytes,
                    minio_bucket, minio_object_key, needs_ocr, uploaded_by
                )
                VALUES (
                    %s::uuid, %s, %s, %s, %s,
                    %s, %s, %s, %s,
                    %s, %s, %s, %s,
                    %s, %s, %s, 'PENDING', %s,
                    %s, 1, 1, %s::uuid,
                    %s, %s, %s, %s,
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
                    validity_mode,
                    signer,
                    recipients,
                    access_scope,
                    workflow_status,
                    review_status,
                    doc_id,
                    source,
                    source_url,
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
        sections: list[dict[str, Any]] | None = None,
        new_status: str = "PROCESSING",
        bump_version: bool = True,
        manual_locked_fields: list[str] | None = None,
        sections_manually_edited: bool | None = None,
        field_provenance: dict[str, Any] | None = None,
        review_status: str | None = None,
        log_message: str = "Đã lưu chỉnh sửa và xếp hàng cập nhật chỉ mục vector.",
        **metadata_fields: Any,
    ) -> dict[str, Any] | None:
        fields = ["status = %s", "error_message = NULL", "updated_at = NOW()"]
        params: list[Any] = [new_status]

        if bump_version:
            fields.append("version_number = COALESCE(version_number, 1) + 1")
        if access_scope is not _UNSET and access_scope is not None:
            fields.append("access_scope = %s")
            params.append(access_scope)
        if manual_locked_fields is not None:
            fields.append("manual_locked_fields = %s::jsonb")
            params.append(json.dumps(sorted(set(manual_locked_fields)), ensure_ascii=False))
        if sections_manually_edited is not None:
            fields.append("sections_manually_edited = %s")
            params.append(bool(sections_manually_edited))
        if field_provenance is not None:
            fields.append("field_provenance = %s::jsonb")
            params.append(json.dumps(field_provenance, ensure_ascii=False, default=str))
        if review_status is not None:
            fields.append("review_status = %s")
            params.append(review_status)
        for col in _META_UPDATE_COLUMNS:
            val = metadata_fields.get(col, _UNSET)
            if val is not _UNSET:
                fields.append(f"{col} = %s")
                params.append(val)

        params.append(doc_id)
        with self.pool.connection() as conn:
            row = conn.execute(
                f"UPDATE documents.documents SET {', '.join(fields)} WHERE id::text = %s "
                "RETURNING id::text AS id, COALESCE(version_number, 1) AS version_number",
                tuple(params),
            ).fetchone()
            if not row:
                conn.rollback()
                return None

            if sections is not None:
                self._insert_sections(conn, doc_id, sections, int(row["version_number"]))

            conn.execute(
                """
                INSERT INTO documents.processing_logs (document_id, stage, status, message)
                VALUES (%s::uuid, 'UPDATE', 'QUEUED', %s)
                """,
                (doc_id, log_message),
            )
            conn.commit()
        return self.get_document(doc_id)

    def update_workflow(
        self,
        doc_id: str,
        *,
        workflow_status: str,
        review_status: str | None = None,
        actor_id: str | None = None,
        reason: str | None = None,
        supersedes_document_id: str | None = None,
        superseded_by_document_id: str | None = None,
        log_message: str,
    ) -> dict[str, Any] | None:
        fields = ["workflow_status = %s", "updated_at = NOW()"]
        params: list[Any] = [workflow_status]
        if review_status is not None:
            fields.append("review_status = %s")
            params.append(review_status)
        if workflow_status == "PUBLISHED":
            fields.append("approved_by = %s::uuid")
            params.append(actor_id)
            fields.append("approved_at = NOW()")
            fields.append("revoked_at = NULL")
            fields.append("revocation_reason = NULL")
        elif workflow_status == "REVOKED":
            fields.append("revoked_by = %s::uuid")
            params.append(actor_id)
            fields.append("revoked_at = NOW()")
            fields.append("revocation_reason = %s")
            params.append(reason)
        if supersedes_document_id is not None:
            fields.append("supersedes_document_id = %s::uuid")
            params.append(supersedes_document_id)
        if superseded_by_document_id is not None:
            fields.append("superseded_by_document_id = %s::uuid")
            params.append(superseded_by_document_id)
        params.append(doc_id)
        with self.pool.connection() as conn:
            row = conn.execute(
                f"UPDATE documents.documents SET {', '.join(fields)} WHERE id::text = %s RETURNING id::text AS id",
                tuple(params),
            ).fetchone()
            if not row:
                conn.rollback()
                return None
            conn.execute(
                """
                INSERT INTO documents.processing_logs (document_id, stage, status, message)
                VALUES (%s::uuid, 'WORKFLOW', 'COMPLETED', %s)
                """,
                (doc_id, log_message),
            )
            conn.commit()
        return self.get_document(doc_id)

    def mark_for_reprocess(
        self,
        doc_id: str,
        *,
        mode: str = "full",
        force_ocr: bool = False,
    ) -> dict[str, Any] | None:
        log_msg = f"Yêu cầu xử lý lại tài liệu (mode={mode}, ép OCR={force_ocr})."
        with self.pool.connection() as conn:
            row = conn.execute(
                """
                UPDATE documents.documents
                SET status = 'PENDING', needs_ocr = %s, error_message = NULL,
                    version_number = COALESCE(version_number, 1) + 1, updated_at = NOW()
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

    def set_deletion_state(self, doc_id: str, state: dict[str, Any], error_message: str | None = None) -> None:
        with self.pool.connection() as conn:
            conn.execute(
                """
                UPDATE documents.documents
                SET deletion_state = %s::jsonb, error_message = %s, updated_at = NOW()
                WHERE id::text = %s
                """,
                (json.dumps(state, ensure_ascii=False), error_message, doc_id),
            )
            conn.commit()

    def apply_processing_result(
        self,
        doc_id: str,
        *,
        status: str,
        ocr_used: Any = _UNSET,
        source: Any = _UNSET,
        error_message: str | None = None,
        sections: list[dict[str, Any]] | None = None,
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

        extra_cols = (
            *_META_UPDATE_COLUMNS,
            "review_status",
            "active_index_version",
            "embedding_provider",
            "embedding_model",
            "embedding_dim",
            "content_hash",
            "chunking_config",
            "field_provenance",
            "extracted_milestones",
        )
        for col in extra_cols:
            val = metadata_fields.get(col, _UNSET)
            if val is not _UNSET:
                if col in _JSON_COLS:
                    fields.append(f"{col} = %s::jsonb")
                    params.append(json.dumps(val, ensure_ascii=False, default=str) if val is not None else None)
                else:
                    fields.append(f"{col} = %s")
                    params.append(val)

        params.append(doc_id)
        with self.pool.connection() as conn:
            row = conn.execute(
                f"UPDATE documents.documents SET {', '.join(fields)} WHERE id::text = %s "
                "RETURNING id::text AS id, COALESCE(version_number, 1) AS version_number",
                tuple(params),
            ).fetchone()
            if not row:
                conn.rollback()
                return None

            if sections is not None:
                self._insert_sections(conn, doc_id, sections, int(row["version_number"]))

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
                    COUNT(*) FILTER (WHERE status = 'FAILED')::int AS failed_count,
                    COUNT(*) FILTER (WHERE COALESCE(review_status, 'LEGACY_UNVERIFIED') IN ('NEEDS_REVIEW', 'LEGACY_UNVERIFIED'))::int AS needs_review_count,
                    COUNT(*) FILTER (WHERE COALESCE(review_status, 'LEGACY_UNVERIFIED') = 'CONFLICT')::int AS conflict_count,
                    COUNT(*) FILTER (WHERE COALESCE(workflow_status, 'PUBLISHED') = 'REVOKED')::int AS revoked_count
                FROM documents.documents
                """
            ).fetchone()
            return row or {
                "total_documents": 0,
                "indexed_count": 0,
                "processing_count": 0,
                "failed_count": 0,
                "needs_review_count": 0,
                "conflict_count": 0,
                "revoked_count": 0,
            }
