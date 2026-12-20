from dataclasses import dataclass
from pathlib import Path
import re
from typing import Any
import unicodedata
import uuid
from fastapi import HTTPException, UploadFile, status

from app.clients.internal_clients import delete_document_vectors, fetch_upload_permission_setting
from app.core.config import get_settings
from app.infrastructure import minio_client, rabbitmq_client
from app.repositories.document_repository import DocumentRepository
from app.schemas.document import (
    DocumentResponse,
    DocumentSectionDTO,
    DocumentStatsResponse,
    InternalDocumentInfo,
    ProcessingLogDTO,
    ProcessingResultUpdate,
    UpdateDocumentRequest,
    VALID_ACCESS_SCOPES,
    compute_validity,
    format_file_size,
    format_iso_date,
    format_vn_date,
    parse_iso_date,
)

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt", ".xlsx", ".png", ".jpg", ".jpeg"}


@dataclass
class AuthUser:
    id: str
    email: str
    full_name: str
    role: str
    department: str


ALL_ADMIN_SCOPES: tuple[str, ...] = VALID_ACCESS_SCOPES
MANAGER_SCOPES: tuple[str, ...] = (
    "ALL",
    "PHONG_DAO_TAO",
    "PHONG_CT_HSSV",
    "PHONG_KH_TC",
    "KHOA_VIEN",
)


def _normalize_ascii_upper(value: str) -> str:
    replaced = (value or "").replace("đ", "d").replace("Đ", "D")
    decomposed = unicodedata.normalize("NFD", replaced)
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", stripped).strip().upper()


def department_to_scope(department: str) -> str | None:
    norm = _normalize_ascii_upper(department)
    if not norm:
        return None
    if "DAO TAO" in norm or norm == "PHONG_DAO_TAO":
        return "PHONG_DAO_TAO"
    if "HSSV" in norm or "CONG TAC" in norm or "SINH VIEN" in norm or norm == "PHONG_CT_HSSV":
        return "PHONG_CT_HSSV"
    if "KH-TC" in norm or "KH_TC" in norm or "TAI CHINH" in norm or "KE HOACH" in norm or norm == "PHONG_KH_TC":
        return "PHONG_KH_TC"
    if "KHOA" in norm or "VIEN" in norm or norm == "KHOA_VIEN":
        return "KHOA_VIEN"
    return None


def compute_allowed_scopes(user: AuthUser) -> list[str]:
    role = user.role.upper()
    if role == "ADMIN":
        return list(ALL_ADMIN_SCOPES)
    if role == "KNOWLEDGE_MANAGER":
        return list(MANAGER_SCOPES)
    scopes = ["ALL"]
    dept_scope = department_to_scope(user.department)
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


def to_document_response(
    row: dict[str, Any],
    sections: list[dict[str, Any]] | None = None,
    logs: list[dict[str, Any]] | None = None,
) -> DocumentResponse:
    doc_type = row.get("document_type") or row.get("category") or "Chưa phân loại"
    v_status, v_label = compute_validity(
        row.get("effective_from"),
        row.get("effective_to"),
        row.get("validity_note"),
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
        validityStatus=v_status,
        validityLabel=v_label,
        signer=row.get("signer"),
        recipients=row.get("recipients"),
        accessScope=row["access_scope"],
        status=row["status"],
        source=row["source"],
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
        sections=[
            DocumentSectionDTO(
                id=s["id"],
                location=s["location"],
                heading=s["heading"],
                content=s["content"],
            )
            for s in (sections or [])
        ],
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
    ) -> list[DocumentResponse]:
        allowed = compute_allowed_scopes(user)
        rows = self.repo.list_documents(
            allowed_scopes=allowed,
            search=search,
            category=category,
            document_type=document_type,
            status=doc_status,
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
        logs = self.repo.get_logs(doc_id)
        return to_document_response(row, sections=sections, logs=logs)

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
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail="Dung lượng tệp vượt quá giới hạn tối đa 25MB.",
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
            signer=_clean_optional_text(signer),
            recipients=_clean_optional_text(recipients),
            access_scope=access_scope,
            source=source_label,
            mime_type=file.content_type or "application/octet-stream",
            file_size_bytes=len(content),
            minio_bucket=settings.minio_bucket,
            minio_object_key=object_key,
            needs_ocr=needs_ocr,
            uploaded_by=user.id,
        )

        try:
            await rabbitmq_client.publish_processing_event(doc_id, mode="full")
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

        if payload.title is not None:
            meta_kwargs["title"] = payload.title.strip()

        resolved_type = _clean_optional_text(payload.documentType) or _clean_optional_text(payload.category)
        if resolved_type is not None:
            meta_kwargs["document_type"] = resolved_type
            meta_kwargs["category"] = resolved_type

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
                meta_kwargs[db_col] = _clean_optional_text(getattr(payload, dto_key))

        if "issuedDate" in fields_set:
            meta_kwargs["issued_date"] = _parse_optional_date(
                payload.issuedDate, field_label="Ngày ban hành", strict=True
            )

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
        if "effectiveTo" in fields_set:
            meta_kwargs["effective_to"] = final_eff_to

        sections_data = (
            [sec.model_dump() for sec in payload.sections] if payload.sections is not None else None
        )
        updated = self.repo.update_document_and_sections(
            doc_id,
            sections=sections_data,
            new_status="PROCESSING",
            **({"access_scope": payload.accessScope} if payload.accessScope is not None else {}),
            **meta_kwargs,
        )
        assert updated is not None

        try:
            await rabbitmq_client.publish_processing_event(doc_id, mode="reindex_sections")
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

    async def reprocess_document(
        self,
        doc_id: str,
        user: AuthUser,
        *,
        force_ocr: bool = False,
    ) -> DocumentResponse:
        existing = self.repo.get_document(doc_id)
        if not existing:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy tài liệu.")
        if not can_manage_document(user, existing["access_scope"]):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Bạn không có quyền xử lý lại tài liệu này.")

        updated = self.repo.mark_for_reprocess(doc_id, force_ocr=force_ocr)
        assert updated is not None
        await rabbitmq_client.publish_processing_event(doc_id, mode="full")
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

        try:
            await delete_document_vectors(doc_id)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Không thể xóa vector của tài liệu trong Qdrant: {exc}",
            )

        try:
            minio_client.delete_object(existing["minio_bucket"], existing["minio_object_key"])
        except Exception:
            pass

        self.repo.delete_document(doc_id)
        return {"deleted": True, "id": doc_id}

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
            signer=row.get("signer"),
            recipients=row.get("recipients"),
            access_scope=row["access_scope"],
            status=row["status"],
            mime_type=row["mime_type"],
            minio_bucket=row["minio_bucket"],
            minio_object_key=row["minio_object_key"],
            needs_ocr=bool(row["needs_ocr"]),
            sections=[
                DocumentSectionDTO(
                    id=s["id"],
                    location=s["location"],
                    heading=s["heading"],
                    content=s["content"],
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
        )
