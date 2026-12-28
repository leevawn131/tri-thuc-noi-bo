from dataclasses import dataclass
from datetime import date
from pathlib import Path
import re
from typing import Any
import unicodedata
import uuid
from fastapi import HTTPException, UploadFile, status

from app.clients.internal_clients import (
    delete_document_vectors,
    fetch_upload_permission_setting,
    get_document_points_count,
    update_document_payload_in_qdrant,
)
from app.core.config import get_settings
from app.infrastructure import minio_client, rabbitmq_client
from app.repositories.document_repository import DocumentRepository
from app.schemas.document import (
    CheckAccessRequest,
    CheckAccessResponse,
    DocumentAccessStatus,
    DocumentExcerptResponse,
    DocumentResponse,
    DocumentRevisionDTO,
    DocumentSectionDTO,
    DocumentStatsResponse,
    InternalDocumentInfo,
    InternalSectionDTO,
    ProcessingLogDTO,
    ProcessingResultUpdate,
    UpdateDocumentRequest,
    VALID_ACCESS_SCOPES,
    VerifyEvidenceRequest,
    VerifyEvidenceResponse,
    WorkflowActionRequest,
    business_today,
    compute_validity,
    format_file_size,
    format_iso_date,
    format_vn_date,
    parse_iso_date,
)

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt", ".xlsx", ".png", ".jpg", ".jpeg"}
PRIMARY_SOURCE_KINDS = frozenset(
    {"EXTRACTED_TEXT", "OCR_TEXT", "HUMAN_APPROVED", "TABLE_ROW"}
)


@dataclass
class AuthUser:
    id: str
    email: str
    full_name: str
    role: str
    department: str
    department_code: str = ""


ALL_ADMIN_SCOPES: tuple[str, ...] = VALID_ACCESS_SCOPES
MANAGER_SCOPES: tuple[str, ...] = (
    "ALL",
    "PHONG_DAO_TAO",
    "PHONG_CT_HSSV",
    "PHONG_KH_TC",
    "KHOA_VIEN",
)
DEPARTMENT_CODE_TO_SCOPE: dict[str, str | None] = {
    "BAN_GIAM_HIEU": "ADMIN_ONLY",
    "PHONG_DAO_TAO": "PHONG_DAO_TAO",
    "PHONG_CT_HSSV": "PHONG_CT_HSSV",
    "PHONG_KH_TC": "PHONG_KH_TC",
    "KHOA_VIEN": "KHOA_VIEN",
    "PHONG_HC_TH": None,
    "LEGACY_CSKH": None,  # Ambiguous legacy CSKH must NOT auto-grant PHONG_DAO_TAO!
}


def _normalize_ascii_upper(value: str) -> str:
    replaced = (value or "").replace("đ", "d").replace("Đ", "D")
    decomposed = unicodedata.normalize("NFD", replaced)
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", stripped).strip().upper()


def _normalize_match_text(value: str) -> str:
    cleaned = re.sub(r"\s+", " ", (value or "").strip().lower())
    return cleaned


def department_to_scope(department: str, department_code: str = "") -> str | None:
    code = (department_code or "").strip().upper()
    if code and code in DEPARTMENT_CODE_TO_SCOPE:
        return DEPARTMENT_CODE_TO_SCOPE[code]
    norm = _normalize_ascii_upper(department)
    if not norm:
        return None
    if norm in DEPARTMENT_CODE_TO_SCOPE:
        return DEPARTMENT_CODE_TO_SCOPE[norm]
    if "DAO TAO" in norm:
        return "PHONG_DAO_TAO"
    if "HSSV" in norm or "CONG TAC" in norm or "SINH VIEN" in norm:
        return "PHONG_CT_HSSV"
    if "KH-TC" in norm or "KH_TC" in norm or "TAI CHINH" in norm or "KE HOACH" in norm:
        return "PHONG_KH_TC"
    if "KHOA" in norm or "VIEN" in norm:
        return "KHOA_VIEN"
    return None


def compute_allowed_scopes(user: AuthUser) -> list[str]:
    role = (user.role or "").upper()
    if role == "ADMIN":
        return list(ALL_ADMIN_SCOPES)
    if role == "KNOWLEDGE_MANAGER":
        return list(MANAGER_SCOPES)
    scopes = ["ALL"]
    dept_scope = department_to_scope(user.department, user.department_code)
    if dept_scope and dept_scope not in scopes:
        scopes.append(dept_scope)
    return scopes


def can_manage_document(user: AuthUser, access_scope: str) -> bool:
    if user.role == "ADMIN":
        return True
    if user.role == "KNOWLEDGE_MANAGER":
        return access_scope != "ADMIN_ONLY"
    return False


def _clean_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def _parse_optional_date(value: Any, *, field_label: str, strict: bool = True):
    try:
        return parse_iso_date(value)
    except ValueError:
        if strict:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Định dạng ngày không hợp lệ cho “{field_label}”. Vui lòng dùng YYYY-MM-DD.",
            )
        return None


def _section_to_dto(s: dict[str, Any]) -> DocumentSectionDTO:
    return DocumentSectionDTO(
        id=s.get("id"),
        stableSectionId=s.get("stable_section_id") or s.get("id"),
        location=s["location"],
        heading=s["heading"],
        content=s["content"],
        sourceKind=s.get("source_kind") or "EXTRACTED_TEXT",
        versionNumber=int(s.get("version_number") or 1),
        pageNumber=s.get("page_number"),
        sheetName=s.get("sheet_name"),
        rowStart=s.get("row_start"),
        rowEnd=s.get("row_end"),
        contentHash=s.get("content_hash"),
        manuallyEdited=bool(s.get("manually_edited", False)),
    )


