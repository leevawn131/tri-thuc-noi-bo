from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field


AccessScope = Literal["ALL", "CSKH", "ADMIN_ONLY"]
DocumentStatus = Literal["PENDING", "PROCESSING", "INDEXED", "FAILED"]


class DocumentSectionDTO(BaseModel):
    id: str | None = None
    location: str
    heading: str
    content: str


class ProcessingLogDTO(BaseModel):
    id: str
    stage: str
    status: str
    message: str
    createdAt: str


class DocumentResponse(BaseModel):
    id: str
    title: str
    originalFilename: str
    category: str
    accessScope: AccessScope
    status: DocumentStatus
    source: str
    fileSize: str
    fileSizeBytes: int
    needsOcr: bool
    ocrUsed: bool
    citationCount: int
    errorMessage: str | None = None
    updatedAt: str
    createdAt: str
    sections: list[DocumentSectionDTO] = []
    processingLogs: list[ProcessingLogDTO] = []


class UpdateDocumentRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    category: str | None = Field(default=None, min_length=1, max_length=120)
    accessScope: AccessScope | None = None
    sections: list[DocumentSectionDTO] | None = None


class ReprocessDocumentRequest(BaseModel):
    forceOcr: bool = False


class ProcessingLogInput(BaseModel):
    stage: str
    status: str
    message: str


class ProcessingResultUpdate(BaseModel):
    status: DocumentStatus
    ocr_used: bool | None = None
    source: str | None = None
    error_message: str | None = None
    sections: list[DocumentSectionDTO] | None = None
    logs: list[ProcessingLogInput] = []


class InternalDocumentInfo(BaseModel):
    id: str
    title: str
    original_filename: str
    category: str
    access_scope: AccessScope
    status: DocumentStatus
    mime_type: str
    minio_bucket: str
    minio_object_key: str
    needs_ocr: bool
    sections: list[DocumentSectionDTO] = []


class DocumentStatsResponse(BaseModel):
    totalDocuments: int
    indexedCount: int
    processingCount: int
    failedCount: int


def format_file_size(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    kb = num_bytes / 1024
    if kb < 1024:
        return f"{max(1, round(kb))} KB"
    return f"{kb / 1024:.1f} MB"


def format_vn_date(dt: datetime | None) -> str:
    if dt is None:
        return ""
    return dt.strftime("%d/%m/%Y")
