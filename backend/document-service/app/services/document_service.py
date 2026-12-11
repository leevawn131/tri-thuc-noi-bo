from dataclasses import dataclass
from pathlib import Path
from typing import Any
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
    format_file_size,
    format_vn_date,
)

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt", ".xlsx", ".png", ".jpg", ".jpeg"}


@dataclass
class AuthUser:
    id: str
    email: str
    full_name: str
    role: str
    department: str


def compute_allowed_scopes(user: AuthUser) -> list[str]:
    role = user.role.upper()
    dept = user.department.strip().upper()
    if role == "ADMIN":
        return ["ALL", "CSKH", "ADMIN_ONLY"]
    if role == "KNOWLEDGE_MANAGER" or dept == "CSKH":
        return ["ALL", "CSKH"]
    return ["ALL"]


def can_manage_document(user: AuthUser, access_scope: str) -> bool:
    if user.role == "ADMIN":
        return True
    if user.role == "KNOWLEDGE_MANAGER":
        return access_scope != "ADMIN_ONLY"
    return False


def to_document_response(
    row: dict[str, Any],
    sections: list[dict[str, Any]] | None = None,
    logs: list[dict[str, Any]] | None = None,
) -> DocumentResponse:
    return DocumentResponse(
        id=row["id"],
        title=row["title"],
        originalFilename=row["original_filename"],
        category=row["category"],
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
        doc_status: str | None = None,
    ) -> list[DocumentResponse]:
        allowed = compute_allowed_scopes(user)
        rows = self.repo.list_documents(
            allowed_scopes=allowed,
            search=search,
            category=category,
            status=doc_status,
        )
        return [to_document_response(r) for r in rows]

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
        category: str,
        access_scope: str,
        needs_ocr: bool,
    ) -> DocumentResponse:
        upload_perm = await fetch_upload_permission_setting()
        if upload_perm == "leaders" and user.role not in {"ADMIN", "KNOWLEDGE_MANAGER"}:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Chỉ Quản trị viên hoặc Quản lý tri thức mới được phép tải tài liệu lên.",
            )
        if access_scope not in {"ALL", "CSKH", "ADMIN_ONLY"}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Phạm vi truy cập không hợp lệ.",
            )
        if access_scope == "ADMIN_ONLY" and user.role != "ADMIN":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Chỉ Quản trị viên mới được phép tạo tài liệu phạm vi ADMIN_ONLY.",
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
            category=(category or "").strip() or "Đổi trả & Hoàn tiền",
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
                detail="Chỉ Quản trị viên mới được đặt phạm vi ADMIN_ONLY.",
            )

        sections_data = (
            [sec.model_dump() for sec in payload.sections] if payload.sections is not None else None
        )
        updated = self.repo.update_document_and_sections(
            doc_id,
            title=payload.title.strip() if payload.title else None,
            category=payload.category.strip() if payload.category else None,
            access_scope=payload.accessScope,
            sections=sections_data,
            new_status="PROCESSING",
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
        return InternalDocumentInfo(
            id=row["id"],
            title=row["title"],
            original_filename=row["original_filename"],
            category=row["category"],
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
        row = self.repo.apply_processing_result(
            doc_id,
            status=payload.status,
            ocr_used=payload.ocr_used,
            source=payload.source,
            error_message=payload.error_message,
            sections=[s.model_dump() for s in payload.sections] if payload.sections is not None else None,
            logs=[lg.model_dump() for lg in payload.logs],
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