def to_document_response(
    row: dict[str, Any],
    sections: list[dict[str, Any]] | None = None,
    logs: list[dict[str, Any]] | None = None,
    *,
    today: date | None = None,
) -> DocumentResponse:
    doc_type = row.get("document_type") or row.get("category") or "Chưa phân loại"
    v_mode = row.get("validity_mode") or "UNKNOWN"
    v_status, v_label = compute_validity(
        row.get("effective_from"),
        row.get("effective_to"),
        row.get("validity_note"),
        validity_mode=v_mode,
        today=today,
    )
    resolved_sections = sections or []
    section_count = (
        int(row["section_count"])
        if row.get("section_count") is not None
        else len(resolved_sections)
    )
    content_preview = row.get("content_preview")
    if content_preview is None and resolved_sections:
        first_text = str(resolved_sections[0].get("content") or "").strip()
        content_preview = first_text[:200] if first_text else None

    return DocumentResponse(
        id=row["id"],
        title=row["title"],
        originalFilename=row["original_filename"],
        category=row.get("category") or doc_type,
        documentCode=row.get("document_code"),
        documentType=doc_type,
        summary=row.get("summary"),
        issuingBody=row.get("issuing_body"),
        issuedDate=format_iso_date(row.get("issued_date")),
        effectiveFrom=format_iso_date(row.get("effective_from")),
        effectiveTo=format_iso_date(row.get("effective_to")),
        validityNote=row.get("validity_note"),
        validityMode=v_mode,
        validityStatus=v_status,
        validityLabel=v_label,
        signer=row.get("signer"),
        recipients=row.get("recipients"),
        accessScope=row["access_scope"],
        status=row["status"],
        workflowStatus=row.get("workflow_status") or "PUBLISHED",
        reviewStatus=row.get("review_status") or "LEGACY_UNVERIFIED",
        versionNumber=int(row.get("version_number") or 1),
        activeIndexVersion=int(row.get("active_index_version") or 1),
        supersedesDocumentId=row.get("supersedes_document_id"),
        supersededByDocumentId=row.get("superseded_by_document_id"),
        approvedBy=row.get("approved_by"),
        approvedAt=row["approved_at"].isoformat() if row.get("approved_at") else None,
        revokedBy=row.get("revoked_by"),
        revokedAt=row["revoked_at"].isoformat() if row.get("revoked_at") else None,
        revocationReason=row.get("revocation_reason"),
        fieldProvenance=dict(row.get("field_provenance") or {}),
        manualLockedFields=list(row.get("manual_locked_fields") or []),
        sectionsManuallyEdited=bool(row.get("sections_manually_edited", False)),
        extractedMilestones=list(row.get("extracted_milestones") or []),
        contentHash=row.get("content_hash"),
        embeddingProvider=row.get("embedding_provider"),
        embeddingModel=row.get("embedding_model"),
        embeddingDim=row.get("embedding_dim"),
        scopeReviewRequired=bool(row.get("scope_review_required", False)),
        source=row["source"],
        sourceUrl=row.get("source_url"),
        fileSize=format_file_size(int(row["file_size_bytes"])),
        fileSizeBytes=int(row["file_size_bytes"]),
        needsOcr=bool(row["needs_ocr"]),
        ocrUsed=bool(row["ocr_used"]),
        citationCount=int(row["citation_count"]),
        errorMessage=row.get("error_message"),
        updatedAt=format_vn_date(row.get("updated_at")),
        createdAt=row["created_at"].isoformat() if row.get("created_at") else "",
        sectionCount=section_count,
        contentPreview=content_preview,
        sections=[_section_to_dto(s) for s in resolved_sections],
        processingLogs=[
            ProcessingLogDTO(
                id=lg["id"],
                stage=lg["stage"],
                status=lg["status"],
                message=lg["message"],
                createdAt=lg["created_at"].strftime("%d/%m/%Y %H:%M:%S")
                if lg.get("created_at")
                else "",
            )
            for lg in (logs or [])
        ],
    )


def _snapshot_doc(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "title": row.get("title"),
        "document_code": row.get("document_code"),
        "document_type": row.get("document_type"),
        "summary": row.get("summary"),
        "issuing_body": row.get("issuing_body"),
        "issued_date": format_iso_date(row.get("issued_date")),
        "effective_from": format_iso_date(row.get("effective_from")),
        "effective_to": format_iso_date(row.get("effective_to")),
        "validity_note": row.get("validity_note"),
        "validity_mode": row.get("validity_mode"),
        "signer": row.get("signer"),
        "recipients": row.get("recipients"),
        "access_scope": row.get("access_scope"),
        "workflow_status": row.get("workflow_status"),
        "review_status": row.get("review_status"),
        "version_number": int(row.get("version_number") or 1),
        "active_index_version": int(row.get("active_index_version") or 1),
    }


def _topic_key(row: dict[str, Any]) -> str | None:
    """Heuristic key to detect un-superseded conflicting active documents (same title/code prefix)."""
    code = (row.get("document_code") or "").strip().lower()
    if code:
        return f"code:{code}"
    return None


