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
    COALESCE(d.referenced_documents, '[]'::jsonb) AS referenced_documents,
    d.pending_index_version,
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
    "referenced_documents",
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
                    display_heading,
                    content,
                    COALESCE(source_kind, 'EXTRACTED_TEXT') AS source_kind,
                    COALESCE(version_number, 1) AS version_number,
                    page_number,
                    page_end,
                    char_start,
                    char_end,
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
            page_end = sec.get("page_end") if "page_end" in sec else sec.get("pageEnd")
            char_start = sec.get("char_start") if "char_start" in sec else sec.get("charStart")
            char_end = sec.get("char_end") if "char_end" in sec else sec.get("charEnd")
            disp_h = sec.get("display_heading") if "display_heading" in sec else sec.get("displayHeading")
            sheet = sec.get("sheet_name") if "sheet_name" in sec else sec.get("sheetName")
            r_start = sec.get("row_start") if "row_start" in sec else sec.get("rowStart")
            r_end = sec.get("row_end") if "row_end" in sec else sec.get("rowEnd")
            chash = sec.get("content_hash") if "content_hash" in sec else sec.get("contentHash")
            manual = bool(sec.get("manually_edited") if "manually_edited" in sec else sec.get("manuallyEdited", False))
            conn.execute(
                """
                INSERT INTO documents.document_sections (
                    document_id, section_order, location, heading, display_heading, content,
                    stable_section_id, source_kind, version_number,
                    page_number, page_end, char_start, char_end, sheet_name, row_start, row_end,
                    content_hash, manually_edited
                )
                VALUES (%s::uuid, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    doc_id,
                    idx,
                    sec["location"],
                    sec["heading"],
                    disp_h,
                    sec["content"],
                    stable_id,
                    src_kind,
                    int(sec.get("version_number") or sec.get("versionNumber") or version_number),
                    page_num,
                    page_end,
                    char_start,
                    char_end,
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
            "pending_index_version",
            "embedding_provider",
            "embedding_model",
            "embedding_dim",
            "content_hash",
            "chunking_config",
            "field_provenance",
            "extracted_milestones",
            "referenced_documents",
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

    def update_display_headings(self, doc_id: str, display_headings: dict[str, str | None]) -> int:
        if not display_headings:
            return 0
        updated = 0
        with self.pool.connection() as conn:
            for sec_id, label in display_headings.items():
                cur = conn.execute(
                    """
                    UPDATE documents.document_sections
                    SET display_heading = %s
                    WHERE document_id::text = %s
                      AND (id::text = %s OR stable_section_id = %s)
                    """,
                    (label, doc_id, sec_id, sec_id),
                )
                updated += cur.rowcount or 0
            conn.commit()
        return updated

    def replace_structure_nodes(self, doc_id: str, version_number: int, nodes: list[dict[str, Any]]) -> None:
        with self.pool.connection() as conn:
            conn.execute(
                "DELETE FROM documents.document_structure_nodes WHERE document_id::text = %s AND version_number = %s",
                (doc_id, version_number),
            )
            for idx, n in enumerate(nodes, start=1):
                conn.execute(
                    """
                    INSERT INTO documents.document_structure_nodes (
                        document_id, version_number, stable_node_id, parent_stable_node_id,
                        node_type, ordinal_label, clause_path, norm_clause_key,
                        raw_heading, display_label, stable_section_id,
                        char_start, char_end, page_start, page_end,
                        node_order, source_method, confidence
                    )
                    VALUES (
                        %s::uuid, %s, %s, %s,
                        %s, %s, %s, %s,
                        %s, %s, %s,
                        %s, %s, %s, %s,
                        %s, %s, %s
                    )
                    """,
                    (
                        doc_id,
                        version_number,
                        n["stable_node_id"],
                        n.get("parent_stable_node_id"),
                        n.get("node_type") or "UNNUMBERED",
                        n.get("ordinal_label"),
                        n.get("clause_path") or n.get("display_label") or "",
                        n.get("norm_clause_key") or f"node_{idx}",
                        n.get("raw_heading"),
                        n.get("display_label") or "",
                        n.get("stable_section_id"),
                        n.get("char_start"),
                        n.get("char_end"),
                        n.get("page_start"),
                        n.get("page_end"),
                        int(n.get("node_order") or idx),
                        n.get("source_method") or "rule",
                        float(n.get("confidence", 0.9)),
                    ),
                )
            conn.commit()

    def get_structure_nodes(self, doc_id: str) -> list[dict[str, Any]]:
        with self.pool.connection() as conn:
            return conn.execute(
                """
                SELECT
                    id::text AS id,
                    document_id::text AS document_id,
                    version_number,
                    stable_node_id,
                    parent_stable_node_id,
                    node_type,
                    ordinal_label,
                    clause_path,
                    norm_clause_key,
                    raw_heading,
                    display_label,
                    stable_section_id,
                    char_start,
                    char_end,
                    page_start,
                    page_end,
                    node_order,
                    source_method,
                    confidence::float AS confidence
                FROM documents.document_structure_nodes
                WHERE document_id::text = %s
                ORDER BY version_number DESC, node_order ASC
                """,
                (doc_id,),
            ).fetchall()

    def list_all_document_headers(self) -> list[dict[str, Any]]:
        with self.pool.connection() as conn:
            return conn.execute(
                """
                SELECT id::text AS id, title, document_code, issued_date, issuing_body,
                       access_scope, COALESCE(workflow_status, 'PUBLISHED') AS workflow_status
                FROM documents.documents
                """
            ).fetchall()

    def upsert_relations(
        self,
        source_doc_id: str,
        source_version_number: int,
        relations: list[dict[str, Any]],
        *,
        run_id: str | None = None,
    ) -> int:
        if not relations:
            return 0
        inserted = 0
        with self.pool.connection() as conn:
            for r in relations:
                cur = conn.execute(
                    """
                    INSERT INTO documents.document_relations (
                        source_document_id, source_version_number, source_stable_section_id,
                        source_page, source_char_start, source_char_end,
                        evidence_excerpt, evidence_hash,
                        target_document_id, target_stable_node_id, target_raw_code, target_norm_code,
                        target_issued_date, target_issuing_body, target_clause_path, target_norm_clause_key,
                        target_scope, candidate_target_ids,
                        relation_type, replacement_text, replaced_phrase, replacement_section_id,
                        condition_note, audience_scope, effective_from, effective_to,
                        resolution_status, approval_status, confidence, extraction_method, rule_version,
                        change_reason, run_id
                    )
                    VALUES (
                        %s::uuid, %s, %s,
                        %s, %s, %s,
                        %s, %s,
                        %s::uuid, %s, %s, %s,
                        %s, %s, %s, %s,
                        %s, %s::jsonb,
                        %s, %s, %s, %s,
                        %s, %s, %s, %s,
                        %s, %s, %s, %s, %s,
                        %s, %s
                    )
                    ON CONFLICT DO NOTHING
                    """,
                    (
                        source_doc_id,
                        source_version_number,
                        r.get("source_stable_section_id"),
                        r.get("source_page"),
                        r.get("source_char_start"),
                        r.get("source_char_end"),
                        r["evidence_excerpt"],
                        r["evidence_hash"],
                        r.get("target_document_id"),
                        r.get("target_stable_node_id"),
                        r.get("target_raw_code"),
                        r.get("target_norm_code"),
                        r.get("target_issued_date"),
                        r.get("target_issuing_body"),
                        r.get("target_clause_path"),
                        r.get("target_norm_clause_key"),
                        r.get("target_scope") or "DOCUMENT",
                        json.dumps(r.get("candidate_target_ids") or [], ensure_ascii=False),
                        r["relation_type"],
                        r.get("replacement_text"),
                        r.get("replaced_phrase"),
                        r.get("replacement_section_id"),
                        r.get("condition_note"),
                        r.get("audience_scope"),
                        r.get("effective_from"),
                        r.get("effective_to"),
                        r.get("resolution_status") or "UNRESOLVED",
                        r.get("approval_status") or "PROPOSED",
                        float(r.get("confidence", 0.8)),
                        r.get("extraction_method") or "rule",
                        r.get("rule_version") or "v1",
                        r.get("change_reason"),
                        run_id or r.get("run_id"),
                    ),
                )
                inserted += cur.rowcount or 0
            conn.commit()
        return inserted

    def _relation_select_sql(self, where_clause: str) -> str:
        return f"""
            SELECT
                id::text AS id,
                source_document_id::text AS source_document_id,
                source_version_number,
                source_stable_section_id,
                source_page,
                source_char_start,
                source_char_end,
                evidence_excerpt,
                evidence_hash,
                target_document_id::text AS target_document_id,
                target_stable_node_id,
                target_raw_code,
                target_norm_code,
                target_issued_date,
                target_issuing_body,
                target_clause_path,
                target_norm_clause_key,
                target_scope,
                COALESCE(candidate_target_ids, '[]'::jsonb) AS candidate_target_ids,
                relation_type,
                replacement_text,
                replaced_phrase,
                replacement_section_id,
                condition_note,
                audience_scope,
                effective_from,
                effective_to,
                resolution_status,
                approval_status,
                confidence::float AS confidence,
                extraction_method,
                rule_version,
                approved_by::text AS approved_by,
                approved_at,
                change_reason,
                run_id,
                created_at,
                updated_at
            FROM documents.document_relations
            WHERE {where_clause}
            ORDER BY created_at DESC
        """

    def get_relations_for_document(self, doc_id: str) -> list[dict[str, Any]]:
        with self.pool.connection() as conn:
            return conn.execute(
                self._relation_select_sql("source_document_id::text = %s OR target_document_id::text = %s"),
                (doc_id, doc_id),
            ).fetchall()

    def get_relations_for_documents(self, doc_ids: list[str]) -> list[dict[str, Any]]:
        if not doc_ids:
            return []
        with self.pool.connection() as conn:
            return conn.execute(
                self._relation_select_sql("source_document_id::text = ANY(%s) OR target_document_id::text = ANY(%s)"),
                (doc_ids, doc_ids),
            ).fetchall()

    def get_relation_by_id(self, rel_id: str) -> dict[str, Any] | None:
        with self.pool.connection() as conn:
            return conn.execute(
                self._relation_select_sql("id::text = %s"),
                (rel_id,),
            ).fetchone()

    def update_relation(self, rel_id: str, **updates: Any) -> dict[str, Any] | None:
        allowed = (
            "target_document_id", "target_raw_code", "target_norm_code", "target_clause_path",
            "target_norm_clause_key", "target_scope", "relation_type", "replacement_text",
            "replaced_phrase", "condition_note", "audience_scope", "effective_from", "effective_to",
            "evidence_excerpt", "evidence_hash",
            "resolution_status", "approval_status", "approved_by", "approved_at", "change_reason",
            "candidate_target_ids",
        )
        fields = ["updated_at = NOW()"]
        params: list[Any] = []
        for k in allowed:
            if k not in updates:
                continue
            val = updates[k]
            if k == "candidate_target_ids":
                fields.append(f"{k} = %s::jsonb")
                params.append(json.dumps(val or [], ensure_ascii=False))
            elif k in {"target_document_id", "approved_by"}:
                fields.append(f"{k} = %s::uuid")
                params.append(val)
            else:
                fields.append(f"{k} = %s")
                params.append(val)
        params.append(rel_id)
        with self.pool.connection() as conn:
            row = conn.execute(
                f"UPDATE documents.document_relations SET {', '.join(fields)} WHERE id::text = %s RETURNING id::text AS id",
                tuple(params),
            ).fetchone()
            conn.commit()
            if not row:
                return None
        return self.get_relation_by_id(rel_id)

    def mark_relations_recheck_for_sections(self, doc_id: str, section_ids: list[str]) -> int:
        if not section_ids:
            return 0
        with self.pool.connection() as conn:
            cur = conn.execute(
                """
                UPDATE documents.document_relations
                SET approval_status = 'NEEDS_RECHECK',
                    resolution_status = 'STALE_EVIDENCE',
                    change_reason = 'Mục văn bản bằng chứng đã được chỉnh sửa thủ công.',
                    updated_at = NOW()
                WHERE source_document_id::text = %s
                  AND source_stable_section_id = ANY(%s)
                  AND approval_status <> 'REJECTED'
                """,
                (doc_id, section_ids),
            )
            conn.commit()
            return cur.rowcount or 0

    def resolve_pending_relations_for_code(self, norm_code: str, target_doc_id: str) -> int:
        if not norm_code:
            return 0
        with self.pool.connection() as conn:
            # Find how many docs share this normalized code (avoid falsely resolving ambiguous codes)
            rows = conn.execute(
                "SELECT id::text AS id, document_code FROM documents.documents WHERE document_code IS NOT NULL"
            ).fetchall()
            from app.services.relation_service import normalize_doc_code_key

            matching_ids = [r["id"] for r in rows if normalize_doc_code_key(r["document_code"]) == norm_code]
            if len(matching_ids) == 1 and matching_ids[0] == target_doc_id:
                cur = conn.execute(
                    """
                    UPDATE documents.document_relations
                    SET target_document_id = %s::uuid,
                        resolution_status = 'RESOLVED',
                        updated_at = NOW()
                    WHERE target_norm_code = %s
                      AND resolution_status = 'UNRESOLVED'
                      AND source_document_id::text <> %s
                    """,
                    (target_doc_id, norm_code, target_doc_id),
                )
                conn.commit()
                return cur.rowcount or 0
            if len(matching_ids) > 1:
                cur = conn.execute(
                    """
                    UPDATE documents.document_relations
                    SET resolution_status = 'AMBIGUOUS',
                        candidate_target_ids = %s::jsonb,
                        updated_at = NOW()
                    WHERE target_norm_code = %s
                      AND resolution_status IN ('UNRESOLVED', 'AMBIGUOUS')
                      AND source_document_id::text <> %s
                    """,
                    (json.dumps(matching_ids), norm_code, target_doc_id),
                )
                conn.commit()
                return cur.rowcount or 0
            return 0

    def prepare_index_cutover(
        self,
        doc_id: str,
        *,
        expected_version: int,
        pending_index_version: int,
    ) -> dict[str, Any] | None:
        """Atomically fence an index cutover if DB version matches and doc is not revoked."""
        with self.pool.connection() as conn:
            row = conn.execute(
                """
                UPDATE documents.documents
                SET pending_index_version = %s,
                    updated_at = NOW()
                WHERE id::text = %s
                  AND COALESCE(version_number, 1) = %s
                  AND COALESCE(workflow_status, 'PUBLISHED') <> 'REVOKED'
                RETURNING id::text AS id,
                          COALESCE(version_number, 1) AS version_number,
                          COALESCE(active_index_version, 1) AS active_index_version,
                          pending_index_version
                """,
                (int(pending_index_version), doc_id, int(expected_version)),
            ).fetchone()
            conn.commit()
            return row

    def clear_pending_index_version(
        self,
        doc_id: str,
        *,
        pending_index_version: int | None = None,
        active_index_version: int | None = None,
    ) -> dict[str, Any] | None:
        """Clear pending_index_version (and optionally restore/commit active_index_version)."""
        fields = ["pending_index_version = NULL", "updated_at = NOW()"]
        params: list[Any] = []
        if active_index_version is not None:
            fields.append("active_index_version = %s")
            params.append(int(active_index_version))
        where = ["id::text = %s"]
        params.append(doc_id)
        if pending_index_version is not None:
            where.append("pending_index_version = %s")
            params.append(int(pending_index_version))
        with self.pool.connection() as conn:
            row = conn.execute(
                f"""
                UPDATE documents.documents
                SET {', '.join(fields)}
                WHERE {' AND '.join(where)}
                RETURNING id::text AS id,
                          COALESCE(version_number, 1) AS version_number,
                          COALESCE(active_index_version, 1) AS active_index_version,
                          pending_index_version
                """,
                tuple(params),
            ).fetchone()
            conn.commit()
            return row

    def search_documents_lexical(
        self,
        *,
        allowed_scopes: list[str],
        query: str,
        norm_codes: list[str],
        clause_keys: list[str],
        exclude_workflow_statuses: list[str],
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        """Direct SQL lexical search across codes, titles, structure nodes, headings, and sections.

        RBAC is enforced in SQL and relevance ranking runs via ORDER BY before LIMIT.
        """
        if not allowed_scopes:
            return []
        raw_q = (query or "").strip()
        escaped_q = raw_q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        like_pat = f"%{escaped_q}%" if escaped_q else ""

        def _esc(val: str) -> str:
            return val.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")

        with self.pool.connection() as conn:
            tbl_row = conn.execute(
                "SELECT to_regclass('documents.document_structure_nodes') AS tbl"
            ).fetchone()
            has_struct = bool(tbl_row and (tbl_row.get("tbl") if isinstance(tbl_row, dict) else False))

            or_parts: list[str] = []
            match_params: list[Any] = []
            score_parts: list[str] = []
            score_params: list[Any] = []

            if norm_codes:
                for nc in norm_codes[:4]:
                    nc_up = nc.upper()
                    nc_like = f"%{_esc(nc_up)}%"
                    or_parts.append("UPPER(REGEXP_REPLACE(COALESCE(d.document_code, ''), '\\s+', '', 'g')) = %s")
                    match_params.append(nc_up)
                    or_parts.append("REPLACE(REPLACE(UPPER(COALESCE(d.document_code, '')), 'Đ', 'D'), ' ', '') ILIKE %s ESCAPE '\\'")
                    match_params.append(nc_like)
                    score_parts.append("(CASE WHEN UPPER(REGEXP_REPLACE(COALESCE(d.document_code, ''), '\\s+', '', 'g')) = %s THEN 50 WHEN REPLACE(REPLACE(UPPER(COALESCE(d.document_code, '')), 'Đ', 'D'), ' ', '') ILIKE %s ESCAPE '\\' THEN 20 ELSE 0 END)")
                    score_params.extend([nc_up, nc_like])
            if like_pat:
                or_parts.append("d.title ILIKE %s ESCAPE '\\'")
                match_params.append(like_pat)
                or_parts.append("s.heading ILIKE %s ESCAPE '\\'")
                match_params.append(like_pat)
                or_parts.append("s.content ILIKE %s ESCAPE '\\'")
                match_params.append(like_pat)
                score_parts.append("(CASE WHEN d.title ILIKE %s ESCAPE '\\' THEN 10 ELSE 0 END)")
                score_params.append(like_pat)
                score_parts.append("(CASE WHEN s.heading ILIKE %s ESCAPE '\\' THEN 12 ELSE 0 END)")
                score_params.append(like_pat)
                score_parts.append("(CASE WHEN s.content ILIKE %s ESCAPE '\\' THEN 8 ELSE 0 END)")
                score_params.append(like_pat)
            for ck in clause_keys[:3]:
                ck_low = ck.strip().lower()
                art_part = ck_low.split(".")[0].replace("dieu_", "Điều ").replace("phu_luc_", "Phụ lục ")
                art_like = f"%{_esc(art_part)}%"
                if has_struct and ck_low:
                    if ck_low.endswith(".diem_dd"):
                        legacy_ck = ck_low[:-1]
                        or_parts.append("sn.norm_clause_key IN (%s, %s)")
                        match_params.extend([ck_low, legacy_ck])
                        or_parts.append("sn.norm_clause_key LIKE %s ESCAPE '\\'")
                        match_params.append(f"{_esc(ck_low)}.%")
                        score_parts.append("(CASE WHEN sn.norm_clause_key = %s THEN 35 WHEN sn.norm_clause_key = %s THEN 18 WHEN sn.norm_clause_key LIKE %s ESCAPE '\\' THEN 22 ELSE 0 END)")
                        score_params.extend([ck_low, legacy_ck, f"{_esc(ck_low)}.%"])
                    else:
                        or_parts.append("sn.norm_clause_key = %s")
                        match_params.append(ck_low)
                        or_parts.append("sn.norm_clause_key LIKE %s ESCAPE '\\'")
                        match_params.append(f"{_esc(ck_low)}.%")
                        score_parts.append("(CASE WHEN sn.norm_clause_key = %s THEN 35 WHEN sn.norm_clause_key LIKE %s ESCAPE '\\' THEN 22 ELSE 0 END)")
                        score_params.extend([ck_low, f"{_esc(ck_low)}.%"])
                or_parts.append("s.heading ILIKE %s ESCAPE '\\'")
                match_params.append(art_like)
                or_parts.append("s.content ILIKE %s ESCAPE '\\'")
                match_params.append(art_like)
                score_parts.append("(CASE WHEN s.heading ILIKE %s ESCAPE '\\' THEN 15 WHEN s.content ILIKE %s ESCAPE '\\' THEN 6 ELSE 0 END)")
                score_params.extend([art_like, art_like])

            # Fallback token matching if full phrase fails
            tokens = [t for t in raw_q.split() if len(t) >= 3][:5]
            for tok in tokens:
                esc_t = f"%{_esc(tok)}%"
                or_parts.append("s.content ILIKE %s ESCAPE '\\'")
                match_params.append(esc_t)
                score_parts.append("(CASE WHEN s.heading ILIKE %s ESCAPE '\\' THEN 4 WHEN s.content ILIKE %s ESCAPE '\\' THEN 2 ELSE 0 END)")
                score_params.extend([esc_t, esc_t])

            if not or_parts:
                return []

            score_expr = " + ".join(score_parts) if score_parts else "0"
            struct_select = (
                "sn.clause_path AS clause_path, sn.norm_clause_key AS norm_clause_key,"
                if has_struct
                else "NULL::text AS clause_path, NULL::text AS norm_clause_key,"
            )
            struct_join = (
                """
                LEFT JOIN LATERAL (
                    SELECT n.clause_path, n.norm_clause_key
                    FROM documents.document_structure_nodes n
                    WHERE n.document_id = d.id
                      AND n.version_number = COALESCE(d.version_number, 1)
                      AND n.stable_section_id = COALESCE(s.stable_section_id, s.id::text)
                    ORDER BY n.node_order ASC
                    LIMIT 1
                ) sn ON TRUE
                """
                if has_struct
                else ""
            )

            wf_clause = ""
            params: list[Any] = [*score_params, allowed_scopes]
            if exclude_workflow_statuses:
                wf_clause = "AND COALESCE(d.workflow_status, 'PUBLISHED') <> ALL(%s)"
                params.append(exclude_workflow_statuses)
            params.extend(match_params)
            params.append(max(1, min(40, int(limit) * 3)))

            sql = f"""
                SELECT
                    d.id::text AS document_id,
                    d.title AS doc_title,
                    d.document_code,
                    d.issuing_body,
                    d.category,
                    d.access_scope,
                    COALESCE(d.workflow_status, 'PUBLISHED') AS workflow_status,
                    COALESCE(d.review_status, 'LEGACY_UNVERIFIED') AS review_status,
                    COALESCE(d.version_number, 1) AS document_version,
                    COALESCE(d.active_index_version, 1) AS index_version,
                    d.issued_date,
                    d.effective_from,
                    d.effective_to,
                    COALESCE(d.validity_mode, 'UNKNOWN') AS validity_mode,
                    s.id::text AS section_id,
                    COALESCE(s.stable_section_id, s.id::text) AS stable_section_id,
                    COALESCE(s.source_kind, 'EXTRACTED_TEXT') AS source_kind,
                    s.location,
                    s.heading,
                    s.display_heading,
                    s.content,
                    s.content_hash,
                    s.page_number,
                    s.sheet_name,
                    s.row_start,
                    s.row_end,
                    {struct_select}
                    ({score_expr})::float AS relevance_score
                FROM documents.documents d
                JOIN documents.document_sections s ON s.document_id = d.id
                {struct_join}
                WHERE d.access_scope = ANY(%s)
                  {wf_clause}
                  AND COALESCE(s.source_kind, 'EXTRACTED_TEXT') IN ('EXTRACTED_TEXT', 'OCR_TEXT', 'HUMAN_APPROVED', 'TABLE_ROW')
                  AND ({' OR '.join(or_parts)})
                ORDER BY relevance_score DESC, s.section_order ASC
                LIMIT %s
            """
            return conn.execute(sql, tuple(params)).fetchall()