class DocumentService:
    def __init__(self, repo: DocumentRepository):
        self.repo = repo

    def list_documents(
        self,
        user: AuthUser,
        *,
        search: str | None = None,
        category: str | None = None,
        document_type: str | None = None,
        validity_status: str | None = None,
        doc_status: str | None = None,
        review_status: str | None = None,
        workflow_status: str | None = None,
    ) -> list[DocumentResponse]:
        allowed = compute_allowed_scopes(user)
        rows = self.repo.list_documents(
            allowed_scopes=allowed,
            search=search,
            category=category,
            document_type=document_type,
            status=doc_status,
            review_status=review_status,
            workflow_status=workflow_status,
        )
        items = [to_document_response(r) for r in rows]
        if validity_status and validity_status != "ALL":
            items = [item for item in items if item.validityStatus == validity_status]
        return items

    def get_document_detail(self, doc_id: str, user: AuthUser) -> DocumentResponse:
        row = self.repo.get_document(doc_id)
        if not row:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Không tìm thấy tài liệu.",
            )
        allowed = compute_allowed_scopes(user)
        if row["access_scope"] not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Bạn không có quyền truy cập tài liệu này.",
            )
        sections = self.repo.get_sections(doc_id)
        logs = self.repo.get_logs(doc_id) if can_manage_document(user, row["access_scope"]) else []
        return to_document_response(row, sections=sections, logs=logs)

    def get_document_excerpt(
        self,
        doc_id: str,
        user: AuthUser,
        *,
        section_id: str | None = None,
        location: str | None = None,
    ) -> DocumentExcerptResponse:
        """Authenticated read-only single-excerpt view (never exposes logs/full file/edit rights)."""
        row = self.repo.get_document(doc_id)
        if not row:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy tài liệu.")
        allowed = compute_allowed_scopes(user)
        if row["access_scope"] not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Bạn không có quyền xem đoạn trích từ tài liệu này.",
            )
        if (row.get("workflow_status") or "PUBLISHED") == "REVOKED" and user.role == "EMPLOYEE":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Tài liệu này đã bị thu hồi.",
            )

        sections = self.repo.get_sections(doc_id)
        matched = None
        if section_id:
            matched = next(
                (s for s in sections if s.get("id") == section_id or s.get("stable_section_id") == section_id),
                None,
            )
        if matched is None and location:
            matched = next((s for s in sections if s.get("location") == location), None)
        if matched is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Không tìm thấy đoạn trích được yêu cầu.",
            )
        v_status, v_label = compute_validity(
            row.get("effective_from"),
            row.get("effective_to"),
            row.get("validity_note"),
            validity_mode=row.get("validity_mode"),
        )
        return DocumentExcerptResponse(
            docId=row["id"],
            docTitle=row["title"],
            documentCode=row.get("document_code"),
            documentVersion=int(row.get("version_number") or 1),
            workflowStatus=row.get("workflow_status") or "PUBLISHED",
            reviewStatus=row.get("review_status") or "LEGACY_UNVERIFIED",
            validityStatus=v_status,
            validityLabel=v_label,
            effectiveFrom=format_iso_date(row.get("effective_from")),
            effectiveTo=format_iso_date(row.get("effective_to")),
            sectionId=matched.get("stable_section_id") or matched.get("id"),
            location=matched["location"],
            heading=matched["heading"],
            content=matched["content"],
            sourceKind=matched.get("source_kind") or "EXTRACTED_TEXT",
            sheetName=matched.get("sheet_name"),
            rowStart=matched.get("row_start"),
            rowEnd=matched.get("row_end"),
            pageNumber=matched.get("page_number"),
        )

    def get_revisions(self, doc_id: str, user: AuthUser) -> list[DocumentRevisionDTO]:
        row = self.repo.get_document(doc_id)
        if not row:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy tài liệu.")
        if not can_manage_document(user, row["access_scope"]):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Bạn không có quyền xem lịch sử phiên bản.")
        revs = self.repo.get_revisions(doc_id)
        return [
            DocumentRevisionDTO(
                id=r["id"],
                documentId=r["document_id"],
                versionNumber=int(r["version_number"]),
                action=r["action"],
                actorId=r.get("actor_id"),
                actorName=r.get("actor_name"),
                snapshot=dict(r.get("snapshot") or {}),
                note=r.get("note"),
                createdAt=r["created_at"].isoformat() if r.get("created_at") else "",
            )
            for r in revs
        ]

    async def upload_document(
        self,
        user: AuthUser,
        *,
        file: UploadFile,
        title: str,
        category: str = "",
        document_type: str = "",
        document_code: str = "",
        summary: str = "",
        issuing_body: str = "",
        issued_date: str = "",
        effective_from: str = "",
        effective_to: str = "",
        validity_note: str = "",
        signer: str = "",
        recipients: str = "",
        access_scope: str,
        needs_ocr: bool,
        workflow_status: str = "PUBLISHED",
    ) -> DocumentResponse:
        upload_perm = await fetch_upload_permission_setting()
        if upload_perm == "leaders" and user.role not in {"ADMIN", "KNOWLEDGE_MANAGER"}:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Chỉ Quản trị viên hoặc Quản lý tri thức mới được phép tải tài liệu lên.",
            )
        if access_scope not in set(VALID_ACCESS_SCOPES):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Phạm vi truy cập không hợp lệ.",
            )
        if access_scope == "ADMIN_ONLY" and user.role != "ADMIN":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Chỉ Ban Giám hiệu / Quản trị viên mới được phép tạo tài liệu phạm vi ADMIN_ONLY.",
            )
        if workflow_status not in {"DRAFT", "PENDING_REVIEW", "PUBLISHED"}:
            workflow_status = "PENDING_REVIEW"

        original_filename = Path(file.filename or "document.txt").name
        ext = Path(original_filename).suffix.lower()
        if ext not in ALLOWED_EXTENSIONS:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Định dạng tệp không hỗ trợ. Chỉ chấp nhận PDF, DOCX, TXT, XLSX, PNG, JPG.",
            )

        content = await file.read()
        if not content:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Tệp tải lên đang trống.",
            )

        settings = get_settings()
        if len(content) > settings.max_file_size_bytes:
            max_mb = max(1, settings.max_file_size_bytes // (1024 * 1024))
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"Dung lượng tệp vượt quá giới hạn tối đa {max_mb}MB.",
            )

        doc_id = str(uuid.uuid4())
        object_key = f"{doc_id}/source{ext}"
        clean_title = (title or "").strip() or original_filename
        resolved_type = (document_type or "").strip() or (category or "").strip() or "Chưa phân loại"
        parsed_issued = _parse_optional_date(issued_date, field_label="Ngày ban hành", strict=True)
        parsed_eff_from = _parse_optional_date(effective_from, field_label="Hiệu lực từ ngày", strict=True)
        parsed_eff_to = _parse_optional_date(effective_to, field_label="Hiệu lực đến ngày", strict=True)
        if parsed_eff_from and parsed_eff_to and parsed_eff_from > parsed_eff_to:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Ngày bắt đầu hiệu lực phải nhỏ hơn hoặc bằng ngày hết hạn.",
            )
        if parsed_eff_from and parsed_eff_to:
            v_mode = "BOUNDED"
        elif parsed_eff_to:
            v_mode = "BOUNDED"
        elif parsed_eff_from:
            v_mode = "START_ONLY"
        else:
            v_mode = "UNKNOWN"

        source_label = "Tải lên trực tiếp (OCR)" if (needs_ocr or ext in {".png", ".jpg", ".jpeg"}) else "Tải lên trực tiếp"

        minio_client.upload_bytes(
            object_key=object_key,
            data=content,
            content_type=file.content_type or "application/octet-stream",
        )

        row = self.repo.create_document(
            doc_id=doc_id,
            title=clean_title,
            original_filename=original_filename,
            category=resolved_type,
            document_type=resolved_type,
            document_code=_clean_optional_text(document_code),
            summary=_clean_optional_text(summary),
            issuing_body=_clean_optional_text(issuing_body),
            issued_date=parsed_issued,
            effective_from=parsed_eff_from,
            effective_to=parsed_eff_to,
            validity_note=_clean_optional_text(validity_note),
            validity_mode=v_mode,
            signer=_clean_optional_text(signer),
            recipients=_clean_optional_text(recipients),
            access_scope=access_scope,
            workflow_status=workflow_status,
            review_status="NEEDS_REVIEW",
            source=source_label,
            mime_type=file.content_type or "application/octet-stream",
            file_size_bytes=len(content),
            minio_bucket=settings.minio_bucket,
            minio_object_key=object_key,
            needs_ocr=needs_ocr,
            uploaded_by=user.id,
        )

        try:
            await rabbitmq_client.publish_processing_event(
                doc_id,
                mode="full",
                expected_version=int(row.get("version_number") or 1),
            )
        except Exception as exc:
            self.repo.apply_processing_result(
                doc_id,
                status="FAILED",
                error_message=f"Không thể đưa tài liệu vào hàng đợi xử lý: {exc}",
                logs=[
                    {
                        "stage": "QUEUE",
                        "status": "FAILED",
                        "message": f"Lỗi gửi hàng đợi RabbitMQ: {exc}",
                    }
                ],
            )
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Không thể gửi tác vụ xử lý tài liệu tới RabbitMQ: {exc}",
            )

        return to_document_response(row, logs=self.repo.get_logs(doc_id))

    async def update_document(
        self,
        doc_id: str,
        user: AuthUser,
        payload: UpdateDocumentRequest,
    ) -> DocumentResponse:
        existing = self.repo.get_document(doc_id)
        if not existing:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy tài liệu.")
        if not can_manage_document(user, existing["access_scope"]):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Bạn không có quyền sửa tài liệu này.")
        if payload.accessScope == "ADMIN_ONLY" and user.role != "ADMIN":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Chỉ Ban Giám hiệu / Quản trị viên mới được đặt phạm vi ADMIN_ONLY.",
            )

        fields_set = payload.model_fields_set
        meta_kwargs: dict[str, Any] = {}
        locked = set(existing.get("manual_locked_fields") or [])
        provenance = dict(existing.get("field_provenance") or {})

        if payload.title is not None:
            meta_kwargs["title"] = payload.title.strip()
            locked.add("title")
            provenance["title"] = {"value": meta_kwargs["title"], "source": "human_approved", "method": "manual", "updated_by": user.email, "status": "APPROVED"}

        resolved_type = _clean_optional_text(payload.documentType) or _clean_optional_text(payload.category)
        if resolved_type is not None:
            meta_kwargs["document_type"] = resolved_type
            meta_kwargs["category"] = resolved_type
            locked.add("document_type")

        text_field_map = (
            ("documentCode", "document_code"),
            ("summary", "summary"),
            ("issuingBody", "issuing_body"),
            ("validityNote", "validity_note"),
            ("signer", "signer"),
            ("recipients", "recipients"),
        )
        for dto_key, db_col in text_field_map:
            if dto_key in fields_set:
                val = _clean_optional_text(getattr(payload, dto_key))
                meta_kwargs[db_col] = val
                locked.add(db_col)
                provenance[db_col] = {"value": val, "source": "human_approved", "method": "manual", "updated_by": user.email, "status": "APPROVED"}

        if "issuedDate" in fields_set:
            meta_kwargs["issued_date"] = _parse_optional_date(
                payload.issuedDate, field_label="Ngày ban hành", strict=True
            )
            locked.add("issued_date")
            provenance["issued_date"] = {
                "value": format_iso_date(meta_kwargs["issued_date"]),
                "source": "human_approved",
                "method": "manual",
                "updated_by": user.email,
                "status": "APPROVED",
            }

        final_eff_from = (
            _parse_optional_date(payload.effectiveFrom, field_label="Hiệu lực từ ngày", strict=True)
            if "effectiveFrom" in fields_set
            else parse_iso_date(existing.get("effective_from"))
        )
        final_eff_to = (
            _parse_optional_date(payload.effectiveTo, field_label="Hiệu lực đến ngày", strict=True)
            if "effectiveTo" in fields_set
            else parse_iso_date(existing.get("effective_to"))
        )
        if final_eff_from and final_eff_to and final_eff_from > final_eff_to:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Ngày bắt đầu hiệu lực phải nhỏ hơn hoặc bằng ngày hết hạn.",
            )
        if "effectiveFrom" in fields_set:
            meta_kwargs["effective_from"] = final_eff_from
            locked.add("effective_from")
            provenance["effective_from"] = {"value": format_iso_date(final_eff_from), "source": "human_approved", "method": "manual", "updated_by": user.email, "status": "APPROVED"}
        if "effectiveTo" in fields_set:
            meta_kwargs["effective_to"] = final_eff_to
            locked.add("effective_to")
            provenance["effective_to"] = {"value": format_iso_date(final_eff_to), "source": "human_approved", "method": "manual", "updated_by": user.email, "status": "APPROVED"}

        if "validityMode" in fields_set and payload.validityMode is not None:
            meta_kwargs["validity_mode"] = payload.validityMode
            locked.add("validity_mode")
        elif "effectiveFrom" in fields_set or "effectiveTo" in fields_set:
            if final_eff_from and final_eff_to:
                meta_kwargs["validity_mode"] = "BOUNDED"
            elif final_eff_to:
                meta_kwargs["validity_mode"] = "BOUNDED"
            elif final_eff_from:
                meta_kwargs["validity_mode"] = "START_ONLY"
            else:
                meta_kwargs["validity_mode"] = "UNKNOWN"

        sections_changed = payload.sections is not None
        sections_data = None
        if sections_changed and payload.sections is not None:
            sections_data = []
            for sec in payload.sections:
                sd = sec.model_dump()
                sd["source_kind"] = "HUMAN_APPROVED"
                sd["manually_edited"] = True
                sections_data.append(sd)

        # Save revision snapshot of previous version before updating
        self.repo.record_revision(
            doc_id,
            version_number=int(existing.get("version_number") or 1),
            action="BEFORE_UPDATE",
            actor_id=user.id,
            actor_name=user.full_name,
            snapshot=_snapshot_doc(existing),
            note="Bản chụp trước khi chỉnh sửa thủ công.",
        )

        # Pick minimal vector sync mode!
        if payload.syncVectorMode == "auto":
            dispatch_mode = "reindex_sections" if sections_changed else "update_payload"
        else:
            dispatch_mode = payload.syncVectorMode

        target_status = existing["status"] if dispatch_mode in {"update_payload", "none"} else "PROCESSING"
        updated = self.repo.update_document_and_sections(
            doc_id,
            sections=sections_data,
            new_status=target_status,
            bump_version=True,
            manual_locked_fields=sorted(locked),
            sections_manually_edited=True if sections_changed else None,
            field_provenance=provenance,
            review_status="APPROVED" if locked else existing.get("review_status"),
            log_message=(
                f"Đã lưu chỉnh sửa thủ công (đồng bộ vector: {dispatch_mode})."
            ),
            **({"access_scope": payload.accessScope} if payload.accessScope is not None else {}),
            **meta_kwargs,
        )
        assert updated is not None

        if dispatch_mode != "none":
            if dispatch_mode == "update_payload":
                # Immediate selective Qdrant payload sync (keeps vectors intact!)
                q_payload = {
                    "doc_title": updated["title"],
                    "category": updated.get("document_type") or updated.get("category"),
                    "access_scope": updated["access_scope"],
                    "workflow_status": updated.get("workflow_status") or "PUBLISHED",
                    "review_status": updated.get("review_status") or "LEGACY_UNVERIFIED",
                    "document_code": updated.get("document_code"),
                    "issued_date": format_iso_date(updated.get("issued_date")),
                    "effective_from": format_iso_date(updated.get("effective_from")),
                    "effective_to": format_iso_date(updated.get("effective_to")),
                    "validity_mode": updated.get("validity_mode") or "UNKNOWN",
                    "document_version": int(updated.get("version_number") or 1),
                }
                try:
                    await update_document_payload_in_qdrant(doc_id, q_payload)
                except Exception as exc:
                    # Fallback to queueing selective payload event (never re-embed!)
                    await rabbitmq_client.publish_processing_event(
                        doc_id,
                        mode="update_payload",
                        expected_version=int(updated.get("version_number") or 1),
                    )
                    self.repo.apply_processing_result(
                        doc_id,
                        status=updated["status"],
                        logs=[{"stage": "PAYLOAD_SYNC", "status": "QUEUED", "message": f"Đang thử lại đồng bộ payload: {exc}"}],
                    )
            else:
                try:
                    await rabbitmq_client.publish_processing_event(
                        doc_id,
                        mode=dispatch_mode,
                        expected_version=int(updated.get("version_number") or 1),
                    )
                except Exception as exc:
                    self.repo.apply_processing_result(
                        doc_id,
                        status="FAILED",
                        error_message=f"Lỗi xếp hàng tái lập chỉ mục: {exc}",
                        logs=[{"stage": "QUEUE", "status": "FAILED", "message": str(exc)}],
                    )
                    raise HTTPException(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        detail=f"Không thể xếp hàng cập nhật vector: {exc}",
                    )

        return to_document_response(
            updated,
            sections=self.repo.get_sections(doc_id),
            logs=self.repo.get_logs(doc_id),
        )

    async def apply_workflow_action(
        self,
        doc_id: str,
        user: AuthUser,
        payload: WorkflowActionRequest,
    ) -> DocumentResponse:
        existing = self.repo.get_document(doc_id)
        if not existing:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy tài liệu.")
        if not can_manage_document(user, existing["access_scope"]):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Bạn không có quyền đổi trạng thái văn bản.")
        if payload.action in {"approve_publish", "revoke", "supersede"} and user.role not in {"ADMIN", "KNOWLEDGE_MANAGER"}:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Chỉ Quản trị viên hoặc Quản lý tri thức được duyệt/thu hồi.")

        action_to_status = {
            "submit_review": ("PENDING_REVIEW", "NEEDS_REVIEW", "Đã gửi văn bản chờ duyệt."),
            "approve_publish": ("PUBLISHED", "APPROVED", "Đã duyệt và phát hành văn bản."),
            "revoke": ("REVOKED", existing.get("review_status") or "APPROVED", f"Đã thu hồi văn bản: {payload.note or 'không ghi lý do'}"),
            "supersede": ("SUPERSEDED", existing.get("review_status") or "APPROVED", "Đã đánh dấu văn bản bị thay thế."),
            "restore_draft": ("DRAFT", "NEEDS_REVIEW", "Đã chuyển về bản nháp."),
        }
        new_wf, new_review, msg = action_to_status[payload.action]

        if new_wf == "PUBLISHED":
            if existing.get("status") != "INDEXED":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Chỉ được phát hành văn bản đã lập chỉ mục hoàn tất (INDEXED).",
                )
            try:
                pts_count = await get_document_points_count(doc_id)
            except Exception as exc:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=f"Không thể xác minh chỉ mục Qdrant trước khi phát hành: {exc}",
                )
            if pts_count <= 0:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Tài liệu chưa có vector hợp lệ trong Qdrant, không thể phát hành.",
                )

        self.repo.record_revision(
            doc_id,
            version_number=int(existing.get("version_number") or 1),
            action=f"WORKFLOW_{payload.action.upper()}",
            actor_id=user.id,
            actor_name=user.full_name,
            snapshot=_snapshot_doc(existing),
            note=payload.note,
        )

        updated = self.repo.update_workflow(
            doc_id,
            workflow_status=new_wf,
            review_status=new_review,
            actor_id=user.id,
            reason=payload.note if new_wf == "REVOKED" else None,
            supersedes_document_id=payload.supersedesDocumentId,
            superseded_by_document_id=payload.supersededByDocumentId,
            log_message=msg,
        )
        assert updated is not None

        # Immediately propagate workflow_status to Qdrant payload (revocation takes effect right away!)
        try:
            await update_document_payload_in_qdrant(
                doc_id,
                {"workflow_status": new_wf, "review_status": new_review},
            )
        except Exception as exc:
            # Queue selective sync so Qdrant eventually matches; document-service batch verify still enforces immediately!
            try:
                await rabbitmq_client.publish_processing_event(
                    doc_id,
                    mode="update_payload",
                    expected_version=int(updated.get("version_number") or 1),
                )
            except Exception:
                pass
            self.repo.apply_processing_result(
                doc_id,
                status=updated["status"],
                logs=[{"stage": "PAYLOAD_SYNC", "status": "WARNING", "message": f"Đã cập nhật DB ({new_wf}), chờ đồng bộ Qdrant: {exc}"}],
            )

        return to_document_response(
            updated,
            sections=self.repo.get_sections(doc_id),
            logs=self.repo.get_logs(doc_id),
        )

    async def reprocess_document(
        self,
        doc_id: str,
        user: AuthUser,
        *,
        mode: str = "full",
        force_ocr: bool = False,
        override_manual: bool = False,
    ) -> DocumentResponse:
        existing = self.repo.get_document(doc_id)
        if not existing:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy tài liệu.")
        if not can_manage_document(user, existing["access_scope"]):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Bạn không có quyền xử lý lại tài liệu này.")
        if mode not in {"full", "reindex_sections", "update_payload", "reextract_metadata", "ocr_pages"}:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Chế độ xử lý '{mode}' không hợp lệ.")

        updated = self.repo.mark_for_reprocess(doc_id, mode=mode, force_ocr=force_ocr)
        assert updated is not None
        await rabbitmq_client.publish_processing_event(
            doc_id,
            mode=mode,
            expected_version=int(updated.get("version_number") or 1),
            override_manual=override_manual,
        )
        return to_document_response(
            updated,
            sections=self.repo.get_sections(doc_id),
            logs=self.repo.get_logs(doc_id),
        )

    async def delete_document(self, doc_id: str, user: AuthUser) -> dict[str, Any]:
        existing = self.repo.get_document(doc_id)
        if not existing:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy tài liệu.")
        if not can_manage_document(user, existing["access_scope"]):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Bạn không có quyền xóa tài liệu này.")

        del_state = {"qdrant": "pending", "minio": "pending", "postgres": "pending"}
        try:
            await delete_document_vectors(doc_id)
            del_state["qdrant"] = "deleted"
        except Exception as exc:
            del_state["qdrant"] = f"error:{exc}"
            self.repo.set_deletion_state(doc_id, del_state, error_message=f"Lỗi xóa vector Qdrant: {exc}")
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Không thể xóa vector của tài liệu trong Qdrant: {exc}",
            )

        # NEVER swallow MinIO errors silently!
        try:
            minio_client.delete_object(existing["minio_bucket"], existing["minio_object_key"])
            del_state["minio"] = "deleted"
        except Exception as exc:
            del_state["minio"] = f"error:{exc}"
            self.repo.set_deletion_state(doc_id, del_state, error_message=f"Lỗi xóa tệp gốc MinIO: {exc}")
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Đã xóa vector Qdrant nhưng không thể xóa tệp gốc trên MinIO: {exc}. Vui lòng kiểm tra và thử lại.",
            )

        self.repo.delete_document(doc_id)
        del_state["postgres"] = "deleted"
        return {"deleted": True, "id": doc_id, "deletionState": del_state}

    def verify_evidence(self, payload: VerifyEvidenceRequest) -> VerifyEvidenceResponse:
        """Batch authoritative verification for AI/QA before LLM generation & response delivery.

        Enforces:
        1. Live RBAC access scopes (canonical policy).
        2. Workflow eligibility (DRAFT/PENDING_REVIEW/REVOKED never allowed; SUPERSEDED only for historical as_of queries).
        3. as_of date eligibility (EXPIRED/UPCOMING relative to as_of excluded from active rules).
        4. Provenance separation: legacy points missing source_kind/section_id MUST reconcile against
           documents.document_sections by ID/location/normalized text or be dropped!
        5. Summary candidate expansion: summary_candidate_doc_ids expand to authorized primary sections.
        6. Conflict detection across un-superseded documents sharing the same document_code.
        """
        as_of = parse_iso_date(payload.as_of_date) if payload.as_of_date else business_today()
        temp_user = AuthUser(
            id="verify",
            email="",
            full_name="",
            role=payload.user_role,
            department=payload.user_department,
            department_code=payload.user_department_code,
        )
        allowed_scopes = compute_allowed_scopes(temp_user)
        allowed_set = set(allowed_scopes)

        all_doc_ids = sorted(
            {
                *(c.document_id for c in payload.candidates if c.document_id),
                *(d for d in payload.summary_candidate_doc_ids if d),
            }
        )
        rows = self.repo.get_documents_by_ids(all_doc_ids)
        docs_by_id = {r["id"]: r for r in rows}
        sections_cache: dict[str, list[dict[str, Any]]] = {}

        def _get_doc_sections(doc_id: str) -> list[dict[str, Any]]:
            if doc_id not in sections_cache:
                sections_cache[doc_id] = self.repo.get_sections(doc_id)
            return sections_cache[doc_id]

        def _is_doc_eligible(doc: dict[str, Any]) -> tuple[bool, str, str, str]:
            if doc["access_scope"] not in allowed_set:
                return False, "ACCESS_DENIED", "UNKNOWN", ""
            wf = doc.get("workflow_status") or "PUBLISHED"
            if wf in {"DRAFT", "PENDING_REVIEW", "REVOKED"}:
                return False, f"WORKFLOW_{wf}", "UNKNOWN", ""
            v_status, v_label = compute_validity(
                doc.get("effective_from"),
                doc.get("effective_to"),
                doc.get("validity_note"),
                validity_mode=doc.get("validity_mode"),
                today=as_of,
            )
            if v_status == "CONFLICT":
                return False, "VALIDITY_CONFLICT", v_status, v_label
            if v_status == "EXPIRED":
                return False, "EXPIRED_AS_OF", v_status, v_label
            if v_status == "UPCOMING":
                return False, "UPCOMING_AS_OF", v_status, v_label
            if wf == "SUPERSEDED" and not payload.include_superseded_for_history:
                return False, "SUPERSEDED", v_status, v_label
            return True, "", v_status, v_label

        verified: list[dict[str, Any]] = []
        dropped: list[dict[str, Any]] = []
        seen_keys: set[tuple[str, int, str, str]] = set()

        for cand in payload.candidates:
            doc = docs_by_id.get(cand.document_id)
            if not doc:
                dropped.append({"document_id": cand.document_id, "reason": "DOCUMENT_NOT_FOUND"})
                continue
            ok, reason, v_status, v_label = _is_doc_eligible(doc)
            if not ok:
                dropped.append({"document_id": cand.document_id, "reason": reason})
                continue

            cur_version = int(doc.get("version_number") or 1)
            cur_index_version = int(doc.get("active_index_version") or 1)
            if cand.document_version is not None and int(cand.document_version) != cur_version:
                # Stale chunk version
                dropped.append({"document_id": cand.document_id, "reason": "STALE_VERSION"})
                continue
            if cand.index_version is not None and int(cand.index_version) > 1 and int(cand.index_version) != cur_index_version:
                dropped.append({"document_id": cand.document_id, "reason": "STALE_INDEX_VERSION"})
                continue

            if cand.source_kind in {"AI_SUMMARY", "METADATA"}:
                dropped.append({"document_id": cand.document_id, "reason": "AUXILIARY_SUMMARY_NOT_PROOF"})
                continue

            # Reconcile legacy points lacking source_kind or section_id against authoritative document_sections!
            matched_sec = None
            if cand.source_kind == "LEGACY_UNKNOWN" or not cand.section_id:
                secs = _get_doc_sections(cand.document_id)
                cand_norm = _normalize_match_text(cand.content)
                for s in secs:
                    if cand.section_id and (s.get("id") == cand.section_id or s.get("stable_section_id") == cand.section_id):
                        matched_sec = s
                        break
                    s_norm = _normalize_match_text(s.get("content") or "")
                    if not s_norm or not cand_norm:
                        continue
                    # Match by content containment (accounting for heading prefix on chunk)
                    if s_norm in cand_norm or cand_norm in s_norm or (len(cand_norm) >= 40 and cand_norm[20:80] in s_norm):
                        matched_sec = s
                        break
                if matched_sec is None:
                    dropped.append({"document_id": cand.document_id, "reason": "LEGACY_UNRECONCILED"})
                    continue
                resolved_kind = matched_sec.get("source_kind") or "EXTRACTED_TEXT"
                if resolved_kind not in PRIMARY_SOURCE_KINDS:
                    dropped.append({"document_id": cand.document_id, "reason": "RECONCILED_NON_PRIMARY"})
                    continue
                resolved_sec_id = matched_sec.get("stable_section_id") or matched_sec.get("id")
                resolved_content = cand.content or matched_sec.get("content") or ""
                resolved_location = cand.location or matched_sec.get("location") or ""
                resolved_heading = cand.heading or matched_sec.get("heading") or ""
                resolved_sheet = cand.sheet_name or matched_sec.get("sheet_name")
                resolved_rstart = cand.row_start if cand.row_start is not None else matched_sec.get("row_start")
                resolved_rend = cand.row_end if cand.row_end is not None else matched_sec.get("row_end")
                resolved_page = cand.page_number if cand.page_number is not None else matched_sec.get("page_number")
            else:
                if cand.source_kind not in PRIMARY_SOURCE_KINDS:
                    dropped.append({"document_id": cand.document_id, "reason": "NON_PRIMARY_SOURCE"})
                    continue
                resolved_kind = cand.source_kind
                resolved_sec_id = cand.stable_section_id or cand.section_id
                resolved_content = cand.content
                resolved_location = cand.location
                resolved_heading = cand.heading
                resolved_sheet = cand.sheet_name
                resolved_rstart = cand.row_start
                resolved_rend = cand.row_end
                resolved_page = cand.page_number

            dedup_key = (
                cand.document_id,
                cur_version,
                str(cand.chunk_id or resolved_sec_id or ""),
                resolved_location,
            )
            if dedup_key in seen_keys:
                continue
            seen_keys.add(dedup_key)

            verified.append(
                {
                    "document_id": cand.document_id,
                    "doc_title": doc["title"],
                    "document_code": doc.get("document_code"),
                    "document_version": cur_version,
                    "workflow_status": doc.get("workflow_status") or "PUBLISHED",
                    "review_status": doc.get("review_status") or "LEGACY_UNVERIFIED",
                    "validity_status": v_status,
                    "validity_label": v_label,
                    "effective_from": format_iso_date(doc.get("effective_from")),
                    "effective_to": format_iso_date(doc.get("effective_to")),
                    "access_scope": doc["access_scope"],
                    "chunk_id": cand.chunk_id,
                    "section_id": resolved_sec_id,
                    "source_kind": resolved_kind,
                    "location": resolved_location,
                    "heading": resolved_heading,
                    "content": resolved_content,
                    "sheet_name": resolved_sheet,
                    "row_start": resolved_rstart,
                    "row_end": resolved_rend,
                    "page_number": resolved_page,
                    "score": cand.score,
                }
            )

        # Expand summary-discovered candidate docs into authorized primary sections (bounded!)
        existing_verified_docs = {v["document_id"] for v in verified}
        for doc_id in payload.summary_candidate_doc_ids[:3]:
            if doc_id in existing_verified_docs:
                continue
            doc = docs_by_id.get(doc_id)
            if not doc:
                continue
            ok, reason, v_status, v_label = _is_doc_eligible(doc)
            if not ok:
                dropped.append({"document_id": doc_id, "reason": f"SUMMARY_EXPAND_{reason}"})
                continue
            secs = [
                s for s in _get_doc_sections(doc_id)
                if (s.get("source_kind") or "EXTRACTED_TEXT") in PRIMARY_SOURCE_KINDS
            ]
            for s in secs[:2]:
                cur_version = int(doc.get("version_number") or 1)
                sec_id = s.get("stable_section_id") or s.get("id")
                dedup_key = (doc_id, cur_version, str(sec_id or ""), s["location"])
                if dedup_key in seen_keys:
                    continue
                seen_keys.add(dedup_key)
                verified.append(
                    {
                        "document_id": doc_id,
                        "doc_title": doc["title"],
                        "document_code": doc.get("document_code"),
                        "document_version": cur_version,
                        "workflow_status": doc.get("workflow_status") or "PUBLISHED",
                        "review_status": doc.get("review_status") or "LEGACY_UNVERIFIED",
                        "validity_status": v_status,
                        "validity_label": v_label,
                        "effective_from": format_iso_date(doc.get("effective_from")),
                        "effective_to": format_iso_date(doc.get("effective_to")),
                        "access_scope": doc["access_scope"],
                        "chunk_id": None,
                        "section_id": sec_id,
                        "source_kind": s.get("source_kind") or "EXTRACTED_TEXT",
                        "location": s["location"],
                        "heading": s["heading"],
                        "content": s["content"],
                        "sheet_name": s.get("sheet_name"),
                        "row_start": s.get("row_start"),
                        "row_end": s.get("row_end"),
                        "page_number": s.get("page_number"),
                        "score": 0.5,
                    }
                )

        # Detect un-superseded conflicting active documents sharing the same document_code
        active_by_topic: dict[str, list[dict[str, Any]]] = {}
        seen_doc_ids = {v["document_id"] for v in verified}
        for doc_id in seen_doc_ids:
            doc = docs_by_id.get(doc_id)
            if not doc:
                continue
            tkey = _topic_key(doc)
            if tkey:
                active_by_topic.setdefault(tkey, []).append(doc)
        conflict_groups = []
        for tkey, group_docs in active_by_topic.items():
            if len(group_docs) <= 1:
                continue
            # If one explicitly supersedes the other, not a conflict
            sup_links = {
                (d["id"], d.get("supersedes_document_id"))
                for d in group_docs
                if d.get("supersedes_document_id")
            }
            if len(sup_links) == 0:
                conflict_groups.append(
                    {
                        "key": tkey,
                        "document_ids": [d["id"] for d in group_docs],
                        "titles": [d["title"] for d in group_docs],
                    }
                )

        return VerifyEvidenceResponse(
            as_of_date=as_of.isoformat(),
            allowed_scopes=allowed_scopes,
            verified_chunks=verified,
            dropped=dropped,
            conflict_groups=conflict_groups,
        )

    def check_access(self, payload: CheckAccessRequest) -> CheckAccessResponse:
        temp_user = AuthUser(
            id="check",
            email="",
            full_name="",
            role=payload.user_role,
            department=payload.user_department,
            department_code=payload.user_department_code,
        )
        allowed_scopes = compute_allowed_scopes(temp_user)
        allowed_set = set(allowed_scopes)
        rows = self.repo.get_documents_by_ids(payload.document_ids)
        by_id = {r["id"]: r for r in rows}

        statuses: dict[str, DocumentAccessStatus] = {}
        for doc_id in payload.document_ids:
            row = by_id.get(doc_id)
            if not row:
                statuses[doc_id] = DocumentAccessStatus(
                    document_id=doc_id,
                    exists=False,
                    allowed=False,
                    workflow_status="DELETED",
                    reason="Tài liệu đã bị xóa hoặc không còn tồn tại.",
                )
                continue
            wf = row.get("workflow_status") or "PUBLISHED"
            v_status, _ = compute_validity(
                row.get("effective_from"),
                row.get("effective_to"),
                row.get("validity_note"),
                validity_mode=row.get("validity_mode"),
            )
            if row["access_scope"] not in allowed_set:
                statuses[doc_id] = DocumentAccessStatus(
                    document_id=doc_id,
                    exists=True,
                    allowed=False,
                    workflow_status=wf,
                    validity_status=v_status,
                    reason="Bạn không còn quyền truy cập phạm vi đơn vị của tài liệu này.",
                )
            elif wf == "REVOKED" and payload.user_role == "EMPLOYEE":
                statuses[doc_id] = DocumentAccessStatus(
                    document_id=doc_id,
                    exists=True,
                    allowed=False,
                    workflow_status=wf,
                    validity_status=v_status,
                    reason="Văn bản này đã bị thu hồi.",
                )
            else:
                statuses[doc_id] = DocumentAccessStatus(
                    document_id=doc_id,
                    exists=True,
                    allowed=True,
                    workflow_status=wf,
                    validity_status=v_status,
                    reason="",
                )
        return CheckAccessResponse(allowed_scopes=allowed_scopes, statuses=statuses)

    def get_internal_document(self, doc_id: str) -> InternalDocumentInfo:
        row = self.repo.get_document(doc_id)
        if not row:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
        sections = self.repo.get_sections(doc_id)
        doc_type = row.get("document_type") or row.get("category") or "Chưa phân loại"
        return InternalDocumentInfo(
            id=row["id"],
            title=row["title"],
            original_filename=row["original_filename"],
            category=row.get("category") or doc_type,
            document_code=row.get("document_code"),
            document_type=doc_type,
            summary=row.get("summary"),
            issuing_body=row.get("issuing_body"),
            issued_date=format_iso_date(row.get("issued_date")),
            effective_from=format_iso_date(row.get("effective_from")),
            effective_to=format_iso_date(row.get("effective_to")),
            validity_note=row.get("validity_note"),
            validity_mode=row.get("validity_mode") or "UNKNOWN",
            signer=row.get("signer"),
            recipients=row.get("recipients"),
            access_scope=row["access_scope"],
            status=row["status"],
            workflow_status=row.get("workflow_status") or "PUBLISHED",
            review_status=row.get("review_status") or "LEGACY_UNVERIFIED",
            version_number=int(row.get("version_number") or 1),
            active_index_version=int(row.get("active_index_version") or 1),
            manual_locked_fields=list(row.get("manual_locked_fields") or []),
            sections_manually_edited=bool(row.get("sections_manually_edited", False)),
            embedding_provider=row.get("embedding_provider"),
            embedding_model=row.get("embedding_model"),
            embedding_dim=row.get("embedding_dim"),
            content_hash=row.get("content_hash"),
            mime_type=row["mime_type"],
            minio_bucket=row["minio_bucket"],
            minio_object_key=row["minio_object_key"],
            needs_ocr=bool(row["needs_ocr"]),
            ocr_used=bool(row.get("ocr_used", False)),
            sections=[
                InternalSectionDTO(
                    id=s.get("id"),
                    stable_section_id=s.get("stable_section_id") or s.get("id"),
                    location=s["location"],
                    heading=s["heading"],
                    content=s["content"],
                    source_kind=s.get("source_kind") or "EXTRACTED_TEXT",
                    version_number=int(s.get("version_number") or 1),
                    page_number=s.get("page_number"),
                    sheet_name=s.get("sheet_name"),
                    row_start=s.get("row_start"),
                    row_end=s.get("row_end"),
                    content_hash=s.get("content_hash"),
                    manually_edited=bool(s.get("manually_edited", False)),
                )
                for s in sections
            ],
        )

    def download_internal_file(self, doc_id: str) -> tuple[bytes, str, str]:
        row = self.repo.get_document(doc_id)
        if not row:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
        data = minio_client.download_bytes(row["minio_bucket"], row["minio_object_key"])
        return data, row["original_filename"], row["mime_type"]

    def apply_processing_result(self, doc_id: str, payload: ProcessingResultUpdate) -> DocumentResponse:
        fields_set = payload.model_fields_set
        meta_kwargs: dict[str, Any] = {}

        if "title" in fields_set and _clean_optional_text(payload.title):
            meta_kwargs["title"] = _clean_optional_text(payload.title)

        resolved_type = _clean_optional_text(payload.document_type) or _clean_optional_text(payload.category)
        if ("document_type" in fields_set or "category" in fields_set) and resolved_type:
            meta_kwargs["document_type"] = resolved_type
            meta_kwargs["category"] = resolved_type

        for key in ("document_code", "summary", "issuing_body", "validity_note", "signer", "recipients"):
            if key in fields_set:
                meta_kwargs[key] = _clean_optional_text(getattr(payload, key))

        for date_key in ("issued_date", "effective_from", "effective_to"):
            if date_key in fields_set:
                meta_kwargs[date_key] = _parse_optional_date(
                    getattr(payload, date_key), field_label=date_key, strict=False
                )

        for direct_key in (
            "validity_mode",
            "review_status",
            "active_index_version",
            "embedding_provider",
            "embedding_model",
            "embedding_dim",
            "content_hash",
            "chunking_config",
            "field_provenance",
            "extracted_milestones",
        ):
            if direct_key in fields_set:
                meta_kwargs[direct_key] = getattr(payload, direct_key)

        if "ocr_used" in fields_set and payload.ocr_used is not None:
            meta_kwargs["ocr_used"] = payload.ocr_used
        if "source" in fields_set and payload.source is not None:
            meta_kwargs["source"] = payload.source

        row = self.repo.apply_processing_result(
            doc_id,
            status=payload.status,
            error_message=payload.error_message,
            sections=[s.model_dump() for s in payload.sections] if payload.sections is not None else None,
            logs=[lg.model_dump() for lg in payload.logs],
            **meta_kwargs,
        )
        if not row:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
        return to_document_response(row, sections=self.repo.get_sections(doc_id), logs=self.repo.get_logs(doc_id))

    def increment_citation(self, doc_id: str) -> None:
        self.repo.increment_citation(doc_id)

    def get_stats(self) -> DocumentStatsResponse:
        stats = self.repo.get_stats()
        return DocumentStatsResponse(
            totalDocuments=stats["total_documents"],
            indexedCount=stats["indexed_count"],
            processingCount=stats["processing_count"],
            failedCount=stats["failed_count"],
            needsReviewCount=stats.get("needs_review_count", 0),
            conflictCount=stats.get("conflict_count", 0),
            revokedCount=stats.get("revoked_count", 0),
        )
